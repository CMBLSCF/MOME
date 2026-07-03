from __future__ import annotations

import os

SERVICE_NAME = "WorkLogAgent"
LEGACY_OPENAI_USERNAME = "openai_api_key"

PROVIDER_ENV_VARS: dict[str, tuple[str, ...]] = {
    "openai": ("OPENAI_API_KEY",),
    "qwen": ("DASHSCOPE_API_KEY", "QWEN_API_KEY"),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "zhipu": ("ZHIPU_API_KEY", "ZHIPUAI_API_KEY", "BIGMODEL_API_KEY"),
    "custom": ("OPENAI_COMPATIBLE_API_KEY",),
}


def _username(provider: str) -> str:
    return f"api_key:{provider.strip().lower()}"


def get_api_key(provider: str) -> str:
    provider = provider.strip().lower()
    for env_name in PROVIDER_ENV_VARS.get(provider, ()):
        env_key = os.getenv(env_name, "").strip()
        if env_key:
            return env_key
    try:
        import keyring

        value = (keyring.get_password(SERVICE_NAME, _username(provider)) or "").strip()
        if value:
            return value
        if provider == "openai":
            return (keyring.get_password(SERVICE_NAME, LEGACY_OPENAI_USERNAME) or "").strip()
    except Exception:
        return ""
    return ""


def set_api_key(provider: str, value: str) -> None:
    provider = provider.strip().lower()
    value = value.strip()
    if provider == "local":
        return
    try:
        import keyring

        username = _username(provider)
        if value:
            keyring.set_password(SERVICE_NAME, username, value)
        else:
            try:
                keyring.delete_password(SERVICE_NAME, username)
            except Exception:
                pass
    except Exception as exc:
        env_hint = PROVIDER_ENV_VARS.get(provider, ("对应的 API_KEY 环境变量",))[0]
        raise RuntimeError(f"无法访问系统凭据存储，请改用 {env_hint} 环境变量。") from exc


def get_openai_api_key() -> str:
    """0.1.x compatibility wrapper."""
    return get_api_key("openai")


def set_openai_api_key(value: str) -> None:
    """0.1.x compatibility wrapper."""
    set_api_key("openai", value)
