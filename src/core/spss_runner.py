"""SPSS 双模式执行调度器：模式 A 静默命令行调用 / 模式 B 半自动打包与输出监听。"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Literal, Optional
from xml.sax.saxutils import escape as xml_escape

import pandas as pd
from pydantic import BaseModel, Field

from src.config import AppConfig
from src.core.data_loader import save_dataset
from src.core.syntax_builder import SyntaxBuilder

PROCESS_MISSING_KEYWORDS = (
    "PROCESS",
    "unrecognized",
    "undefined",
    "未定义",
    "无法识别",
    "macro",
)


class SPSSRunResult(BaseModel):
    """SPSS 调度执行结果模型。"""

    mode: Literal["auto", "manual"]
    success: bool
    run_dir: Path
    data_path: Path
    syntax_path: Path
    xml_path: Path
    process_txt_path: Optional[Path] = None
    spv_path: Optional[Path] = None
    return_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    outputs_ready: dict[str, bool] = Field(default_factory=dict)
    process_missing_warning: bool = False
    message: str = ""


def _build_spss_production_job_xml(
    syntax_path: Path,
    spv_path: Path,
) -> str:
    """生成 SPSS Production Facility (.spj) 静默作业配置文件。"""
    sps_escaped = xml_escape(str(syntax_path.resolve()))
    spv_escaped = xml_escape(str(spv_path.resolve()))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
        '<job xmlns="http://www.ibm.com/software/analytics/spss/xml/production" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'codepageSyntaxFiles="false" syntaxErrorHandling="continue" '
        'syntaxFormat="interactive" unicode="true">\n'
        f'  <output outputFormat="spv" outputPath="{spv_escaped}" outputType="viewer"/>\n'
        f'  <syntax syntaxPath="{sps_escaped}"/>\n'
        "</job>\n"
    )


def _detect_process_error(stdout: str, stderr: str, process_txt_path: Optional[Path]) -> bool:
    """检测运行日志或输出中是否存在 Hayes PROCESS 宏缺失或报错。"""
    combined = f"{stdout}\n{stderr}"
    lowered = combined.lower()
    if "process" in lowered and (
        "unrecognized" in lowered
        or "error" in lowered
        or "undefined" in lowered
        or "无法识别" in combined
        or "未定义" in combined
    ):
        return True
    if process_txt_path and process_txt_path.exists():
        try:
            txt = process_txt_path.read_text(encoding="utf-8", errors="ignore")
            upper = txt.upper()
            if "TOTAL, DIRECT, AND INDIRECT" not in upper and (
                "ERROR:" in upper or "ERROR IN" in upper
            ):
                return True
        except OSError:
            pass
    return False


class SPSSRunner:
    """SPSS 执行调度器，支持模式 A（静默命令行）与模式 B（半自动任务包 + 目录监听）。"""

    def __init__(
        self,
        config: AppConfig,
        syntax_builder: Optional[SyntaxBuilder] = None,
    ) -> None:
        self.config = config
        self.syntax_builder = syntax_builder or SyntaxBuilder(config.templates_dir)

    def prepare_manual_bundle(
        self,
        df: pd.DataFrame,
        pipeline: "AnalysisPipelineConfig",  # noqa: F821
        variable_labels: Optional[dict[str, str]] = None,
        value_labels: Optional[dict[str, dict[int | str, str]]] = None,
        prefer_sav: bool = True,
        run_dir: Optional[Path] = None,
    ) -> SPSSRunResult:
        """模式 B：生成可复现运行归档目录（清洗数据 + .sps 语法 + 运行指南）。"""
        target_dir = Path(run_dir) if run_dir is not None else self.config.create_run_dir()
        target_dir.mkdir(parents=True, exist_ok=True)

        data_filename = "cleaned_data.sav" if prefer_sav else "cleaned_data.csv"
        data_path = target_dir / data_filename
        try:
            save_dataset(
                df,
                data_path,
                variable_labels=variable_labels,
                value_labels=value_labels,
            )
        except ImportError:
            data_path = target_dir / "cleaned_data.csv"
            save_dataset(df, data_path)

        xml_path = target_dir / "oms_output.xml"
        process_txt_path = (
            target_dir / "process_output.txt" if pipeline.mediations else None
        )
        spv_path = target_dir / "output.spv"

        bound_pipeline = pipeline.model_copy(
            update={
                "data_file": str(data_path.resolve()),
                "output_xml_path": str(xml_path.resolve()),
                "process_txt_path": str(
                    (process_txt_path or (target_dir / "process_output.txt")).resolve()
                ),
                "spv_output_path": str(spv_path.resolve()),
                "process_macro_path": pipeline.process_macro_path
                or (
                    str(self.config.process_macro_path.resolve())
                    if self.config.process_macro_path
                    else None
                ),
            }
        )

        syntax_text = self.syntax_builder.build_pipeline_syntax(bound_pipeline)
        syntax_path = target_dir / "analysis.sps"
        syntax_path.write_text(syntax_text, encoding="utf-8-sig")

        readme_path = target_dir / "README_RUN.txt"
        readme_path.write_text(
            "spss-agent 半自动运行说明（模式 B）\n"
            "=====================================\n"
            f"1. 使用 IBM SPSS Statistics 打开语法文件：{syntax_path.name}\n"
            "2. 点击菜单【运行 -> 全部】(Run -> All) 执行完整脚本。\n"
            f"3. 确认以下输出文件已生成在本目录：\n"
            f"   - {xml_path.name}（原生统计表 OMS XML）\n"
            + (
                f"   - {process_txt_path.name}（Hayes PROCESS 纯文本输出）\n"
                if process_txt_path
                else ""
            )
            + "4. 回到 spss-agent 界面点击【检测输出并解析结果】即可自动完成排版与绘图。\n",
            encoding="utf-8",
        )

        ready = self.check_outputs_ready(xml_path, process_txt_path)
        return SPSSRunResult(
            mode="manual",
            success=True,
            run_dir=target_dir,
            data_path=data_path,
            syntax_path=syntax_path,
            xml_path=xml_path,
            process_txt_path=process_txt_path,
            spv_path=spv_path,
            outputs_ready=ready,
            message=f"已生成半自动 SPSS 运行包：{target_dir}",
        )

    def check_outputs_ready(
        self,
        xml_path: Path | str,
        process_txt_path: Optional[Path | str] = None,
    ) -> dict[str, bool]:
        """检查目标 OMS XML 与 PROCESS TXT 输出文件是否存在且非空。"""
        xp = Path(xml_path)
        status: dict[str, bool] = {
            "xml": xp.exists() and xp.is_file() and xp.stat().st_size > 0
        }
        if process_txt_path is not None:
            pp = Path(process_txt_path)
            status["process_txt"] = pp.exists() and pp.is_file() and pp.stat().st_size > 0
        return status

    def wait_for_outputs(
        self,
        xml_path: Path | str,
        process_txt_path: Optional[Path | str] = None,
        timeout_seconds: int = 120,
        poll_interval: float = 1.0,
    ) -> dict[str, bool]:
        """轮询监听本地输出目录，直到输出文件就绪或超时。"""
        deadline = time.monotonic() + timeout_seconds
        while True:
            status = self.check_outputs_ready(xml_path, process_txt_path)
            if all(status.values()):
                return status
            if time.monotonic() >= deadline:
                return status
            time.sleep(poll_interval)

    def run_silent(
        self,
        df: pd.DataFrame,
        pipeline: "AnalysisPipelineConfig",  # noqa: F821
        variable_labels: Optional[dict[str, str]] = None,
        value_labels: Optional[dict[str, dict[int | str, str]]] = None,
        timeout_seconds: int = 300,
        run_dir: Optional[Path] = None,
    ) -> SPSSRunResult:
        """模式 A：静默命令行调用本地 SPSS（stats.exe -production / spssb.exe）。"""
        bundle = self.prepare_manual_bundle(
            df=df,
            pipeline=pipeline,
            variable_labels=variable_labels,
            value_labels=value_labels,
            run_dir=run_dir,
        )

        exe_path = self.config.spss_executable_path
        if exe_path is None or not exe_path.exists():
            return bundle.model_copy(
                update={
                    "mode": "auto",
                    "success": False,
                    "message": (
                        f"未找到本地 SPSS 可执行文件 ({exe_path})。"
                        f"已为您导出半自动任务包至 {bundle.run_dir}，请切换模式 B 在 SPSS 中运行 {bundle.syntax_path.name}。"
                    ),
                }
            )

        exe_name = exe_path.name.lower()
        if "spssb" in exe_name:
            cmd = [str(exe_path), "-f", str(bundle.syntax_path.resolve())]
        else:
            spj_path = bundle.run_dir / "job.spj"
            spv_target = bundle.spv_path or (bundle.run_dir / "output.spv")
            spj_path.write_text(
                _build_spss_production_job_xml(bundle.syntax_path, spv_target),
                encoding="utf-8",
            )
            cmd = [str(exe_path), "-production", "silent", str(spj_path.resolve())]

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(bundle.run_dir),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            return bundle.model_copy(
                update={
                    "mode": "auto",
                    "success": False,
                    "stdout": str(exc.stdout or ""),
                    "stderr": str(exc.stderr or ""),
                    "message": f"SPSS 命令行执行超时（>{timeout_seconds}s），可切换模式 B 手动运行 {bundle.syntax_path}。",
                }
            )
        except OSError as exc:
            return bundle.model_copy(
                update={
                    "mode": "auto",
                    "success": False,
                    "stderr": str(exc),
                    "message": f"启动 SPSS 进程失败: {exc}。已保留模式 B 任务包：{bundle.run_dir}",
                }
            )

        ready = self.check_outputs_ready(bundle.xml_path, bundle.process_txt_path)
        process_warn = False
        if pipeline.mediations and any(m.run_process for m in pipeline.mediations):
            if not ready.get("process_txt", False) or _detect_process_error(
                proc.stdout, proc.stderr, bundle.process_txt_path
            ):
                process_warn = True

        xml_ok = ready.get("xml", False)
        success = proc.returncode == 0 and xml_ok
        msg = (
            "SPSS 静默执行成功，OMS 输出已就绪。"
            if success
            else f"SPSS 执行结束（退出码 {proc.returncode}），请检查输出文件或切换模式 B 手动执行。"
        )
        if process_warn:
            msg += (
                " 提示：检测到 Hayes PROCESS 宏可能未安装或未加载，"
                "系统将自动保留温忠麟三步回归结果。如需使用 PROCESS，请在 SPSS 中安装 PROCESS v4 并在 .env 配置 PROCESS_MACRO_PATH。"
            )

        return bundle.model_copy(
            update={
                "mode": "auto",
                "success": success,
                "return_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "outputs_ready": ready,
                "process_missing_warning": process_warn,
                "message": msg,
            }
        )
