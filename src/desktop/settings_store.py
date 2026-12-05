"""Windows 本机 SPSS 自动扫描与 .env 图形化持久化存储。"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

from src.config import APP_BASE_DIR, AppConfig

_VERSION_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _version_sort_key(path: Path) -> tuple[float, str]:
    matches = _VERSION_RE.findall(str(path))
    ver = float(matches[-1]) if matches else 0.0
    return (ver, str(path))


def discover_spss_executables(extra_roots: Optional[list[Path]] = None) -> list[Path]:
    """自动扫描 Windows 常见 IBM SPSS Statistics 安装路径（stats.exe / spssb.exe）。"""
    roots: list[Path] = []
    for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        val = os.environ.get(env_key)
        if val:
            roots.append(Path(val))
    if extra_roots:
        roots.extend(extra_roots)

    candidates: list[Path] = []
    patterns = (
        "IBM/SPSS/Statistics/*/stats.exe",
        "IBM/SPSS/Statistics/*/spssb.exe",
        "IBM/SPSS Statistics/stats.exe",
        "IBM/SPSS Statistics/spssb.exe",
        "IBM/SPSS/Statistics*/stats.exe",
        "SPSS/*/stats.exe",
    )
    for root in roots:
        if not root.exists():
            continue
        for pat in patterns:
            try:
                for p in root.glob(pat):
                    if p.is_file():
                        candidates.append(p.resolve())
            except OSError:
                continue

    unique: dict[str, Path] = {}
    for p in candidates:
        unique[str(p).lower()] = p
    return sorted(unique.values(), key=_version_sort_key, reverse=True)


def save_env_config(
    config: AppConfig,
    env_path: Optional[Path | str] = None,
) -> Path:
    """将 AppConfig 安全写入 .env 文件，保留未管理的已有配置项。"""
    target = Path(env_path) if env_path is not None else APP_BASE_DIR / ".env"
    target.parent.mkdir(parents=True, exist_ok=True)

    managed = {
        "LLM_API_KEY": config.llm_api_key or "",
        "LLM_BASE_URL": config.llm_base_url or "https://api.openai.com/v1",
        "LLM_MODEL": config.llm_model or "gpt-4o-mini",
        "SPSS_EXECUTABLE_PATH": str(config.spss_executable_path) if config.spss_executable_path else "",
        "PROCESS_MACRO_PATH": str(config.process_macro_path) if config.process_macro_path else "",
        "WORKSPACE_DIR": str(config.workspace_dir),
    }

    existing_lines: list[str] = []
    seen_keys: set[str] = set()
    if target.exists():
        for raw_line in target.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#") or "=" not in raw_line:
                existing_lines.append(raw_line)
                continue
            key = raw_line.split("=", 1)[0].strip()
            if key in managed:
                existing_lines.append(f"{key}={managed[key]}")
                seen_keys.add(key)
            else:
                existing_lines.append(raw_line)

    for key, val in managed.items():
        if key not in seen_keys:
            existing_lines.append(f"{key}={val}")

    target.write_text("\n".join(existing_lines).rstrip() + "\n", encoding="utf-8")
    return target
