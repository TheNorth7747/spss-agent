"""多提供商自定义模型管理与持久化存储（参照 DSH 模型设置规范）。"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Any, Literal, Optional

import httpx
from pydantic import BaseModel, Field

from src.config import APP_BASE_DIR, AppConfig
from src.desktop.settings_store import save_env_config

BUILTIN_PROVIDERS: list[dict[str, Any]] = [
    {
        "key": "deepseek",
        "name": "DeepSeek",
        "default_base_url": "https://api.deepseek.com/v1",
        "env_var": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-chat",
        "suggested_models": ["deepseek-chat", "deepseek-reasoner"],
    },
    {
        "key": "openai",
        "name": "OpenAI",
        "default_base_url": "https://api.openai.com/v1",
        "env_var": "OPENAI_API_KEY",
        "default_model": "gpt-4o-mini",
        "suggested_models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
    },
    {
        "key": "moonshot",
        "name": "Kimi (Moonshot)",
        "default_base_url": "https://api.moonshot.cn/v1",
        "env_var": "MOONSHOT_API_KEY",
        "default_model": "moonshot-v1-8k",
        "suggested_models": ["moonshot-v1-8k", "moonshot-v1-32k", "kimi-k2-0711-preview"],
    },
    {
        "key": "dashscope",
        "name": "通义千问 (Qwen)",
        "default_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "env_var": "DASHSCOPE_API_KEY",
        "default_model": "qwen-plus",
        "suggested_models": ["qwen-plus", "qwen-turbo", "qwen-max"],
    },
    {
        "key": "zhipu",
        "name": "智谱 GLM",
        "default_base_url": "https://open.bigmodel.cn/api/paas/v4",
        "env_var": "ZHIPU_API_KEY",
        "default_model": "glm-4-flash",
        "suggested_models": ["glm-4-flash", "glm-4-plus", "glm-4-air"],
    },
    {
        "key": "siliconflow",
        "name": "硅基流动 (SiliconFlow)",
        "default_base_url": "https://api.siliconflow.cn/v1",
        "env_var": "SILICONFLOW_API_KEY",
        "default_model": "Qwen/Qwen2.5-72B-Instruct",
        "suggested_models": ["Qwen/Qwen2.5-72B-Instruct", "deepseek-ai/DeepSeek-V3"],
    },
    {
        "key": "openrouter",
        "name": "OpenRouter",
        "default_base_url": "https://openrouter.ai/api/v1",
        "env_var": "OPENROUTER_API_KEY",
        "default_model": "openai/gpt-4o-mini",
        "suggested_models": ["openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet"],
    },
    {
        "key": "gemini",
        "name": "Google Gemini (OpenAI兼容)",
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "env_var": "GEMINI_API_KEY",
        "default_model": "gemini-2.5-flash",
        "suggested_models": ["gemini-2.5-flash", "gemini-2.5-pro"],
    },
    {
        "key": "ollama",
        "name": "Ollama (本地模型)",
        "default_base_url": "http://127.0.0.1:11434/v1",
        "env_var": "OLLAMA_API_KEY",
        "default_model": "qwen2.5:7b",
        "suggested_models": ["qwen2.5:7b", "llama3.1:8b"],
    },
]

BUILTIN_BY_KEY: dict[str, dict[str, Any]] = {p["key"]: p for p in BUILTIN_PROVIDERS}


class LLMProviderEntry(BaseModel):
    """单个模型提供商条目（内置第三方或自定义 API）。"""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    kind: Literal["builtin", "custom"] = "builtin"
    provider_type: Optional[str] = None
    api_key: str = ""
    base_url: str = ""
    retry_policy: Literal["default", "aggressive", "none"] = "default"
    models: list[str] = Field(default_factory=list)
    default_model: str = ""
    env_var: Optional[str] = None


class LLMProviderRegistry(BaseModel):
    """多提供商模型配置注册表。"""

    active_provider_id: Optional[str] = None
    active_model: str = ""
    providers: list[LLMProviderEntry] = Field(default_factory=list)


def get_providers_file_path(config_path: Optional[Path | str] = None) -> Path:
    if config_path is not None:
        return Path(config_path)
    return APP_BASE_DIR / "llm_providers.json"


def _slug_id(prefix: str, name: str, existing_ids: set[str]) -> str:
    base = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-") or prefix
    cand = base
    idx = 2
    while cand in existing_ids:
        cand = f"{base}-{idx}"
        idx += 1
    return cand


def resolve_provider_runtime(entry: LLMProviderEntry) -> dict[str, Any]:
    """解析提供商的环境变量状态、实际生效 URL / Key / 模型与绿红状态。"""
    meta = BUILTIN_BY_KEY.get(entry.provider_type or "") if entry.kind == "builtin" else None
    env_name = entry.env_var or (meta["env_var"] if meta else None)
    env_val = os.getenv(env_name, "").strip() if env_name else ""
    env_detected = bool(env_val)

    explicit_key = entry.api_key.strip()
    effective_key = explicit_key or env_val
    is_local_ollama = entry.kind == "builtin" and entry.provider_type == "ollama"

    effective_base_url = (
        entry.base_url.strip()
        or (meta["default_base_url"] if meta else "")
        or "https://api.openai.com/v1"
    )
    effective_model = (
        entry.default_model.strip()
        or (entry.models[0] if entry.models else "")
        or (meta["default_model"] if meta else "")
        or "gpt-4o-mini"
    )

    configured = bool(effective_key) or is_local_ollama
    return {
        "configured": configured,
        "env_var": env_name,
        "env_detected": env_detected,
        "effective_api_key": effective_key if effective_key else ("ollama" if is_local_ollama else ""),
        "effective_base_url": effective_base_url,
        "effective_model": effective_model,
    }


def load_provider_registry(
    config_path: Optional[Path | str] = None,
    app_config: Optional[AppConfig] = None,
) -> LLMProviderRegistry:
    """加载多提供商配置；若文件不存在则从内置目录与现有 .env 初始化。"""
    path = get_providers_file_path(config_path)
    if path.exists():
        try:
            return LLMProviderRegistry.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:
            pass

    ds_meta = BUILTIN_BY_KEY["deepseek"]
    providers: list[LLMProviderEntry] = [
        LLMProviderEntry(
            id="deepseek",
            name=ds_meta["name"],
            kind="builtin",
            provider_type="deepseek",
            api_key="",
            base_url="",
            retry_policy="default",
            models=[],
            default_model=ds_meta["default_model"],
            env_var=ds_meta["env_var"],
        )
    ]
    active_id = "deepseek"
    active_model = ds_meta["default_model"]

    if app_config and app_config.llm_api_key:
        custom_id = f"custom-{uuid.uuid4().hex[:6]}"
        providers.append(
            LLMProviderEntry(
                id=custom_id,
                name="默认模型配置 (.env)",
                kind="custom",
                api_key=app_config.llm_api_key,
                base_url=app_config.llm_base_url,
                retry_policy=app_config.llm_retry_policy,
                models=[app_config.llm_model] if app_config.llm_model else [],
                default_model=app_config.llm_model or "gpt-4o-mini",
            )
        )
        active_id = custom_id
        active_model = app_config.llm_model or "gpt-4o-mini"

    return LLMProviderRegistry(
        active_provider_id=active_id,
        active_model=active_model,
        providers=providers,
    )


def sync_registry_to_app_config(
    registry: LLMProviderRegistry,
    app_config: AppConfig,
) -> AppConfig:
    """将当前激活的提供商与模型同步到 AppConfig。"""
    active = next(
        (p for p in registry.providers if p.id == registry.active_provider_id),
        registry.providers[0] if registry.providers else None,
    )
    if active is None:
        return app_config

    rt = resolve_provider_runtime(active)
    chosen_model = registry.active_model.strip() or rt["effective_model"]
    return app_config.model_copy(
        update={
            "llm_api_key": rt["effective_api_key"] or None,
            "llm_base_url": rt["effective_base_url"],
            "llm_model": chosen_model,
            "llm_retry_policy": active.retry_policy,
        }
    )


def save_provider_registry(
    registry: LLMProviderRegistry,
    config_path: Optional[Path | str] = None,
    app_config: Optional[AppConfig] = None,
    env_path: Optional[Path | str] = None,
) -> tuple[Path, Optional[AppConfig]]:
    """保存多提供商注册表到 JSON，并同步更新 .env 与 AppConfig。"""
    path = get_providers_file_path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(registry.model_dump_json(indent=2), encoding="utf-8")

    updated_cfg: Optional[AppConfig] = None
    if app_config is not None:
        updated_cfg = sync_registry_to_app_config(registry, app_config)
        save_env_config(updated_cfg, env_path=env_path)
    return path, updated_cfg


def build_new_provider_id(name: str, kind: str, existing_ids: set[str]) -> str:
    return _slug_id("custom" if kind == "custom" else "provider", name, existing_ids)


def fetch_remote_models(base_url: str, api_key: str = "", timeout: float = 12.0) -> list[str]:
    """请求 OpenAI 兼容接口 GET /models 获取可用模型 ID 列表。"""
    clean_url = base_url.strip().rstrip("/")
    if not clean_url:
        raise ValueError("API 地址不能为空")
    endpoint = f"{clean_url}/models"
    headers = {"Accept": "application/json"}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    with httpx.Client(timeout=timeout) as client:
        resp = client.get(endpoint, headers=headers)
        resp.raise_for_status()
        payload = resp.json()

    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("接口返回格式不符合 OpenAI /models 规范（缺少 data 列表）")

    ids = sorted({str(item["id"]).strip() for item in items if isinstance(item, dict) and item.get("id")})
    return ids
