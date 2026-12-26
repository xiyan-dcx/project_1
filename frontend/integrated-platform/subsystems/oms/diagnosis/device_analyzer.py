from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import OpenAI

from diagnosis.openai_config import load_deepseek_config


@dataclass(frozen=True)
class DeviceAnalysisRunConfig:
    model: str
    temperature: float = 0.1
    max_tokens: int | None = None


def build_device_analysis_messages(
    host_ip: str,
    service_digests: list[dict[str, Any]],
) -> list[dict[str, str]]:
    system_prompt = (
        "你是一个富有经验的网络工程师，能够调查大规模网络集群中的突发事件。"
        "你的任务是分析同一设备下多个服务的digest，输出单设备异常分析报告，输出必须为严格 JSON。"
        "行为准则："
        "1) 不要编造输入中不存在的事实，保留不确定性。"
        "2) 仅做单设备异常分析，不做跨设备排序，不给出最终全局结论。"
        "3) 关键判断必须引用evidence_refs，且引用路径来自输入的service digests。"
        "4) 输出必须符合指定JSON结构，禁止输出结构外文本。"
        "5) 如果异常涉及跨主机通信，请在finding和service_assessments.summary中尽量保留相关host_ip，"
        "不要把对端主机抽象成“某节点”或“远端服务”。"
        "输入说明："
        "1) 每个service digest来自同一host下不同服务。"
        "2) digest中key_observations已包含服务级关键信息和证据引用。"
        "3) 你的目标是做设备级聚合：提炼共同异常模式、识别高风险服务、形成可追溯结论。"
    )

    user_payload = {
        "task": "根据单设备下全部服务digest，生成设备级结构化异常分析报告",
        "output_schema": {
            "device_analysis": {
                "host_ip": "string",
                "overall_risk": "low|medium|high",
                "device_summary": "string",
                "cross_service_findings": [
                    {
                        "finding": "string",
                        "severity": "low|medium|high",
                        "impacted_services": ["string"],
                        "evidence_refs": ["host/service/file#line"],
                    }
                ],
                "service_assessments": [
                    {
                        "service": "string",
                        "risk": "low|medium|high",
                        "summary": "string",
                    }
                ],
                "confidence": "low|medium|high",
            }
        },
        "device_input": {
            "host_ip": host_ip,
            "service_count": len(service_digests),
            "service_digests": service_digests,
        },
    }

    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(user_payload, ensure_ascii=False, indent=2),
        },
    ]


def call_device_analysis(
    host_ip: str,
    service_digests: list[dict[str, Any]],
    run_cfg: DeviceAnalysisRunConfig,
) -> dict[str, Any]:
    deepseek_cfg = load_deepseek_config()
    client = OpenAI(api_key=deepseek_cfg.api_key, base_url=deepseek_cfg.base_url)

    messages = build_device_analysis_messages(
        host_ip=host_ip,
        service_digests=service_digests,
    )

    request_kwargs: dict[str, Any] = {
        "model": run_cfg.model or deepseek_cfg.model,
        "messages": messages,
        "temperature": run_cfg.temperature,
        "response_format": {"type": "json_object"},
    }
    if run_cfg.max_tokens is not None:
        request_kwargs["max_tokens"] = run_cfg.max_tokens

    resp = client.chat.completions.create(**request_kwargs)

    content = (resp.choices[0].message.content or "").strip()
    try:
        parsed: dict[str, Any] = json.loads(content)
    except json.JSONDecodeError:
        parsed = {"raw_text": content}

    usage = {
        "prompt_tokens": getattr(resp.usage, "prompt_tokens", None),
        "completion_tokens": getattr(resp.usage, "completion_tokens", None),
        "total_tokens": getattr(resp.usage, "total_tokens", None),
    }

    return {
        "model": run_cfg.model or deepseek_cfg.model,
        "llm_output": parsed,
        "usage": usage,
    }


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
