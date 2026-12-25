"""FastAPI 数据与 AI 引擎服务：为 TS+React 前端与 Tauri 桌面壳提供本地 REST API。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Literal, Optional

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.api.session import LocalSessionManager
from src.config import PROJECT_ROOT, AppConfig
from src.desktop.folder_picker import pick_directory_dialog
from src.desktop.settings_store import discover_spss_executables, save_env_config
from src.llm.provider_store import (
    BUILTIN_BY_KEY,
    BUILTIN_PROVIDERS,
    LLMProviderEntry,
    LLMProviderRegistry,
    build_new_provider_id,
    fetch_remote_models,
    get_providers_file_path,
    load_provider_registry,
    resolve_provider_runtime,
    save_provider_registry,
    sync_registry_to_app_config,
)
from src.schemas.analysis import AnalysisPipelineConfig
from src.schemas.charts import AggregationType, ChartPalette, ChartSpec, ChartType
from src.schemas.cleaning import CleaningRuleConfig, ScaleDimensionConfig, VariableMapping


class SettingsUpdateRequest(BaseModel):
    spss_executable_path: Optional[str] = None
    process_macro_path: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"


class OpenPathRequest(BaseModel):
    path: str


class PickFolderRequest(BaseModel):
    title: str = "选择保存文件夹"
    initial_dir: Optional[str] = None


class DimensionsUpdateRequest(BaseModel):
    dimensions: list[ScaleDimensionConfig]


class MappingsUpdateRequest(BaseModel):
    mappings: list[VariableMapping]


class AiParseScaleRequest(BaseModel):
    scale_description: str = Field(default="")


class CleanDiagnoseRequest(BaseModel):
    rules: CleaningRuleConfig


class AiPlanRequest(BaseModel):
    research_request: str = Field(..., min_length=1)


class ExportAllRequest(BaseModel):
    target_dir: Optional[str] = None


class ChartPatchRequest(BaseModel):
    chart_type: Optional[ChartType] = None
    title: Optional[str] = None
    aggregation: Optional[AggregationType] = None
    palette: Optional[ChartPalette] = None
    show_values: Optional[bool] = None
    show_error_bars: Optional[bool] = None
    legend_position: Optional[Literal["bottom", "top_right", "none"]] = None
    x_label: Optional[str] = None
    y_label: Optional[str] = None
    included_in_export: Optional[bool] = None


class ProviderUpsertRequest(BaseModel):
    id: Optional[str] = None
    name: str = Field(..., min_length=1)
    kind: str = "builtin"
    provider_type: Optional[str] = None
    api_key: str = ""
    base_url: str = ""
    retry_policy: str = "default"
    models: list[str] = Field(default_factory=list)
    default_model: str = ""
    env_var: Optional[str] = None
    set_active: bool = True


class SetActiveModelRequest(BaseModel):
    provider_id: str
    model: str = ""


class FetchModelsRequest(BaseModel):
    base_url: str = ""
    api_key: str = ""
    provider_type: Optional[str] = None
    provider_id: Optional[str] = None


def _settings_payload(cfg: AppConfig) -> dict[str, Any]:
    spss_exists = bool(cfg.spss_executable_path and cfg.spss_executable_path.exists())
    return {
        "spss_executable_path": str(cfg.spss_executable_path) if cfg.spss_executable_path else "",
        "spss_available": spss_exists,
        "process_macro_path": str(cfg.process_macro_path) if cfg.process_macro_path else "",
        "llm_api_key": cfg.llm_api_key or "",
        "llm_base_url": cfg.llm_base_url,
        "llm_model": cfg.llm_model,
        "workspace_dir": str(cfg.workspace_dir),
    }


def create_app(
    config: Optional[AppConfig] = None,
    env_path: Optional[Path] = None,
) -> FastAPI:
    """构建配置完整的 FastAPI 应用实例。"""
    app = FastAPI(title="spss-agent Local Engine", version="0.3.0")
    session = LocalSessionManager(config=config)
    providers_path = (env_path.parent / "llm_providers.json") if env_path else get_providers_file_path()
    registry: LLMProviderRegistry = load_provider_registry(
        config_path=providers_path,
        app_config=session.config,
    )
    session.config = sync_registry_to_app_config(registry, session.config)
    app.state.session = session

    def _providers_payload() -> dict[str, Any]:
        items = []
        for p in registry.providers:
            rt = resolve_provider_runtime(p)
            items.append(
                {
                    **p.model_dump(mode="json"),
                    "configured": rt["configured"],
                    "env_detected": rt["env_detected"],
                    "env_var": rt["env_var"],
                    "effective_base_url": rt["effective_base_url"],
                    "effective_model": rt["effective_model"],
                }
            )
        return {
            "builtin_catalog": BUILTIN_PROVIDERS,
            "providers": items,
            "active_provider_id": registry.active_provider_id,
            "active_model": registry.active_model,
            "config_file_path": str(providers_path),
        }

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://tauri.localhost",
            "https://tauri.localhost",
            "tauri://localhost",
        ],
        allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # 系统与配置接口
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        cfg = session.config
        return {
            "status": "ok",
            "version": "0.3.0",
            "spss_available": bool(cfg.spss_executable_path and cfg.spss_executable_path.exists()),
            "workspace_dir": str(cfg.workspace_dir),
        }

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        return session.to_summary_dict()

    @app.post("/api/session/reset")
    def reset_session() -> dict[str, Any]:
        session.reset_all()
        return session.to_summary_dict()

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return _settings_payload(session.config)

    @app.post("/api/settings")
    def update_settings(req: SettingsUpdateRequest) -> dict[str, Any]:
        spss_raw = (req.spss_executable_path or "").strip()
        proc_raw = (req.process_macro_path or "").strip()
        with session.lock:
            session.config = session.config.model_copy(
                update={
                    "spss_executable_path": Path(spss_raw) if spss_raw else None,
                    "process_macro_path": Path(proc_raw) if proc_raw else None,
                    "llm_api_key": (req.llm_api_key or "").strip() or None,
                    "llm_base_url": req.llm_base_url.strip() or "https://api.openai.com/v1",
                    "llm_model": req.llm_model.strip() or "gpt-4o-mini",
                }
            )
            save_env_config(session.config, env_path=env_path)
            return _settings_payload(session.config)

    @app.post("/api/settings/scan-spss")
    def scan_spss() -> dict[str, Any]:
        found = [str(p) for p in discover_spss_executables()]
        return {"found": found}

    @app.post("/api/system/open-path")
    def open_path(req: OpenPathRequest) -> dict[str, Any]:
        target = Path(req.path)
        if not target.exists():
            raise HTTPException(status_code=404, detail=f"路径不存在: {target}")
        if hasattr(os, "startfile"):
            os.startfile(str(target))
        return {"opened": str(target)}

    @app.post("/api/system/pick-folder")
    def pick_folder(req: Optional[PickFolderRequest] = None) -> dict[str, Any]:
        payload = req or PickFolderRequest()
        try:
            picked = pick_directory_dialog(
                title=payload.title,
                initial_dir=payload.initial_dir,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"打开文件夹选择器失败: {exc}") from exc
        return {"path": picked, "cancelled": picked is None}

    # ------------------------------------------------------------------
    # 多提供商自定义模型管理接口 (参照 DSH 模型设置)
    # ------------------------------------------------------------------
    @app.get("/api/llm/providers")
    def get_llm_providers() -> dict[str, Any]:
        with session.lock:
            return _providers_payload()

    @app.post("/api/llm/providers")
    def upsert_llm_provider(req: ProviderUpsertRequest) -> dict[str, Any]:
        with session.lock:
            existing_ids = {p.id for p in registry.providers}
            entry_id = req.id.strip() if req.id and req.id.strip() else None
            if entry_id is None:
                if req.kind == "builtin" and req.provider_type:
                    # 内置提供商若尚未添加则用 provider_type 作 ID，若已存在则更新或派生
                    entry_id = (
                        req.provider_type
                        if req.provider_type not in existing_ids
                        else build_new_provider_id(req.name, req.kind, existing_ids)
                    )
                else:
                    entry_id = build_new_provider_id(req.name, req.kind, existing_ids)

            meta = BUILTIN_BY_KEY.get(req.provider_type or "") if req.kind == "builtin" else None
            entry = LLMProviderEntry(
                id=entry_id,
                name=req.name.strip(),
                kind="custom" if req.kind == "custom" else "builtin",
                provider_type=req.provider_type if req.kind == "builtin" else None,
                api_key=req.api_key.strip(),
                base_url=req.base_url.strip(),
                retry_policy=(
                    req.retry_policy
                    if req.retry_policy in {"default", "aggressive", "none"}
                    else "default"
                ),
                models=[m.strip() for m in req.models if m.strip()],
                default_model=(
                    req.default_model.strip()
                    or (req.models[0].strip() if req.models else "")
                    or (meta["default_model"] if meta else "")
                ),
                env_var=req.env_var or (meta["env_var"] if meta else None),
            )

            replaced = False
            for idx, cur in enumerate(registry.providers):
                if cur.id == entry_id:
                    registry.providers[idx] = entry
                    replaced = True
                    break
            if not replaced:
                registry.providers.append(entry)

            if req.set_active or not registry.active_provider_id:
                registry.active_provider_id = entry.id
                rt = resolve_provider_runtime(entry)
                registry.active_model = rt["effective_model"]

            _, updated_cfg = save_provider_registry(
                registry,
                config_path=providers_path,
                app_config=session.config,
                env_path=env_path,
            )
            if updated_cfg is not None:
                session.config = updated_cfg
            return _providers_payload()

    @app.delete("/api/llm/providers/{provider_id}")
    def delete_llm_provider(provider_id: str) -> dict[str, Any]:
        with session.lock:
            before = len(registry.providers)
            registry.providers = [p for p in registry.providers if p.id != provider_id]
            if len(registry.providers) == before:
                raise HTTPException(status_code=404, detail=f"未找到提供商: {provider_id}")
            if registry.active_provider_id == provider_id:
                if registry.providers:
                    first = registry.providers[0]
                    registry.active_provider_id = first.id
                    registry.active_model = resolve_provider_runtime(first)["effective_model"]
                else:
                    registry.active_provider_id = None
                    registry.active_model = ""
            _, updated_cfg = save_provider_registry(
                registry,
                config_path=providers_path,
                app_config=session.config,
                env_path=env_path,
            )
            if updated_cfg is not None:
                session.config = updated_cfg
            return _providers_payload()

    @app.post("/api/llm/active")
    def set_active_llm(req: SetActiveModelRequest) -> dict[str, Any]:
        with session.lock:
            target = next((p for p in registry.providers if p.id == req.provider_id), None)
            if target is None:
                raise HTTPException(status_code=404, detail=f"未找到提供商: {req.provider_id}")
            registry.active_provider_id = target.id
            chosen_model = req.model.strip() or resolve_provider_runtime(target)["effective_model"]
            registry.active_model = chosen_model
            _, updated_cfg = save_provider_registry(
                registry,
                config_path=providers_path,
                app_config=session.config,
                env_path=env_path,
            )
            if updated_cfg is not None:
                session.config = updated_cfg
            return _providers_payload()

    @app.post("/api/llm/fetch-models")
    def api_fetch_llm_models(req: FetchModelsRequest) -> dict[str, Any]:
        base_url = req.base_url.strip()
        api_key = req.api_key.strip()
        if not base_url and req.provider_type and req.provider_type in BUILTIN_BY_KEY:
            base_url = BUILTIN_BY_KEY[req.provider_type]["default_base_url"]
        if not api_key and req.provider_id:
            existing = next((p for p in registry.providers if p.id == req.provider_id), None)
            if existing:
                api_key = resolve_provider_runtime(existing)["effective_api_key"]
        if not api_key and req.provider_type and req.provider_type in BUILTIN_BY_KEY:
            env_k = BUILTIN_BY_KEY[req.provider_type].get("env_var")
            if env_k:
                api_key = os.getenv(env_k, "").strip()
        try:
            models = fetch_remote_models(base_url=base_url, api_key=api_key)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"获取可用模型失败: {exc}") from exc
        return {"models": models}

    @app.post("/api/llm/open-config")
    def open_llm_config() -> dict[str, Any]:
        if not providers_path.exists():
            save_provider_registry(registry, config_path=providers_path)
        if hasattr(os, "startfile"):
            os.startfile(str(providers_path))
        return {"path": str(providers_path)}

    # ------------------------------------------------------------------
    # Step 1: 数据导入与量表映射
    # ------------------------------------------------------------------
    @app.post("/api/step1/upload")
    async def step1_upload(file: UploadFile = File(...)) -> dict[str, Any]:
        suffix = Path(file.filename or "survey.csv").suffix.lower()
        if suffix not in {".xlsx", ".xls", ".csv", ".sav"}:
            raise HTTPException(status_code=400, detail=f"不支持的文件格式: {suffix}")
        content = await file.read()
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            tmp_path = Path(tmp.name)
        try:
            from src.core.data_loader import load_survey_data

            ds = load_survey_data(tmp_path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"解析问卷文件失败: {exc}") from exc
        finally:
            tmp_path.unlink(missing_ok=True)

        with session.lock:
            session.is_demo_mode = False
            session.stale_steps = []
            session.dataset_name = file.filename or "uploaded_survey"
            session.dataset = ds
            session.dimensions = []
            session.reset_downstream(from_step=1, track_stale=False)
        return session.to_summary_dict()

    @app.post("/api/step1/load-demo")
    def step1_load_demo() -> dict[str, Any]:
        sample = PROJECT_ROOT / "tests" / "fixtures" / "sample_edu_psych_survey.csv"
        if not sample.exists():
            raise HTTPException(status_code=404, detail=f"未找到示例问卷: {sample}")
        from src.core.data_loader import load_survey_data

        ds = load_survey_data(sample)
        by_orig = {m.original_name: m.spss_name for m in ds.mappings}
        # 为示例数据补充清晰的性别与组别值标签
        demo_val_labels = {
            by_orig["性别"]: {1: "男", 2: "女"},
            by_orig["组别"]: {1: "对照班", 2: "实验班"},
        }
        for m in ds.mappings:
            if m.spss_name in demo_val_labels and not m.value_labels:
                m.value_labels = demo_val_labels[m.spss_name]
                ds.value_labels[m.spss_name] = demo_val_labels[m.spss_name]

        dims = [
            ScaleDimensionConfig(
                name="Motivation",
                label="学习动机",
                items=[
                    by_orig["1.我对学习有浓厚兴趣"],
                    by_orig["2.我愿意主动完成学习任务"],
                    by_orig["3.我经常感到学习毫无意义(反向)"],
                    by_orig["4.遇到困难我也能坚持学习"],
                ],
                reverse_items=[by_orig["3.我经常感到学习毫无意义(反向)"]],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
            ScaleDimensionConfig(
                name="SelfEfficacy",
                label="自我效能感",
                items=[
                    by_orig["5.我相信自己能学好这门课"],
                    by_orig["6.我有能力解决学习难题"],
                    by_orig["7.我能有效管理学习情绪"],
                ],
                reverse_items=[],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
            ScaleDimensionConfig(
                name="MentalHealth",
                label="心理健康",
                items=[
                    by_orig["8.我感到心情愉悦且有活力"],
                    by_orig["9.我常常感到焦虑和压抑(反向)"],
                    by_orig["10.我能积极应对学业压力"],
                ],
                reverse_items=[by_orig["9.我常常感到焦虑和压抑(反向)"]],
                min_val=1.0,
                max_val=5.0,
                aggregation="mean",
            ),
        ]
        with session.lock:
            session.is_demo_mode = True
            session.stale_steps = []
            session.dataset_name = sample.name
            session.dataset = ds
            session.dimensions = dims
            session.reset_downstream(from_step=1, track_stale=False)
        return session.to_summary_dict()

    @app.post("/api/step1/mappings")
    def step1_update_mappings(req: MappingsUpdateRequest) -> dict[str, Any]:
        if session.dataset is None:
            raise HTTPException(status_code=400, detail="请先导入问卷数据")
        with session.lock:
            by_spss = {m.spss_name: m for m in req.mappings}
            updated_list: list[VariableMapping] = []
            for old_m in session.dataset.mappings:
                new_m = by_spss.get(old_m.spss_name, old_m)
                updated_list.append(new_m)
                session.dataset.variable_labels[new_m.spss_name] = new_m.label or new_m.original_name
                if new_m.value_labels:
                    session.dataset.value_labels[new_m.spss_name] = dict(new_m.value_labels)
                else:
                    session.dataset.value_labels.pop(new_m.spss_name, None)
            session.dataset.mappings = updated_list
            session.reset_downstream(from_step=1, track_stale=True)
        return session.to_summary_dict()

    @app.post("/api/step1/dimensions")
    def step1_update_dimensions(req: DimensionsUpdateRequest) -> dict[str, Any]:
        with session.lock:
            session.dimensions = list(req.dimensions)
            session.reset_downstream(from_step=1, track_stale=True)
        return session.to_summary_dict()

    @app.post("/api/step1/ai-parse-scale")
    def step1_ai_parse_scale(req: AiParseScaleRequest) -> dict[str, Any]:
        if session.dataset is None:
            raise HTTPException(status_code=400, detail="请先导入问卷数据")
        desc = req.scale_description.strip()
        if not desc:
            desc = (
                "请直接根据上方全部字段的原始中文题干文本、序号规律及“(反向)”标记，"
                "自动归纳量表维度、对应题项 spss_name 列表与反向计分题列表。"
            )
        try:
            from src.llm.client import LLMClient

            client = LLMClient.from_config(session.config)
            suggestion = client.parse_scale_structure(session.dataset.mappings, desc)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"AI 识别失败: {exc}") from exc
        with session.lock:
            session.dimensions = list(suggestion.dimensions)
            session.reset_downstream(from_step=1, track_stale=True)
        return session.to_summary_dict()

    # ------------------------------------------------------------------
    # Step 2: 废卷筛查与本地信效度诊断
    # ------------------------------------------------------------------
    @app.post("/api/step2/clean-diagnose")
    def step2_clean_diagnose(req: CleanDiagnoseRequest) -> dict[str, Any]:
        if session.dataset is None:
            raise HTTPException(status_code=400, detail="请先导入问卷数据")
        rules = req.rules.model_copy(
            update={
                "dimensions": req.rules.dimensions or list(session.dimensions),
                "variable_mappings": req.rules.variable_mappings or list(session.dataset.mappings),
            }
        )
        from src.core.cleaner import clean_survey_data
        from src.core.diagnostics import run_diagnostics

        cleaned_df, summary = clean_survey_data(session.dataset.df, rules)
        diag = run_diagnostics(cleaned_df, rules.dimensions)
        with session.lock:
            session.cleaning_rules = rules
            session.cleaned_df = cleaned_df
            session.cleaning_summary = summary
            session.diagnostics = diag
            session.mark_step_fresh(2)
            session.reset_downstream(from_step=2, track_stale=True)
        return session.to_summary_dict()

    @app.post("/api/step2/apply-delete-suggestions")
    def step2_apply_delete_suggestions() -> dict[str, Any]:
        if session.dataset is None or session.diagnostics is None or session.cleaning_rules is None:
            raise HTTPException(status_code=400, detail="请先执行清洗与信效度体检")
        to_drop: dict[str, set[str]] = {}
        for rel in session.diagnostics.reliability:
            bad = {it.item for it in rel.items if it.suggest_delete}
            if bad:
                to_drop[rel.dimension] = bad
        if not to_drop:
            return session.to_summary_dict()

        updated_dims = []
        for d in session.dimensions:
            drop_set = to_drop.get(d.name, set())
            new_items = [it for it in d.items if it not in drop_set]
            new_rev = [it for it in d.reverse_items if it not in drop_set]
            if len(new_items) >= 2:
                updated_dims.append(d.model_copy(update={"items": new_items, "reverse_items": new_rev}))
            else:
                updated_dims.append(d)

        from src.core.cleaner import clean_survey_data
        from src.core.diagnostics import run_diagnostics

        rules = session.cleaning_rules.model_copy(update={"dimensions": updated_dims})
        cleaned_df, summary = clean_survey_data(session.dataset.df, rules)
        diag = run_diagnostics(cleaned_df, updated_dims)
        with session.lock:
            session.dimensions = updated_dims
            session.cleaning_rules = rules
            session.cleaned_df = cleaned_df
            session.cleaning_summary = summary
            session.diagnostics = diag
            session.mark_step_fresh(2)
            session.reset_downstream(from_step=2, track_stale=True)
        return session.to_summary_dict()

    # ------------------------------------------------------------------
    # Step 3: 统计分析配置与语法编译
    # ------------------------------------------------------------------
    @app.post("/api/step3/compile")
    def step3_compile(pipeline: AnalysisPipelineConfig) -> dict[str, Any]:
        bound = pipeline.model_copy(
            update={
                "cleaning": pipeline.cleaning or session.cleaning_rules,
                "process_macro_path": pipeline.process_macro_path
                or (
                    str(session.config.process_macro_path)
                    if session.config.process_macro_path
                    else None
                ),
            }
        )
        try:
            from src.core.syntax_builder import SyntaxBuilder, validate_oms_balance

            builder = SyntaxBuilder(session.config.templates_dir)
            syntax = builder.build_pipeline_syntax(bound)
            balanced, errs = validate_oms_balance(syntax)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"语法编译或变量校验失败: {exc}") from exc
        if not balanced:
            raise HTTPException(status_code=400, detail=f"OMS 闭合校验失败: {'; '.join(errs)}")
        with session.lock:
            session.pipeline_config = bound
            session.generated_syntax = syntax
            session.oms_balanced = balanced
            session.mark_step_fresh(3)
            session.reset_downstream(from_step=3, track_stale=True)
        return session.to_summary_dict()

    @app.post("/api/step3/ai-plan")
    def step3_ai_plan(req: AiPlanRequest) -> dict[str, Any]:
        cols = session.available_columns()
        if not cols:
            raise HTTPException(status_code=400, detail="请先导入问卷数据")
        ds = session.dataset
        avail = [
            {"spss_name": c, "label": ds.variable_labels.get(c, c) if ds else c}
            for c in cols
        ]
        try:
            from src.llm.client import LLMClient

            client = LLMClient.from_config(session.config)
            planned = client.plan_analysis_from_nl(avail, req.research_request)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"AI 规划失败: {exc}") from exc
        return step3_compile(planned)

    # ------------------------------------------------------------------
    # Step 4: SPSS 双模式执行与产物回读
    # ------------------------------------------------------------------
    def _active_df():
        if session.cleaned_df is not None:
            return session.cleaned_df
        if session.dataset is not None:
            return session.dataset.df
        return None

    def _chart_label_maps() -> tuple[dict[str, str], dict[str, dict[Any, str]]]:
        var_labels: dict[str, str] = {}
        value_labels: dict[str, dict[Any, str]] = {}
        if session.dataset is not None:
            var_labels.update(session.dataset.variable_labels)
            value_labels.update(session.dataset.value_labels)
            for mp in session.dataset.mappings:
                if mp.label:
                    var_labels[mp.spss_name] = mp.label
                if mp.value_labels:
                    value_labels[mp.spss_name] = dict(mp.value_labels)
        for dim in session.dimensions:
            if dim.label:
                var_labels[dim.name] = dim.label
        return var_labels, value_labels

    def _refresh_auto_charts() -> None:
        if session.parsed_bundle is None:
            return
        from src.exporters.statistical_charts import build_auto_chart_specs

        mappings = session.dataset.mappings if session.dataset else []
        auto_charts = build_auto_chart_specs(
            bundle=session.parsed_bundle,
            df=_active_df(),
            mappings=mappings,
            dimensions=session.dimensions,
        )
        custom_charts = [c for c in session.charts if c.source == "custom"]
        session.charts = auto_charts + custom_charts
        session.chart_files = {}
        session.chart_render_keys = {}

    def _chart_cache_key(spec: ChartSpec) -> str:
        payload = json.dumps(spec.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]

    def _render_chart_file(spec: ChartSpec, out_path: Path, save_svg: bool = False) -> Path:
        from src.exporters.statistical_charts import render_statistical_chart

        var_labels, value_labels = _chart_label_maps()
        return render_statistical_chart(
            spec=spec,
            output_path=out_path,
            df=_active_df(),
            bundle=session.parsed_bundle,
            var_labels=var_labels,
            value_labels=value_labels,
            dpi=300,
            save_svg=save_svg,
        )

    @app.post("/api/step4/run-native")
    def step4_run_native() -> dict[str, Any]:
        """默认内置确定性统计引擎：~30ms 秒算全部 5 模块（SPSS 27 / PROCESS v4.1 口径对齐）。"""
        df = _active_df()
        if df is None or session.pipeline_config is None:
            raise HTTPException(status_code=400, detail="请先在第 3 步编译分析方案")
        from src.core.native_stats import run_native_statistics

        var_labels, value_labels = _chart_label_maps()
        t0 = time.perf_counter()
        try:
            bundle = run_native_statistics(
                df=df,
                pipeline=session.pipeline_config,
                var_labels=var_labels,
                value_labels=value_labels,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"内置统计引擎执行失败: {exc}") from exc
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        with session.lock:
            session.engine_mode = "native"
            session.compute_elapsed_ms = elapsed_ms
            session.parsed_bundle = bundle
            session.preview_plots = {}
            _refresh_auto_charts()
            session.mark_step_fresh(4)
        return session.to_summary_dict()

    @app.post("/api/step4/run-auto")
    def step4_run_auto() -> dict[str, Any]:
        df = _active_df()
        if df is None or session.pipeline_config is None:
            raise HTTPException(status_code=400, detail="请先在第 3 步编译分析方案")
        from src.core.parsers.oms_xml_parser import parse_oms_xml_file
        from src.core.parsers.process_txt_parser import ProcessParseError, parse_process_txt_file
        from src.core.spss_runner import SPSSRunner

        runner = SPSSRunner(session.config)
        ds = session.dataset
        t0 = time.perf_counter()
        res = runner.run_silent(
            df=df,
            pipeline=session.pipeline_config,
            variable_labels=ds.variable_labels if ds else {},
            value_labels=ds.value_labels if ds else {},
        )
        bundle = None
        if res.outputs_ready.get("xml"):
            bundle = parse_oms_xml_file(res.xml_path)
            if res.process_txt_path and res.outputs_ready.get("process_txt"):
                try:
                    bundle.mediations = parse_process_txt_file(res.process_txt_path)
                except ProcessParseError as exc:
                    res = res.model_copy(
                        update={
                            "process_missing_warning": True,
                            "message": f"{res.message} PROCESS 解析提示: {exc}",
                        }
                    )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        with session.lock:
            session.spss_run_result = res
            if bundle is not None:
                session.engine_mode = "spss_auto"
                session.compute_elapsed_ms = elapsed_ms
                session.parsed_bundle = bundle
                session.preview_plots = {}
                _refresh_auto_charts()
                session.mark_step_fresh(4)
        return session.to_summary_dict()

    @app.post("/api/step4/export-bundle")
    def step4_export_bundle() -> dict[str, Any]:
        df = _active_df()
        if df is None or session.pipeline_config is None:
            raise HTTPException(status_code=400, detail="请先在第 3 步编译分析方案")
        from src.core.spss_runner import SPSSRunner

        runner = SPSSRunner(session.config)
        ds = session.dataset
        res = runner.prepare_manual_bundle(
            df=df,
            pipeline=session.pipeline_config,
            variable_labels=ds.variable_labels if ds else {},
            value_labels=ds.value_labels if ds else {},
        )
        with session.lock:
            session.spss_run_result = res
        return session.to_summary_dict()

    @app.post("/api/step4/check-and-parse")
    def step4_check_and_parse() -> dict[str, Any]:
        res = session.spss_run_result
        if res is None:
            raise HTTPException(status_code=400, detail="请先导出运行任务包")
        from src.core.parsers.oms_xml_parser import parse_oms_xml_file
        from src.core.parsers.process_txt_parser import ProcessParseError, parse_process_txt_file
        from src.core.spss_runner import SPSSRunner

        ready = SPSSRunner(session.config).check_outputs_ready(res.xml_path, res.process_txt_path)
        if not ready.get("xml"):
            raise HTTPException(status_code=404, detail=f"尚未检测到输出文件: {res.xml_path}")
        bundle = parse_oms_xml_file(res.xml_path)
        if res.process_txt_path and ready.get("process_txt"):
            try:
                bundle.mediations = parse_process_txt_file(res.process_txt_path)
            except ProcessParseError as exc:
                res = res.model_copy(
                    update={
                        "process_missing_warning": True,
                        "message": f"{res.message} PROCESS 解析提示: {exc}",
                    }
                )
        with session.lock:
            session.spss_run_result = res.model_copy(update={"outputs_ready": ready})
            session.engine_mode = "spss_manual"
            session.parsed_bundle = bundle
            session.preview_plots = {}
            _refresh_auto_charts()
            session.mark_step_fresh(4)
        return session.to_summary_dict()

    @app.post("/api/step4/upload-outputs")
    async def step4_upload_outputs(
        xml_file: UploadFile = File(...),
        txt_file: Optional[UploadFile] = File(default=None),
    ) -> dict[str, Any]:
        from src.core.parsers.oms_xml_parser import parse_oms_xml_file
        from src.core.parsers.process_txt_parser import parse_process_txt_file

        xml_bytes = await xml_file.read()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".xml") as xf:
            xf.write(xml_bytes)
            xml_path = Path(xf.name)
        txt_path: Optional[Path] = None
        try:
            bundle = parse_oms_xml_file(xml_path)
            if txt_file is not None:
                txt_bytes = await txt_file.read()
                with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tf:
                    tf.write(txt_bytes)
                    txt_path = Path(tf.name)
                bundle.mediations = parse_process_txt_file(txt_path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"解析输出文件失败: {exc}") from exc
        finally:
            xml_path.unlink(missing_ok=True)
            if txt_path is not None:
                txt_path.unlink(missing_ok=True)

        with session.lock:
            session.engine_mode = "spss_manual"
            session.parsed_bundle = bundle
            session.preview_plots = {}
            _refresh_auto_charts()
            session.mark_step_fresh(4)
        return session.to_summary_dict()

    @app.post("/api/step4/load-sample-outputs")
    def step4_load_sample_outputs() -> dict[str, Any]:
        from src.core.parsers.oms_xml_parser import parse_oms_xml_file
        from src.core.parsers.process_txt_parser import parse_process_txt_file

        fix_dir = PROJECT_ROOT / "tests" / "fixtures"
        xml_path = fix_dir / "sample_oms_output.xml"
        txt_path = fix_dir / "process_partial_mediation.txt"
        if not xml_path.exists():
            raise HTTPException(status_code=404, detail=f"未找到样例 XML: {xml_path}")
        bundle = parse_oms_xml_file(xml_path)
        if txt_path.exists():
            bundle.mediations = parse_process_txt_file(txt_path)
        with session.lock:
            session.is_demo_mode = True
            session.engine_mode = "sample"
            session.parsed_bundle = bundle
            session.preview_plots = {}
            _refresh_auto_charts()
            session.mark_step_fresh(4)
        return session.to_summary_dict()

    # ------------------------------------------------------------------
    # Step 5: 成果预览、AI 解读与文件导出
    # ------------------------------------------------------------------
    @app.get("/api/step5/plot/{index}/svg")
    def step5_get_plot_svg(index: int = 0) -> Response:
        """毫秒级纯矢量 SVG 中介路径图预览（零 Matplotlib 开销）。"""
        bundle = session.parsed_bundle
        if bundle is None or not bundle.mediations:
            raise HTTPException(status_code=404, detail="当前没有中介效应模型结果")
        if index < 0 or index >= len(bundle.mediations):
            raise HTTPException(status_code=404, detail="中介模型索引超出范围")
        from src.exporters.svg_charts import render_mediation_svg

        var_labels, _ = _chart_label_maps()
        svg = render_mediation_svg(bundle.mediations[index], var_labels=var_labels)
        return Response(content=svg.encode("utf-8"), media_type="image/svg+xml")

    @app.get("/api/step5/plot/{index}")
    def step5_get_plot(index: int = 0) -> Response:
        bundle = session.parsed_bundle
        if bundle is None or not bundle.mediations:
            raise HTTPException(status_code=404, detail="当前没有中介效应模型结果")
        if index < 0 or index >= len(bundle.mediations):
            raise HTTPException(status_code=404, detail="中介模型索引超出范围")

        png_path = session.preview_plots.get(index)
        if png_path is None or not png_path.exists():
            from src.exporters.mediation_plot import plot_mediation_diagram

            run_dir = (
                session.spss_run_result.run_dir
                if session.spss_run_result is not None
                else session.config.create_run_dir("preview")
            )
            png_path = run_dir / f"mediation_preview_{index + 1}.png"
            var_labels, _ = _chart_label_maps()
            plot_mediation_diagram(
                bundle.mediations[index],
                output_path=png_path,
                var_labels=var_labels,
                dpi=300,
                save_svg=False,
            )
            with session.lock:
                session.preview_plots[index] = png_path
        return Response(content=png_path.read_bytes(), media_type="image/png")

    @app.get("/api/step5/charts")
    def step5_list_charts() -> dict[str, Any]:
        with session.lock:
            return {"charts": [c.model_dump(mode="json") for c in session.charts]}

    @app.post("/api/step5/charts/custom")
    def step5_create_custom_chart(spec: ChartSpec) -> dict[str, Any]:
        if _active_df() is None and session.parsed_bundle is None:
            raise HTTPException(status_code=400, detail="请先导入数据或解析 SPSS 结果后再创建图表")
        chart_id = spec.id.strip() if spec.id and spec.id.strip() else f"custom_{uuid.uuid4().hex[:8]}"
        new_spec = spec.model_copy(update={"id": chart_id, "source": "custom"})
        var_labels, value_labels = _chart_label_maps()
        if not new_spec.title:
            if new_spec.y_vars:
                y_names = "、".join(var_labels.get(v, v) for v in new_spec.y_vars[:3])
                x_name = var_labels.get(new_spec.x_var, new_spec.x_var) if new_spec.x_var else ""
                new_spec = new_spec.model_copy(
                    update={"title": f"{x_name} — {y_names}" if x_name else y_names}
                )
            elif new_spec.x_var:
                x_name = var_labels.get(new_spec.x_var, new_spec.x_var)
                new_spec = new_spec.model_copy(update={"title": f"{x_name} 分布图"})

        # 使用 <0.5ms 纯 SVG 引擎做即时校验，省去预览阶段的 300 DPI 光栅化阻塞
        from src.exporters.svg_charts import render_statistical_chart_svg

        try:
            render_statistical_chart_svg(
                spec=new_spec,
                df=_active_df(),
                bundle=session.parsed_bundle,
                var_labels=var_labels,
                value_labels=value_labels,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"图表生成失败: {exc}") from exc

        with session.lock:
            session.charts = [c for c in session.charts if c.id != chart_id] + [new_spec]
            session.chart_files.pop(chart_id, None)
            session.chart_render_keys.pop(chart_id, None)
        return session.to_summary_dict()

    @app.patch("/api/step5/charts/{chart_id}")
    def step5_update_chart(chart_id: str, patch: ChartPatchRequest) -> dict[str, Any]:
        with session.lock:
            target_idx = next((i for i, c in enumerate(session.charts) if c.id == chart_id), None)
            if target_idx is None:
                raise HTTPException(status_code=404, detail=f"未找到图表: {chart_id}")
            updates = patch.model_dump(exclude_none=True)
            updated = session.charts[target_idx].model_copy(update=updates)
            session.charts[target_idx] = updated
            if set(updates.keys()) != {"included_in_export"}:
                session.chart_files.pop(chart_id, None)
                session.chart_render_keys.pop(chart_id, None)
        return session.to_summary_dict()

    @app.delete("/api/step5/charts/{chart_id}")
    def step5_delete_chart(chart_id: str) -> dict[str, Any]:
        with session.lock:
            before = len(session.charts)
            session.charts = [c for c in session.charts if c.id != chart_id]
            if len(session.charts) == before:
                raise HTTPException(status_code=404, detail=f"未找到图表: {chart_id}")
            session.chart_files.pop(chart_id, None)
            session.chart_render_keys.pop(chart_id, None)
        return session.to_summary_dict()

    @app.get("/api/step5/charts/{chart_id}/svg")
    def step5_get_chart_svg(chart_id: str) -> Response:
        """毫秒级纯矢量 SVG 图表预览（零磁盘 I/O，零 Matplotlib 开销）。"""
        spec = next((c for c in session.charts if c.id == chart_id), None)
        if spec is None:
            raise HTTPException(status_code=404, detail=f"未找到图表: {chart_id}")
        from src.exporters.svg_charts import render_statistical_chart_svg

        var_labels, value_labels = _chart_label_maps()
        try:
            svg = render_statistical_chart_svg(
                spec=spec,
                df=_active_df(),
                bundle=session.parsed_bundle,
                var_labels=var_labels,
                value_labels=value_labels,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"图表渲染失败: {exc}") from exc
        return Response(content=svg.encode("utf-8"), media_type="image/svg+xml")

    @app.get("/api/step5/charts/{chart_id}/image")
    def step5_get_chart_image(chart_id: str) -> Response:
        spec = next((c for c in session.charts if c.id == chart_id), None)
        if spec is None:
            raise HTTPException(status_code=404, detail=f"未找到图表: {chart_id}")
        cache_key = _chart_cache_key(spec)
        png_path = session.chart_files.get(chart_id)
        if (
            png_path is None
            or not png_path.exists()
            or session.chart_render_keys.get(chart_id) != cache_key
        ):
            run_dir = (
                session.spss_run_result.run_dir
                if session.spss_run_result is not None
                else session.config.create_run_dir("charts")
            )
            safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", chart_id)
            png_path = run_dir / f"chart_preview_{safe_id}.png"
            try:
                _render_chart_file(spec, png_path, save_svg=False)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"图表渲染失败: {exc}") from exc
            with session.lock:
                session.chart_files[chart_id] = png_path
                session.chart_render_keys[chart_id] = cache_key
        return Response(content=png_path.read_bytes(), media_type="image/png")

    @app.post("/api/step5/ai-interpret")
    def step5_ai_interpret() -> dict[str, Any]:
        bundle = session.parsed_bundle
        if bundle is None:
            raise HTTPException(status_code=400, detail="请先解析统计结果")
        from src.llm.client import LLMClient, audit_narrative_numbers

        var_labels, _ = _chart_label_maps()
        try:
            client = LLMClient.from_config(session.config)
            interp = client.generate_result_interpretation(bundle, var_labels)
            unmatched = audit_narrative_numbers(interp.academic_text, bundle)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"AI 解读生成失败: {exc}") from exc
        with session.lock:
            session.interpretation = interp
            session.interpretation_unmatched = unmatched
        return session.to_summary_dict()

    @app.post("/api/step5/export-all")
    def step5_export_all(req: Optional[ExportAllRequest] = None) -> dict[str, Any]:
        bundle = session.parsed_bundle
        if bundle is None:
            raise HTTPException(status_code=400, detail="请先解析统计结果")

        from src.exporters.docx_tables import export_analysis_report_docx
        from src.exporters.mediation_plot import plot_mediation_diagram
        from src.exporters.svg_charts import render_mediation_svg, render_statistical_chart_svg

        if req and req.target_dir and req.target_dir.strip():
            target_dir = Path(req.target_dir.strip()).expanduser().resolve()
        elif session.spss_run_result is not None:
            target_dir = session.spss_run_result.run_dir
        else:
            target_dir = session.config.create_run_dir("export")
        target_dir.mkdir(parents=True, exist_ok=True)

        var_labels, value_labels = _chart_label_maps()
        narrative = session.interpretation.academic_text if session.interpretation else None
        active_df = _active_df()

        stat_charts: list[tuple[ChartSpec, Path]] = []
        selected_charts = [c for c in session.charts if c.included_in_export]
        for idx, cspec in enumerate(selected_charts):
            safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", cspec.id or f"chart_{idx + 1}")
            c_png = target_dir / f"chart_{idx + 1}_{safe_id}.png"
            c_svg = c_png.with_suffix(".svg")
            cache_key = _chart_cache_key(cspec)
            try:
                cached_png = session.chart_files.get(cspec.id)
                if (
                    cached_png is not None
                    and cached_png.exists()
                    and session.chart_render_keys.get(cspec.id) == cache_key
                ):
                    if cached_png.resolve() != c_png.resolve():
                        shutil.copy2(cached_png, c_png)
                else:
                    _render_chart_file(cspec, c_png, save_svg=False)
                    with session.lock:
                        session.chart_files[cspec.id] = c_png
                        session.chart_render_keys[cspec.id] = cache_key

                # 极速直出矢量 SVG（<0.5ms），避免 Matplotlib 二次光栅/矢量双绘
                svg_str = render_statistical_chart_svg(
                    spec=cspec,
                    df=active_df,
                    bundle=bundle,
                    var_labels=var_labels,
                    value_labels=value_labels,
                )
                c_svg.write_text(svg_str, encoding="utf-8")
                stat_charts.append((cspec, c_png))
            except Exception:
                continue

        plots: list[Path] = []
        for idx, med in enumerate(bundle.mediations):
            m_png = target_dir / f"mediation_path_{idx + 1}.png"
            m_svg = m_png.with_suffix(".svg")
            cached_m = session.preview_plots.get(idx)
            if cached_m is not None and cached_m.exists():
                if cached_m.resolve() != m_png.resolve():
                    shutil.copy2(cached_m, m_png)
            else:
                plot_mediation_diagram(
                    med,
                    output_path=m_png,
                    var_labels=var_labels,
                    dpi=300,
                    save_svg=False,
                )
                with session.lock:
                    session.preview_plots[idx] = m_png
            m_svg.write_text(render_mediation_svg(med, var_labels=var_labels), encoding="utf-8")
            plots.append(m_png)

        docx_chart_images: list[tuple[str, Path]] = [
            (cspec.title or f"统计图表 {i + 1}", c_png)
            for i, (cspec, c_png) in enumerate(stat_charts)
        ]
        for idx, (med, p) in enumerate(zip(bundle.mediations, plots)):
            x_zh = var_labels.get(med.x, med.x)
            m_zh = "/".join(var_labels.get(m, m) for m in med.mediators)
            y_zh = var_labels.get(med.y, med.y)
            docx_chart_images.append((f"中介效应路径图（{x_zh} → {m_zh} → {y_zh}）", p))

        docx_path = export_analysis_report_docx(
            bundle=bundle,
            output_path=target_dir / "spss_agent_report.docx",
            var_labels=var_labels,
            narrative_text=narrative,
            chart_images=docx_chart_images,
        )

        zip_path = target_dir / "spss_agent_deliverables.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(docx_path, arcname=docx_path.name)
            for _, c_png in stat_charts:
                zf.write(c_png, arcname=c_png.name)
                c_svg = c_png.with_suffix(".svg")
                if c_svg.exists():
                    zf.write(c_svg, arcname=c_svg.name)
            for p in plots:
                zf.write(p, arcname=p.name)
                svg_p = p.with_suffix(".svg")
                if svg_p.exists():
                    zf.write(svg_p, arcname=svg_p.name)
            zf.writestr(
                "parsed_results.json",
                json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2),
            )

        artifacts: dict[str, Path] = {"docx": docx_path, "zip": zip_path}
        if plots:
            artifacts["png"] = plots[0]
            if plots[0].with_suffix(".svg").exists():
                artifacts["svg"] = plots[0].with_suffix(".svg")
        elif stat_charts:
            artifacts["png"] = stat_charts[0][1]
            if stat_charts[0][1].with_suffix(".svg").exists():
                artifacts["svg"] = stat_charts[0][1].with_suffix(".svg")

        with session.lock:
            session.last_export_dir = target_dir
            session.export_artifacts = artifacts
            session.mark_step_fresh(5)
        return session.to_summary_dict()

    @app.get("/api/step5/download/{kind}")
    def step5_download(kind: str) -> FileResponse:
        if kind not in session.export_artifacts:
            raise HTTPException(status_code=404, detail=f"尚未导出 {kind} 文件")
        path = session.export_artifacts[kind]
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"导出文件不存在: {path}")
        return FileResponse(path=str(path), filename=path.name)

    # ------------------------------------------------------------------
    # 静态托管构建后的 TS + React 前端（desktop-ui/dist）
    # ------------------------------------------------------------------
    dist_dir = PROJECT_ROOT / "desktop-ui" / "dist"
    if (dist_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()


def _bind_port(host: str, port: int) -> tuple[socket.socket, int]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    actual_port = sock.getsockname()[1]
    sock.close()
    return sock, actual_port


def main() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    parser = argparse.ArgumentParser(description="spss-agent Python FastAPI Engine")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()

    port = args.port
    if port == 0:
        _, port = _bind_port(args.host, 0)

    print(f"SPSS_AGENT_READY_PORT={port}", flush=True)
    uvicorn.run(app, host=args.host, port=port, log_config=None)


if __name__ == "__main__":
    main()
