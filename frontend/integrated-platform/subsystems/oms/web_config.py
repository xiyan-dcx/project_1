"""Allowlisted settings with lossless preservation of unrelated dotenv lines."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from urllib.parse import urlsplit

from dotenv import dotenv_values

from web_support import ProjectFiles


SETTING_ENV_KEYS = {
    "deepseek_api_key": "DEEPSEEK_API_KEY",
    "deepseek_base_url": "DEEPSEEK_BASE_URL",
    "deepseek_model": "DEEPSEEK_MODEL",
    "qwen_4bit_url": "QWEN_4BIT_OPENAI_BASE_URL",
    "qwen_8bit_url": "QWEN_8BIT_OPENAI_BASE_URL",
    "custom_endpoint": "CUSTOM_OPENAI_BASE_URL",
    "custom_model_name": "CUSTOM_MODEL_NAME",
    "custom_api_key": "CUSTOM_API_KEY",
}
MODEL_KEYS = {"selected_model", "custom_endpoint", "custom_model_name", "custom_api_key"}
URL_KEYS = {"deepseek_base_url", "qwen_4bit_url", "qwen_8bit_url", "custom_endpoint"}


class SettingsStore:
    def __init__(self, files: ProjectFiles):
        self.files = files
        self.lock = threading.RLock()

    def read_environment(self) -> dict[str, str]:
        environment_file = self.files.path(".env")
        if not environment_file.exists():
            return {}
        # No interpolation from inherited process secrets or unrelated keys.
        values = dotenv_values(environment_file, interpolate=False)
        return {key: values[key] or "" for key in SETTING_ENV_KEYS.values() if key in values}

    def read_model(self) -> dict:
        if not self.files.path("config.json").exists():
            return {}
        return self.files.read_json("config.json")

    def public_config(self) -> dict:
        with self.lock:
            model = self.read_model()
            return {"status": "success", "env": self.read_environment(),
                    "model": {key: model[key] for key in MODEL_KEYS if key in model}}

    def validate(self, payload: dict) -> None:
        if set(payload) - (set(SETTING_ENV_KEYS) | MODEL_KEYS):
            raise ValueError("Unknown configuration setting")
        for key, value in payload.items():
            if not isinstance(value, str) or len(value) > 8192 or any(ord(character) < 32 for character in value):
                raise ValueError(f"Invalid value for {key}")
            if key in URL_KEYS and value:
                try:
                    parsed = urlsplit(value)
                    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
                        raise ValueError()
                    parsed.port
                except ValueError as error:
                    raise ValueError(f"Invalid HTTP endpoint for {key}") from error
        if "selected_model" in payload and payload["selected_model"] not in {
            "deepseek-chat", "qwen-4bit", "qwen-8bit", "custom"
        }:
            raise ValueError("Unsupported selected_model")

    def replace_file(self, relative: str, content: str) -> None:
        destination = self.files.path(relative)
        descriptor, temporary_name = tempfile.mkstemp(prefix=".oms-settings-", dir=self.files.root)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(content)
            self.files.path(relative)
            os.replace(temporary_name, destination)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)

    def save(self, payload: dict) -> None:
        self.validate(payload)
        with self.lock:
            environment_file = self.files.path(".env")
            self.files.path("config.json")
            model = self.read_model()
            environment_text = environment_file.read_text(encoding="utf-8") if environment_file.exists() else ""
            updates = {SETTING_ENV_KEYS[key]: value for key, value in payload.items() if key in SETTING_ENV_KEYS}
            preserved_lines = []
            for line in environment_text.splitlines(keepends=True):
                match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
                if not match or match.group(1) not in updates:
                    preserved_lines.append(line)
            environment_text = "".join(preserved_lines)
            if environment_text and not environment_text.endswith("\n"):
                environment_text += "\n"
            for key, value in updates.items():
                escaped = value.replace("\\", "\\\\").replace("'", "\\'")
                environment_text += f"{key}='{escaped}'\n"
            model.update({key: value for key, value in payload.items() if key in MODEL_KEYS})
            if updates:
                self.replace_file(".env", environment_text)
            if MODEL_KEYS.intersection(payload):
                self.replace_file("config.json", json.dumps(model, indent=2, ensure_ascii=False) + "\n")

    def subprocess_environment(self) -> dict[str, str]:
        environment = os.environ.copy()
        for key in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", *SETTING_ENV_KEYS.values()):
            environment.pop(key, None)
        environment.update(self.read_environment())
        environment["PYTHONNOUSERSITE"] = "1"
        return environment
