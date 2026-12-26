"""
K8s调度决策Prompt构建器
将诊断报告转换为调度优化用的自然语言Prompt
"""

from pathlib import Path
from typing import Dict, Any, List, Optional


class K8sSchedulingPromptBuilder:
    """构建用于K8s调度优化的LLM Prompt"""

    # 故障类别 → 调度建议映射
    CATEGORY_SCHEDULING_GUIDANCE = {
        "host_shutdown_or_poweroff": {
            "availability": "不可用",
            "suggested_action": "立即驱逐该节点上所有Pod，封锁节点",
            "risk": "critical",
            "toleration_required": False
        },
        "host_network_partition_or_isolation": {
            "availability": "部分不可用（网络隔离）",
            "suggested_action": "禁止新Pod调度，现有Pod逐步迁移",
            "risk": "high",
            "toleration_required": False
        },
        "service_process_failure": {
            "availability": "部分可用（服务异常）",
            "suggested_action": "禁止新Pod调度，检查服务状态",
            "risk": "medium",
            "toleration_required": True
        },
        "storage_or_disk_failure": {
            "availability": "部分可用（存储异常）",
            "suggested_action": "避免调度有状态Pod，无状态Pod可调度",
            "risk": "high",
            "toleration_required": True
        },
        "config_or_env_misconfig": {
            "availability": "可用（配置错误可修复）",
            "suggested_action": "可调度，但需要修复配置",
            "risk": "low",
            "toleration_required": True
        }
    }

    def __init__(self, diagnosis_path: Path):
        self.diagnosis = self._load_diagnosis(diagnosis_path)

    def _load_diagnosis(self, path: Path) -> Dict[str, Any]:
        import json
        with open(path, 'r') as f:
            return json.load(f)

    def _extract_event_diag(self) -> Dict[str, Any]:
        """提取事件诊断核心数据"""
        llm_output = self.diagnosis.get('llm', {}).get('llm_output', {})
        return llm_output.get('event_diagnosis', {})

    def _get_node_name(self, ip: str) -> str:
        """IP转K8s Node名称（需要实际映射）"""
        # TODO: 对接K8s API或CMDB
        return f"node-{ip.replace('.', '-')}"

    def _get_scheduling_guidance(self, category: str) -> Dict[str, Any]:
        """获取故障类别对应的调度建议"""
        return self.CATEGORY_SCHEDULING_GUIDANCE.get(
            category,
            {
                "availability": "未知",
                "suggested_action": "建议人工评估",
                "risk": "unknown",
                "toleration_required": True
            }
        )

    def build_system_prompt(self) -> str:
        """构建系统级调度决策Prompt"""
        return """你是一个Kubernetes调度优化助手。你的任务是根据运维系统提供的节点故障诊断报告，评估节点可用性，并生成调度策略建议。

输入格式：
- 故障节点IP
- 故障类别与置信度
- 受影响节点范围
- 诊断陈述

输出要求：
1. 评估每个受影响节点的Pod可用性等级（critical/high/medium/low）
2. 生成针对该节点的调度约束建议（可调度/禁止调度/需要特殊容忍）
3. 如果存在多节点故障，给出最优迁移路径建议

请基于诊断证据给出判断，不要编造不存在的事实。
"""

    def build_user_prompt(self, node_ip_mapping: Optional[Dict[str, str]] = None) -> str:
        """构建用户级调度决策Prompt"""
        event_diag = self._extract_event_diag()
        final_diag = event_diag.get('final_diagnosis', {})
        primary_host = event_diag.get('primary_failed_host', '未知')
        category = final_diag.get('root_cause_category', 'unknown')
        confidence = final_diag.get('confidence', 'unknown')
        statement = final_diag.get('statement', '无诊断陈述')
        severity = event_diag.get('overall_severity', 'medium')
        impacted_hosts = []
        for cause in event_diag.get('suspected_root_causes', []):
            impacted_hosts.extend(cause.get('impacted_hosts', []))

        # 获取调度建议
        guidance = self._get_scheduling_guidance(category)

        # 转换为Node名称
        primary_node = self._get_node_name(primary_host)
        impacted_nodes = [self._get_node_name(ip) for ip in set(impacted_hosts)]

        # 构建证据摘要
        evidence_summary = []
        for cause in event_diag.get('suspected_root_causes', [])[:3]:
            refs = cause.get('evidence_refs', [])[:2]
            for ref in refs:
                evidence_summary.append(ref)

        prompt_lines = [
            "## 集群节点健康状态报告",
            "",
            f"### 诊断概况",
            f"- 事件严重度: {severity.upper()}",
            f"- 故障类别: {category}",
            f"- 诊断置信度: {confidence}",
            "",
            f"### 故障节点详情",
            "",
            f"**节点: {primary_node} (IP: {primary_host})**",
            f"- 故障类别: {category}",
            f"- 置信度: {confidence}",
            f"- 诊断陈述: {statement}",
            "",
            f"### 受影响节点",
            f"{', '.join(impacted_nodes) if impacted_nodes else '无其他受影响节点'}",
            "",
            f"### 调度可行性评估",
            f"- 节点可用性: {guidance['availability']}",
            f"- 调度建议: {guidance['suggested_action']}",
            f"- 风险等级: {guidance['risk']}",
            f"- 需要特殊容忍: {'是' if guidance.get('toleration_required', True) else '否'}",
            "",
            "### 关键证据",
        ]

        for ref in evidence_summary[:5]:
            prompt_lines.append(f"- {ref}")

        prompt_lines.extend([
            "",
            "### 请基于以上信息，生成针对该节点的K8s调度策略建议",
            "",
            "请输出以下格式：",
            "1. 节点可用性评级: [critical/high/medium/low]",
            "2. 调度决策: [允许调度/禁止调度/需要特殊容忍]",
            "3. 推荐的调度约束(如果适用): [nodeSelector/taint/toleration配置]",
            "4. 迁移建议: [是否需要迁移现有Pod]",
            "5. 预期恢复时间: [基于置信度的估计]"
        ])

        return "\n".join(prompt_lines)

    def build_full_prompt(self) -> str:
        """构建完整的调度决策Prompt（包含System和User）"""
        return f"{self.build_system_prompt()}\n\n{self.build_user_prompt()}"


def build_scheduling_prompt(event_id: str) -> str:
    """
    便捷函数：根据事件ID生成K8s调度决策Prompt
    """
    project_root = Path(__file__).parent.parent
    diagnosis_path = project_root / f"experiments/output/event-diagnosis/{event_id}/event_diagnosis.json"

    if not diagnosis_path.exists():
        return f"错误：事件 {event_id} 的诊断报告不存在"

    builder = K8sSchedulingPromptBuilder(diagnosis_path)
    return builder.build_full_prompt()


# 使用示例
if __name__ == "__main__":
    # 生成调度决策Prompt
    prompt = build_scheduling_prompt("20260128_135949_shutdown13host")
    print(prompt)