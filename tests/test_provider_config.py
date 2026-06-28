from __future__ import annotations

import json

from app.analyzers.providers import get_provider_preset
from app.core.config import AppConfig, ConfigStore


def test_qwen_preset_contains_qwen37_and_vision():
    preset = get_provider_preset("qwen")
    assert "qwen3.7-plus" in preset.models
    assert preset.supports_vision is True
    assert "compatible-mode" in preset.base_url


def test_config_migrates_legacy_openai_settings(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "llm_provider": "openai",
                "llm_model": "gpt-4.1-mini",
                "cloud_image_upload_enabled": True,
            }
        ),
        encoding="utf-8",
    )
    config = ConfigStore(path).load()
    assert config.llm_supports_vision is True
    assert config.llm_base_url == "https://api.openai.com/v1"


def test_deepseek_defaults_to_text_only():
    preset = get_provider_preset("deepseek")
    config = AppConfig(
        llm_provider="deepseek",
        llm_model="",
        llm_base_url="",
        llm_supports_vision=False,
        cloud_image_upload_enabled=True,
    ).normalized()
    assert config.llm_model == preset.models[0]
    assert config.llm_base_url == preset.base_url
    assert config.llm_supports_vision is False
    assert config.cloud_image_upload_enabled is False
