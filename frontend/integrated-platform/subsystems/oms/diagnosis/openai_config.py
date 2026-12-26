"""OpenAI-compatible model settings, explicitly scoped to this project copy."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = PROJECT_ROOT / "config.json"


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"


def read_model_settings(project_root: Path | None = None) -> dict:
    root = (project_root or PROJECT_ROOT).resolve()
    configuration_file = root / "config.json"
    if configuration_file.is_symlink():
        raise ValueError("Model configuration must not be a symbolic link")
    if not configuration_file.exists():
        return {}
    with configuration_file.open(encoding="utf-8") as stream:
        settings = json.load(stream)
    if not isinstance(settings, dict):
        raise ValueError("Model configuration must be a JSON object")
    return settings


def get_selected_model(project_root: Path | None = None) -> str:
    return read_model_settings(project_root).get("selected_model", "deepseek-chat")


def get_custom_model_config(project_root: Path | None = None) -> dict:
    settings = read_model_settings(project_root)
    return {"endpoint": settings.get("custom_endpoint", ""),
            "model_name": settings.get("custom_model_name", ""),
            "api_key": settings.get("custom_api_key", "")}


def load_deepseek_config(project_root: Path | None = None) -> DeepSeekConfig:
    root = (project_root or PROJECT_ROOT).resolve()
    environment_file = root / ".env"
    if environment_file.is_symlink():
        raise ValueError("Environment configuration must not be a symbolic link")
    environment = dict(dotenv_values(environment_file, interpolate=False)) if environment_file.exists() else {}
    if project_root is None:
        # Preserve explicit CLI/experiment overrides. The web worker supplies a
        # sanitized environment; web advice passes a root and never inherits keys.
        environment.update(os.environ)
    settings = read_model_settings(root)
    selected_model = settings.get("selected_model", "deepseek-chat")

    def value(name: str, default: str = "") -> str:
        return (environment.get(name) or default).strip()

    if selected_model == "deepseek-chat":
        api_key = value("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError("Missing DEEPSEEK_API_KEY. Configure this copy in System Settings.")
        return DeepSeekConfig(api_key=api_key,
                              base_url=value("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
                              model=value("DEEPSEEK_MODEL", "deepseek-chat"))
    if selected_model in ("qwen-4bit", "qwen-8bit"):
        is_four_bit = selected_model == "qwen-4bit"
        endpoint_key = "QWEN_4BIT_OPENAI_BASE_URL" if is_four_bit else "QWEN_8BIT_OPENAI_BASE_URL"
        default_endpoint = "http://127.0.0.1:8001/v1" if is_four_bit else "http://127.0.0.1:8002/v1"
        return DeepSeekConfig(api_key="EMPTY", base_url=value(endpoint_key, default_endpoint),
                              model="Qwen/Qwen2.5-7B-Instruct")
    if selected_model == "custom":
        endpoint = settings.get("custom_endpoint") or value("CUSTOM_OPENAI_BASE_URL")
        model_name = settings.get("custom_model_name") or value("CUSTOM_MODEL_NAME")
        api_key = settings.get("custom_api_key") or value("CUSTOM_API_KEY", "EMPTY")
        if not endpoint or not model_name:
            raise RuntimeError("Configure the custom endpoint and model name in System Settings.")
        return DeepSeekConfig(api_key=api_key, base_url=endpoint, model=model_name)
    raise ValueError("Unsupported selected model")
