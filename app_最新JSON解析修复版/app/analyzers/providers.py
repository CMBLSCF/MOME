from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ProviderPreset:
    key: str
    label: str
    base_url: str
    models: tuple[str, ...]
    supports_vision: bool
    note: str


PROVIDER_PRESETS: dict[str, ProviderPreset] = {
    "local": ProviderPreset(
        key="local",
        label="本地规则（默认、离线）",
        base_url="",
        models=(),
        supports_vision=False,
        note="不调用云端模型，仅根据应用、进程、窗口标题和项目规则生成记录。",
    ),
    "openai": ProviderPreset(
        key="openai",
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        models=("gpt-4.1-mini", "gpt-4.1", "gpt-4o-mini"),
        supports_vision=True,
        note="使用 OpenAI 官方 API；请填写账户实际可用且支持图片输入的模型。",
    ),
    "qwen": ProviderPreset(
        key="qwen",
        label="阿里云百炼 / 千问 Qwen",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        models=("qwen3.7-plus", "qwen3.7-max", "qwen3-vl-plus"),
        supports_vision=True,
        note="默认使用中国内地百炼兼容端点；国际站用户可修改 Base URL。",
    ),
    "deepseek": ProviderPreset(
        key="deepseek",
        label="DeepSeek",
        base_url="https://api.deepseek.com",
        models=("deepseek-v4-flash", "deepseek-chat", "deepseek-reasoner"),
        supports_vision=False,
        note="官方兼容接口默认用于文本总结；若所选端点和模型支持图片，可手动开启视觉输入。",
    ),
    "zhipu": ProviderPreset(
        key="zhipu",
        label="智谱 GLM",
        base_url="https://open.bigmodel.cn/api/paas/v4/",
        models=("glm-5v-turbo", "glm-4.6v", "glm-4.6v-flash"),
        supports_vision=True,
        note="使用智谱 OpenAI 兼容接口；视觉模型可用于屏幕理解。",
    ),
    "custom": ProviderPreset(
        key="custom",
        label="自定义 OpenAI 兼容接口",
        base_url="",
        models=(),
        supports_vision=False,
        note="适用于 Ollama、vLLM、LM Studio、公司网关或其他 OpenAI 兼容服务。",
    ),
}


def get_provider_preset(provider: str) -> ProviderPreset:
    return PROVIDER_PRESETS.get(provider, PROVIDER_PRESETS["local"])


def provider_label(provider: str) -> str:
    return get_provider_preset(provider).label
