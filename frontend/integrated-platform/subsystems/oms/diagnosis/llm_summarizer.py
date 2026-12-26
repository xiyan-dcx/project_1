from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import OpenAI

from diagnosis.openai_config import load_deepseek_config


@dataclass(frozen=True)
class LlmRunConfig:
    model: str
    temperature: float = 0.1
    max_tokens: int | None = None


def build_messages(
    service_packet: dict[str, Any],
) -> list[dict[str, str]]:
    system_prompt = (
        "你是一个富有经验的网络工程师，能够调查大规模网络集群中的突发事件。"
        "你的任务是分析事件发生时某主机内单个服务日志，提取关键信息，生成结构化摘要，输出必须为严格 JSON。"
        "行为准则："
        "1) 不要编造日志中不存在的事实，保留不确定性。"
        "2) 确保你的摘要简洁明了，突出最重要的线索。"
        "3) 只做摘要，不提供诊断结论。"
        "4) 输出必须符合指定的 JSON 结构，对于key_observations，必须包含至少一个evidence_ref。"
        "输入说明："
        "1) 输入包中的信息来自单一服务下单一日志，且已经过结构化预处理。"
        "2) feature_summary为该日志所属service的整体描述，包含日志级别分布、关键词、状态变更和结构化解析成功率等统计特征。"
        "3) source_file及之后的条目来自单一日志文件，也包含日志级别、关键词和状态变更等特征。"
        "4) evidence字段包含该日志文件中最重要的若干行原始日志文本（已去重排序），并附有行号和特征标签。"
        "5) evidence的score计算规则为：ERROR +5.0, WARN +2.5, INFO +0.5；每个 keyword +2.0；每个 state_change +1.5；parse_ok=false 再 -1.0。"
    )

    user_payload = {
        "task": "根据输入生成digest，供后续诊断阶段使用",
        "output_schema": {
            "digest": {
                "service_overview": "string",
                "key_observations": [
                    {
                        "observation": "string",
                        "severity": "low|medium|high",
                        "evidence_refs": ["source_file#line_no"],
                    }
                ],
                "confidence": "low|medium|high",
            }
        },
        "service_input": service_packet,
    }

    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(user_payload, ensure_ascii=False, indent=2),
        },
    ]


def _call_with_messages(
    messages: list[dict[str, str]], run_cfg: LlmRunConfig
) -> dict[str, Any]:
    deepseek_cfg = load_deepseek_config()
    client = OpenAI(api_key=deepseek_cfg.api_key, base_url=deepseek_cfg.base_url)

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
    parsed: dict[str, Any]
    try:
        parsed = json.loads(content)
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


def call_service_digest(
    service_packet: dict[str, Any],
    run_cfg: LlmRunConfig,
) -> dict[str, Any]:
    messages = build_messages(
        service_packet=service_packet,
    )
    return _call_with_messages(messages=messages, run_cfg=run_cfg)


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
