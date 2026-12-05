"""PySide6 桌面端无头 GUI 自动化测试。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

from PIL import Image
from PySide6.QtWidgets import QApplication

from src.config import AppConfig, load_config
from src.desktop.main_window import MainWindow
from src.desktop.settings_store import discover_spss_executables, save_env_config
from src.desktop.state import AppSessionState
from src.schemas.analysis import (
    AnalysisPipelineConfig,
    CorrelationConfig,
    DescriptivesConfig,
    DifferenceConfig,
    MediationConfig,
    RegressionConfig,
)


def _get_qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_env_settings_save_and_reload(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("CUSTOM_VAR=keep_me\n", encoding="utf-8")

    fake_spss = tmp_path / "IBM" / "SPSS" / "Statistics" / "29" / "stats.exe"
    fake_spss.parent.mkdir(parents=True, exist_ok=True)
    fake_spss.write_text("exe", encoding="utf-8")

    found = discover_spss_executables(extra_roots=[tmp_path])
    assert fake_spss.resolve() in found

    cfg = AppConfig(
        workspace_dir=tmp_path / "ws",
        spss_executable_path=fake_spss,
        process_macro_path=tmp_path / "process.sps",
        llm_api_key="sk-test-123",
        llm_base_url="https://api.example.com/v1",
        llm_model="gpt-4o-mini",
    )
    save_env_config(cfg, env_file)
    content = env_file.read_text(encoding="utf-8")
    assert "CUSTOM_VAR=keep_me" in content
    assert "sk-test-123" in content

    reloaded = load_config(env_file=env_file, override=True)
    assert reloaded.spss_executable_path == fake_spss
    assert reloaded.llm_api_key == "sk-test-123"


def test_main_window_full_5_step_workflow(tmp_path: Path) -> None:
    _get_qapp()
    state = AppSessionState(AppConfig(workspace_dir=tmp_path))
    win = MainWindow(state=state)
    try:
        # Step 1: 加载内置 200 份教育心理学示例问卷 + 3 个维度
        assert win.step1_page.load_demo_survey() is True
        assert state.dataset is not None
        assert len(state.dimensions) == 3
        assert win.step1_page.dim_table.rowCount() == 3

        # Step 2: 执行废卷筛查与信效度体检
        win.go_to_step(1)
        assert win.step2_page.run_cleaning_and_diagnostics(silent=True) is True
        assert win.step2_page.lbl_total.text() == "200"
        assert win.step2_page.lbl_valid.text() == "188"
        assert win.step2_page.lbl_removed.text() == "12"
        assert float(win.step2_page.lbl_kmo.text()) > 0.5

        # Step 3: 配置五大分析模块并编译 SPSS 语法
        win.go_to_step(2)
        by_orig = {m.original_name: m.spss_name for m in state.dataset.mappings}
        pipeline_cfg = AnalysisPipelineConfig(
            descriptives=DescriptivesConfig(
                categorical_vars=[by_orig["性别"]],
                continuous_vars=["Motivation", "SelfEfficacy", "MentalHealth"],
            ),
            differences=[
                DifferenceConfig(
                    test_type="independent_t",
                    group_var=by_orig["组别"],
                    dependent_vars=[by_orig["后测总分"]],
                )
            ],
            correlations=[
                CorrelationConfig(variables=["Motivation", "SelfEfficacy", "MentalHealth"])
            ],
            regressions=[
                RegressionConfig(
                    dependent_var="MentalHealth",
                    blocks=[["Motivation", "SelfEfficacy"]],
                )
            ],
            mediations=[
                MediationConfig(
                    x="Motivation",
                    mediators=["SelfEfficacy"],
                    y="MentalHealth",
                )
            ],
        )
        win.step3_page.apply_pipeline_to_ui(pipeline_cfg)
        assert win.step3_page.compile_pipeline(silent=True) is True
        assert "OMSEND" in state.generated_syntax

        # Step 4: 加载内置样例 SPSS 输出
        win.go_to_step(3)
        assert win.step4_page.load_sample_outputs(silent=True) is True
        assert state.parsed_bundle is not None
        assert len(state.parsed_bundle.mediations) == 1

        # Step 5: 验证中介结论横幅与三线表/300 DPI 路径图/ZIP 导出
        win.go_to_step(4)
        assert "部分中介效应" in win.step5_page.lbl_banner_title.text()
        assert win.step5_page.summary_table.rowCount() >= 5

        out_dir = tmp_path / "exports"
        exported = win.step5_page.export_all_to_dir(out_dir)
        assert exported["docx"].exists()
        assert exported["zip"].exists()
        assert exported["plot"].exists()
        with Image.open(exported["plot"]) as img:
            assert abs(img.info["dpi"][0] - 300.0) < 1.0
    finally:
        win.close()
