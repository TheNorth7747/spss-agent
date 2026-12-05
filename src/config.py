"""项目配置管理：基于 python-dotenv 与 Pydantic v2。"""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BUNDLE_ROOT = Path(sys._MEIPASS).resolve()  # type: ignore[attr-defined]
    _app_dir_env = os.getenv("SPSS_AGENT_APP_DIR", "").strip()
    APP_BASE_DIR = Path(_app_dir_env).resolve() if _app_dir_env else Path(sys.executable).resolve().parent
else:
    BUNDLE_ROOT = Path(__file__).resolve().parent.parent
    APP_BASE_DIR = BUNDLE_ROOT

PROJECT_ROOT = BUNDLE_ROOT


class AppConfig(BaseModel):
    """全局应用配置模型。"""

    project_root: Path = Field(default=BUNDLE_ROOT)
    templates_dir: Path = Field(default=BUNDLE_ROOT / "templates" / "spss")
    workspace_dir: Path = Field(default=APP_BASE_DIR / "workspace")
    spss_executable_path: Optional[Path] = None
    process_macro_path: Optional[Path] = None
    llm_api_key: Optional[str] = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_retry_policy: Literal["default", "aggressive", "none"] = "default"

    def ensure_workspace(self) -> Path:
        """确保工作区目录存在并返回绝对路径。"""
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        return self.workspace_dir

    def create_run_dir(self, prefix: str = "run") -> Path:
        """创建独立归档目录 workspace/run_YYYYMMDD_HHMMSS/（碰撞时追加序号）。"""
        ws = self.ensure_workspace()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        candidate = ws / f"{prefix}_{stamp}"
        counter = 1
        while candidate.exists():
            candidate = ws / f"{prefix}_{stamp}_{counter:02d}"
            counter += 1
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate


def load_config(
    env_file: Optional[Path | str] = None,
    override: bool = False,
) -> AppConfig:
    """加载 .env 与环境变量并构建 AppConfig 实例。"""
    dotenv_path = Path(env_file) if env_file is not None else APP_BASE_DIR / ".env"
    if dotenv_path.exists():
        load_dotenv(dotenv_path=dotenv_path, override=override)

    workspace_raw = os.getenv("WORKSPACE_DIR", "workspace").strip() or "workspace"
    workspace_path = Path(workspace_raw)
    if not workspace_path.is_absolute():
        workspace_path = (APP_BASE_DIR / workspace_path).resolve()

    spss_raw = os.getenv("SPSS_EXECUTABLE_PATH", "").strip()
    spss_path = Path(spss_raw) if spss_raw else None

    process_raw = os.getenv("PROCESS_MACRO_PATH", "").strip()
    process_path = Path(process_raw) if process_raw else None

    return AppConfig(
        project_root=BUNDLE_ROOT,
        templates_dir=(BUNDLE_ROOT / "templates" / "spss").resolve(),
        workspace_dir=workspace_path,
        spss_executable_path=spss_path,
        process_macro_path=process_path,
        llm_api_key=os.getenv("LLM_API_KEY") or None,
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
        llm_model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
    )


def get_config() -> AppConfig:
    """快捷获取当前配置。"""
    return load_config()
