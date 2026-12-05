"""FastAPI 数据/AI 引擎端到端集成测试（覆写全 5 步工作流与产物下载）。"""

from __future__ import annotations

import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from src.api.server import create_app
from src.config import AppConfig


def test_fastapi_full_5_step_workflow(tmp_path: Path) -> None:
    cfg = AppConfig(workspace_dir=tmp_path)
    app = create_app(config=cfg, env_path=tmp_path / ".env")
    client = TestClient(app)

    # 1. 健康检查与设置读写
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_set = client.post(
        "/api/settings",
        json={
            "spss_executable_path": "",
            "process_macro_path": "",
            "llm_api_key": "sk-demo",
            "llm_base_url": "https://api.openai.com/v1",
            "llm_model": "gpt-4o-mini",
        },
    )
    assert r_set.status_code == 200
    assert (tmp_path / ".env").exists()

    # 2. Step 1: 加载内置 200 份示例问卷
    r_demo = client.post("/api/step1/load-demo")
    assert r_demo.status_code == 200
    s1 = r_demo.json()
    assert s1["dataset"]["preview"]["total_rows"] == 200
    assert len(s1["dimensions"]) == 3

    # 3. Step 2: 废卷筛查与信效度体检
    mappings = s1["dataset"]["mappings"]
    by_orig = {m["original_name"]: m["spss_name"] for m in mappings}
    r_clean = client.post(
        "/api/step2/clean-diagnose",
        json={
            "rules": {
                "duration_column": by_orig["作答时长(秒)"],
                "min_duration_seconds": 30.0,
                "max_consecutive_same": 8,
                "drop_zero_variance": True,
                "attention_checks": [
                    {"column": by_orig["注意力检测题_本题请选3"], "expected_value": 3}
                ],
                "max_missing_ratio": 0.2,
                "missing_imputation": "none",
                "dimensions": s1["dimensions"],
            }
        },
    )
    assert r_clean.status_code == 200
    s2 = r_clean.json()
    assert s2["cleaning_summary"]["valid_rows"] == 188
    assert s2["cleaning_summary"]["removed_total"] == 12
    assert len(s2["diagnostics"]["reliability"]) == 3

    # 4. Step 3: 编译五大分析 SPSS 语法
    r_comp = client.post(
        "/api/step3/compile",
        json={
            "descriptives": {
                "categorical_vars": [by_orig["性别"]],
                "continuous_vars": ["Motivation", "SelfEfficacy", "MentalHealth"],
            },
            "differences": [
                {
                    "test_type": "independent_t",
                    "group_var": by_orig["组别"],
                    "dependent_vars": [by_orig["后测总分"]],
                    "covariates": [],
                }
            ],
            "correlations": [
                {"variables": ["Motivation", "SelfEfficacy", "MentalHealth"], "method": "pearson"}
            ],
            "regressions": [
                {"dependent_var": "MentalHealth", "blocks": [["Motivation", "SelfEfficacy"]], "include_vif": True}
            ],
            "mediations": [
                {"x": "Motivation", "mediators": ["SelfEfficacy"], "y": "MentalHealth"}
            ],
        },
    )
    assert r_comp.status_code == 200
    s3 = r_comp.json()
    assert s3["oms_balanced"] is True
    assert "OMSEND" in s3["generated_syntax"]

    # 5. Step 4: 加载内置样例 SPSS 输出
    r_sample = client.post("/api/step4/load-sample-outputs")
    assert r_sample.status_code == 200
    s4 = r_sample.json()
    assert len(s4["parsed_bundle"]["mediations"]) == 1

    # 6. Step 5: 300 DPI 中介路径图 + 一键导出 + 下载
    r_plot = client.get("/api/step5/plot/0")
    assert r_plot.status_code == 200
    assert r_plot.headers["content-type"] == "image/png"
    with Image.open(io.BytesIO(r_plot.content)) as img:
        assert abs(img.info["dpi"][0] - 300.0) < 1.0

    r_exp = client.post("/api/step5/export-all", json={"target_dir": str(tmp_path / "out")})
    assert r_exp.status_code == 200
    s5 = r_exp.json()
    assert Path(s5["export_artifacts"]["docx"]).exists()
    assert Path(s5["export_artifacts"]["zip"]).exists()

    r_dl_docx = client.get("/api/step5/download/docx")
    assert r_dl_docx.status_code == 200
    assert len(r_dl_docx.content) > 1000


def test_llm_provider_registry_crud_and_fetch_models(tmp_path: Path, monkeypatch) -> None:
    cfg = AppConfig(workspace_dir=tmp_path)
    app = create_app(config=cfg, env_path=tmp_path / ".env")
    client = TestClient(app)

    # 1. 默认初始化含 DeepSeek
    r_list = client.get("/api/llm/providers")
    assert r_list.status_code == 200
    data = r_list.json()
    assert len(data["builtin_catalog"]) >= 6
    assert any(p["id"] == "deepseek" for p in data["providers"])

    # 2. 新增自定义模型 API（如 qwen-stu）
    r_add = client.post(
        "/api/llm/providers",
        json={
            "name": "qwen-stu",
            "kind": "custom",
            "api_key": "sk-custom-qwen",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "retry_policy": "aggressive",
            "models": ["qwen-plus", "qwen-max"],
            "default_model": "qwen-plus",
            "set_active": True,
        },
    )
    assert r_add.status_code == 200
    added = r_add.json()
    custom_entry = next(p for p in added["providers"] if p["name"] == "qwen-stu")
    assert custom_entry["configured"] is True
    assert added["active_provider_id"] == custom_entry["id"]
    assert added["active_model"] == "qwen-plus"
    assert (tmp_path / "llm_providers.json").exists()
    assert "sk-custom-qwen" in (tmp_path / ".env").read_text(encoding="utf-8")

    # 3. 切换目录外模型 ID 也可直接生效
    r_act = client.post(
        "/api/llm/active",
        json={"provider_id": custom_entry["id"], "model": "qwen-turbo-latest"},
    )
    assert r_act.status_code == 200
    assert r_act.json()["active_model"] == "qwen-turbo-latest"

    # 4. Mock 远程拉取模型列表
    monkeypatch.setattr(
        "src.api.server.fetch_remote_models",
        lambda base_url, api_key="": ["qwen-plus", "qwen-max", "qwen-long"],
    )
    r_fetch = client.post(
        "/api/llm/fetch-models",
        json={"base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "api_key": "sk-test"},
    )
    assert r_fetch.status_code == 200
    assert r_fetch.json()["models"] == ["qwen-plus", "qwen-max", "qwen-long"]

    # 5. 删除自定义提供商并回退激活项，也支持删除内置提供商
    r_del = client.delete(f"/api/llm/providers/{custom_entry['id']}")
    assert r_del.status_code == 200
    assert all(p["id"] != custom_entry["id"] for p in r_del.json()["providers"])

    r_del_builtin = client.delete("/api/llm/providers/deepseek")
    assert r_del_builtin.status_code == 200
    assert len(r_del_builtin.json()["providers"]) == 0


def test_state_machine_mappings_stale_reset_and_empty_ai_scale(tmp_path: Path, monkeypatch) -> None:
    cfg = AppConfig(workspace_dir=tmp_path)
    app = create_app(config=cfg, env_path=tmp_path / ".env")
    client = TestClient(app)

    # 1. 加载示例数据进入演示模式
    s1 = client.post("/api/step1/load-demo").json()
    assert s1["is_demo_mode"] is True
    assert s1["stale_steps"] == []
    by_orig = {m["original_name"]: m for m in s1["dataset"]["mappings"]}
    assert by_orig["1.我对学习有浓厚兴趣"]["spss_name"] == "Q1"

    # 2. 完成 Step 2 / Step 3 / Step 4
    client.post(
        "/api/step2/clean-diagnose",
        json={
            "rules": {
                "duration_column": by_orig["作答时长(秒)"]["spss_name"],
                "min_duration_seconds": 30.0,
                "dimensions": s1["dimensions"],
            }
        },
    )
    client.post(
        "/api/step3/compile",
        json={
            "descriptives": {
                "categorical_vars": [by_orig["性别"]["spss_name"]],
                "continuous_vars": ["Motivation"],
            }
        },
    )
    s4 = client.post("/api/step4/load-sample-outputs").json()
    assert s4["parsed_bundle"] is not None
    client.post("/api/step5/export-all", json={"target_dir": str(tmp_path / "stale_out")})

    # 3. 回改第 1 步映射（修改值标签与尺度），校验第 2~5 步进入 stale_steps
    updated_mappings = s1["dataset"]["mappings"]
    for m in updated_mappings:
        if m["spss_name"] == "Group":
            m["value_labels"] = {"1": "传统班", "2": "创新班"}
    s_stale = client.post("/api/step1/mappings", json={"mappings": updated_mappings}).json()
    assert s_stale["stale_steps"] == [2, 3, 4, 5]
    assert s_stale["cleaning_summary"] is None
    assert s_stale["parsed_bundle"] is None

    # 4. 空文本调用 /api/step1/ai-parse-scale（Mock LLM）
    from src.llm.prompts import ScaleStructureSuggestion

    monkeypatch.setattr(
        "src.llm.client.LLMClient.parse_scale_structure",
        lambda self, mappings, desc: ScaleStructureSuggestion(dimensions=s1["dimensions"]),
    )
    client.post(
        "/api/llm/providers",
        json={
            "name": "mock",
            "kind": "custom",
            "api_key": "sk-mock",
            "base_url": "https://api.example.com/v1",
            "models": ["m1"],
            "default_model": "m1",
            "set_active": True,
        },
    )
    r_ai = client.post("/api/step1/ai-parse-scale", json={"scale_description": ""})
    assert r_ai.status_code == 200
    assert len(r_ai.json()["dimensions"]) == 3

    # 5. 会话彻底重置
    s_reset = client.post("/api/session/reset").json()
    assert s_reset["dataset"] is None
    assert s_reset["is_demo_mode"] is False
    assert s_reset["stale_steps"] == []


def test_pick_folder_endpoint_and_custom_export_dir(tmp_path: Path, monkeypatch) -> None:
    cfg = AppConfig(workspace_dir=tmp_path)
    app = create_app(config=cfg, env_path=tmp_path / ".env")
    client = TestClient(app)

    custom_dir = tmp_path / "custom_thesis_exports"
    monkeypatch.setattr(
        "src.api.server.pick_directory_dialog",
        lambda title="选择保存文件夹", initial_dir=None: str(custom_dir),
    )
    r_pick = client.post("/api/system/pick-folder", json={"title": "选择保存目录"})
    assert r_pick.status_code == 200
    assert r_pick.json() == {"path": str(custom_dir), "cancelled": False}

    monkeypatch.setattr(
        "src.api.server.pick_directory_dialog",
        lambda title="选择保存文件夹", initial_dir=None: None,
    )
    r_cancel = client.post("/api/system/pick-folder", json={})
    assert r_cancel.status_code == 200
    assert r_cancel.json() == {"path": None, "cancelled": True}

    assert client.post("/api/step4/load-sample-outputs").status_code == 200
    r_exp = client.post("/api/step5/export-all", json={"target_dir": str(custom_dir)})
    assert r_exp.status_code == 200
    data = r_exp.json()
    assert Path(data["last_export_dir"]).resolve() == custom_dir.resolve()
    assert (custom_dir / "spss_agent_report.docx").exists()
    assert (custom_dir / "spss_agent_deliverables.zip").exists()
