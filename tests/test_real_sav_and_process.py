"""真实中文 .sav 编码恢复与 PROCESS v4.1 宏语法契约回归测试。"""

from __future__ import annotations

import re
from pathlib import Path

import pyreadstat
import pytest
from fastapi.testclient import TestClient

from src.api.server import create_app
from src.config import AppConfig
from src.core.data_loader import _looks_like_gbk_mojibake, _normalize_val_label_key

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REAL_SAV_PATH = PROJECT_ROOT / "spss" / "方差分析（广告城市与销售额）.sav"
REAL_PROCESS_SPS_PATH = (
    PROJECT_ROOT
    / "spss"
    / "SPSS-Process插件 -v4.1"
    / "PROCESS v4.1 for SPSS"
    / "process.sps"
)


def test_gbk_mojibake_detector_and_key_normalizer() -> None:
    assert _looks_like_gbk_mojibake(["¹ã¸æÐÎÊ½", "µØÇø"]) is True
    assert _looks_like_gbk_mojibake(["广告形式", "地区"]) is False
    assert _looks_like_gbk_mojibake(["Sales Amount", "Group_1"]) is False
    assert _normalize_val_label_key(1.0) == 1
    assert _normalize_val_label_key(1.5) == "1.5"
    assert _normalize_val_label_key("A") == "A"


@pytest.mark.skipif(not REAL_SAV_PATH.exists(), reason="未提供实测 .sav 数据文件")
def test_real_legacy_chinese_sav_end_to_end_pipeline(tmp_path: Path) -> None:
    cfg = AppConfig(workspace_dir=tmp_path)
    app = create_app(config=cfg, env_path=tmp_path / ".env")
    client = TestClient(app)

    # Step 1: 上传真实旧版 CP1252-header 中文 .sav 文件
    with REAL_SAV_PATH.open("rb") as f:
        r_up = client.post(
            "/api/step1/upload",
            files={"file": (REAL_SAV_PATH.name, f, "application/octet-stream")},
        )
    assert r_up.status_code == 200
    s1 = r_up.json()
    assert s1["dataset"]["preview"]["total_rows"] == 144

    by_name = {m["spss_name"]: m for m in s1["dataset"]["mappings"]}
    assert by_name["x1"]["label"] == "广告形式"
    assert by_name["x1"]["role"] == "demographic"
    assert by_name["x1"]["measure"] == "nominal"
    assert by_name["x1"]["value_labels"] == {
        "1": "报纸",
        "2": "广播",
        "3": "宣传品",
        "4": "体验",
    }
    assert by_name["x2"]["label"] == "地区"
    assert by_name["x2"]["role"] == "demographic"
    assert by_name["x2"]["measure"] == "nominal"
    assert by_name["x3"]["label"] == "销售额"
    assert by_name["x3"]["role"] == "score"
    assert by_name["x3"]["measure"] == "scale"

    # Step 2: 清洗（无废卷规则下全量保留 144 份）
    r_clean = client.post(
        "/api/step2/clean-diagnose",
        json={
            "rules": {
                "duration_column": None,
                "min_duration_seconds": None,
                "max_consecutive_same": None,
                "drop_zero_variance": False,
                "attention_checks": [],
                "max_missing_ratio": None,
                "missing_imputation": "none",
                "dimensions": [],
                "variable_mappings": s1["dataset"]["mappings"],
            }
        },
    )
    assert r_clean.status_code == 200
    assert r_clean.json()["cleaning_summary"]["valid_rows"] == 144

    # Step 3: 编译描述统计 + 单因素方差分析 SPSS 语法
    r_comp = client.post(
        "/api/step3/compile",
        json={
            "descriptives": {
                "categorical_vars": ["x1", "x2"],
                "continuous_vars": ["x3"],
            },
            "differences": [
                {
                    "test_type": "oneway_anova",
                    "group_var": "x1",
                    "dependent_vars": ["x3"],
                    "covariates": [],
                    "posthoc": "TUKEY",
                }
            ],
            "correlations": [],
            "regressions": [],
            "mediations": [],
        },
    )
    assert r_comp.status_code == 200
    s3 = r_comp.json()
    assert s3["oms_balanced"] is True
    syntax = s3["generated_syntax"]
    assert "ONEWAY x3 BY x1" in syntax
    assert "/POSTHOC=TUKEY ALPHA(0.05)" in syntax
    assert "1 '报纸'" in syntax

    # Step 4: 导出模式 B 可运行任务包并校验导出的 cleaned_data.sav 中文标签不乱码
    r_prep = client.post("/api/step4/export-bundle")
    assert r_prep.status_code == 200
    run_res = r_prep.json()["spss_run_result"]
    sav_out = Path(run_res["data_path"])
    sps_out = Path(run_res["syntax_path"])
    assert sav_out.exists()
    assert sps_out.exists()
    assert Path(run_res["run_dir"], "README_RUN.txt").exists()

    reloaded_df, reloaded_meta = pyreadstat.read_sav(str(sav_out))
    assert len(reloaded_df) == 144
    assert reloaded_meta.column_names_to_labels["x1"] == "广告形式"
    assert reloaded_meta.column_names_to_labels["x3"] == "销售额"
    assert reloaded_meta.variable_value_labels["x1"] == {
        1.0: "报纸",
        2.0: "广播",
        3.0: "宣传品",
        4.0: "体验",
    }


@pytest.mark.skipif(not REAL_PROCESS_SPS_PATH.exists(), reason="未提供实测 PROCESS v4.1 宏文件")
def test_real_process_macro_parameter_compatibility(tmp_path: Path) -> None:
    cfg = AppConfig(workspace_dir=tmp_path, process_macro_path=REAL_PROCESS_SPS_PATH)
    app = create_app(config=cfg, env_path=tmp_path / ".env")
    client = TestClient(app)

    r_demo = client.post("/api/step1/load-demo")
    assert r_demo.status_code == 200
    s1 = r_demo.json()
    r_clean = client.post(
        "/api/step2/clean-diagnose",
        json={
            "rules": {
                "drop_zero_variance": False,
                "missing_imputation": "none",
                "dimensions": s1["dimensions"],
                "variable_mappings": s1["dataset"]["mappings"],
            }
        },
    )
    assert r_clean.status_code == 200

    r_comp = client.post(
        "/api/step3/compile",
        json={
            "mediations": [
                {
                    "x": "Motivation",
                    "mediators": ["SelfEfficacy"],
                    "y": "MentalHealth",
                    "x_type": "continuous",
                    "x_is_multicategorical": False,
                    "bootstrap_samples": 5000,
                    "model_number": 4,
                    "run_process": True,
                }
            ]
        },
    )
    assert r_comp.status_code == 200
    s3 = r_comp.json()
    assert s3["oms_balanced"] is True
    syntax = s3["generated_syntax"]
    assert f"INSERT FILE='{REAL_PROCESS_SPS_PATH.resolve()}'." in syntax

    # 解析真实 process.sps 中的 DEFINE PROCESS 参数定义并核对生成调用的所有参数名
    macro_txt = REAL_PROCESS_SPS_PATH.read_text(encoding="utf-8", errors="replace")
    m_def = re.search(r"DEFINE\s+PROCESS\s*\((.*?)\)\s*\.", macro_txt, re.IGNORECASE | re.DOTALL)
    assert m_def is not None
    supported_params = {
        p.lower()
        for p in re.findall(r"([a-zA-Z][a-zA-Z0-9_]*)\s*=\s*!charend", m_def.group(1), re.IGNORECASE)
    }
    m_call = re.search(r"(?im)^\s*PROCESS\s+(.*?)\.\s*$", syntax, re.DOTALL)
    assert m_call is not None
    used_params = {
        p.lower()
        for p in re.findall(r"(?:^|/|\s)([a-zA-Z][a-zA-Z0-9_]*)\s*=", m_call.group(1))
    }
    assert {"y", "x", "m", "model", "boot", "conf", "total", "effsize", "seed"}.issubset(used_params)
    assert used_params.issubset(supported_params)


def test_real_spss27_chinese_oxml_nested_tables() -> None:
    from src.core.parsers.oms_xml_parser import parse_oms_xml

    oxml = """<?xml version="1.0" encoding="UTF-8"?>
<outputTree xmlns="http://www.ibm.com/software/analytics/spss/xml/oms">
  <command command="Frequencies" lang="zh-cn">
    <pivotTable label="广告形式" subType="Frequencies" text="广告形式" varName="x1">
      <dimension axis="row" label="广告形式" text="广告形式" varName="x1">
        <group text="有效">
          <group hide="true" text="0">
            <category label="报纸" text="报纸" varName="x1">
              <dimension axis="column" text="统计">
                <category text="频率"><cell number="36" text="36"/></category>
                <category text="百分比"><cell number="50" text="50.0"/></category>
                <category text="有效百分比"><cell number="50" text="50.0"/></category>
              </dimension>
            </category>
            <category label="广播" text="广播" varName="x1">
              <dimension axis="column" text="统计">
                <category text="频率"><cell number="36" text="36"/></category>
                <category text="百分比"><cell number="50" text="50.0"/></category>
                <category text="有效百分比"><cell number="50" text="50.0"/></category>
              </dimension>
            </category>
          </group>
          <category text="总计">
            <dimension axis="column" text="统计">
              <category text="频率"><cell number="72" text="72"/></category>
            </dimension>
          </category>
        </group>
      </dimension>
    </pivotTable>
  </command>
  <command command="Descriptives" lang="zh-cn">
    <pivotTable subType="Descriptive Statistics" text="描述统计">
      <dimension axis="row" text="变量">
        <category label="销售额" text="销售额" varName="x3">
          <dimension axis="column" text="统计">
            <category text="N"><cell number="144" text="144"/></category>
            <category text="最小值"><cell number="33" text="33.00"/></category>
            <category text="最大值"><cell number="100" text="100.00"/></category>
            <category text="平均值"><cell number="66.8194" text="66.8194"/></category>
            <category text="标准差"><cell number="13.5278" text="13.52783"/></category>
          </dimension>
        </category>
        <category text="有效个案数（成列）">
          <dimension axis="column" text="统计"><category text="N"><cell number="144" text="144"/></category></dimension>
        </category>
      </dimension>
    </pivotTable>
  </command>
  <command command="Oneway" lang="zh-cn">
    <pivotTable subType="Descriptives" text="描述">
      <dimension axis="layer" text="因变量">
        <category label="销售额" text="销售额" varName="x3">
          <dimension axis="row" text="组">
            <group hide="true" label="广告形式" text="广告形式" varName="x1">
              <category label="报纸" text="报纸" varName="x1">
                <dimension axis="column" text="统计">
                  <category text="N"><cell number="36" text="36"/></category>
                  <category text="平均值"><cell number="73.2222" text="73.2222"/></category>
                  <category text="标准差"><cell number="9.7339" text="9.73392"/></category>
                </dimension>
              </category>
            </group>
          </dimension>
        </category>
      </dimension>
    </pivotTable>
    <pivotTable subType="ANOVA" text="ANOVA">
      <dimension axis="layer" text="因变量">
        <category label="销售额" text="销售额" varName="x3">
          <dimension axis="row" text="源">
            <category text="组间">
              <dimension axis="column" text="统计">
                <category text="平方和"><cell number="5866.083" text="5866.083"/></category>
                <category text="自由度"><cell number="3" text="3"/></category>
                <category text="F"><cell number="13.4831" text="13.483"/></category>
                <category text="显著性"><cell number="0.0000001" text=".000"/></category>
              </dimension>
            </category>
            <category text="组内">
              <dimension axis="column" text="统计">
                <category text="平方和"><cell number="20303.222" text="20303.222"/></category>
                <category text="自由度"><cell number="140" text="140"/></category>
              </dimension>
            </category>
            <category text="总计">
              <dimension axis="column" text="统计">
                <category text="平方和"><cell number="26169.306" text="26169.306"/></category>
              </dimension>
            </category>
          </dimension>
        </category>
      </dimension>
    </pivotTable>
  </command>
  <command command="T-Test" lang="zh-cn">
    <pivotTable subType="Group Statistics" text="组统计">
      <dimension axis="row" text="因变量">
        <category label="后测总分" text="后测总分" varName="PostTest">
          <dimension axis="row" label="组别" text="组别" varName="Group">
            <category label="对照班" text="对照班" varName="Group">
              <dimension axis="column" text="统计">
                <category text="个案数"><cell number="88" text="88"/></category>
                <category text="平均值"><cell number="73.9877" text="73.9877"/></category>
                <category text="标准差"><cell number="7.1710" text="7.17101"/></category>
              </dimension>
            </category>
            <category label="实验班" text="实验班" varName="Group">
              <dimension axis="column" text="统计">
                <category text="个案数"><cell number="99" text="99"/></category>
                <category text="平均值"><cell number="70.9077" text="70.9077"/></category>
                <category text="标准差"><cell number="6.8140" text="6.81403"/></category>
              </dimension>
            </category>
          </dimension>
        </category>
      </dimension>
    </pivotTable>
    <pivotTable subType="Independent Samples Test" text="独立样本检验">
      <dimension axis="row" text="因变量">
        <category label="后测总分" text="后测总分" varName="PostTest">
          <dimension axis="row" text="假定">
            <category text="假定等方差">
              <dimension axis="column" text="统计">
                <group text="莱文方差等同性检验">
                  <category text="F"><cell number="0.0066" text=".007"/></category>
                  <category text="显著性"><cell number="0.9354" text=".935"/></category>
                </group>
                <group text="平均值等同性 t 检验">
                  <category text="t"><cell number="3.0101" text="3.010"/></category>
                  <category text="自由度"><cell number="185" text="185"/></category>
                  <category text="显著性 （双尾）"><cell number="0.00298" text=".003"/></category>
                  <category text="平均值差值"><cell number="3.0801" text="3.08005"/></category>
                </group>
              </dimension>
            </category>
          </dimension>
        </category>
      </dimension>
    </pivotTable>
  </command>
  <command command="Regression" lang="zh-cn">
    <pivotTable subType="Model Summary" text="模型摘要">
      <dimension axis="row" text="模型">
        <category text="1">
          <dimension axis="column" text="统计">
            <category text="R"><cell number="0.5681" text=".568"/></category>
            <category text="R 方"><cell number="0.3227" text=".323"/></category>
            <category text="调整后 R 方"><cell number="0.3154" text=".315"/></category>
            <group text="更改统计">
              <category text="R 方变化量"><cell number="0.3227" text=".323"/></category>
              <category text="F 变化量"><cell number="43.839" text="43.839"/></category>
              <category text="显著性 F 变化量"><cell number="0.0001" text=".000"/></category>
            </group>
          </dimension>
        </category>
      </dimension>
    </pivotTable>
    <pivotTable subType="ANOVA" text="ANOVA">
      <footnote><note text="因变量：心理健康"/></footnote>
      <dimension axis="row" text="模型">
        <category text="1">
          <dimension axis="row" text="源">
            <category text="回归">
              <dimension axis="column" text="统计">
                <category text="F"><cell number="43.839" text="43.839"/></category>
                <category text="显著性"><cell number="0.0001" text=".000"/></category>
              </dimension>
            </category>
          </dimension>
        </category>
      </dimension>
    </pivotTable>
    <pivotTable subType="Coefficients" text="系数">
      <footnote><note text="因变量：心理健康"/></footnote>
      <dimension axis="row" text="模型">
        <category text="1">
          <dimension axis="row" text="变量">
            <category label="学习动机" text="学习动机" varName="Motivation">
              <dimension axis="column" text="统计">
                <group text="未标准化系数">
                  <category text="B"><cell number="0.2366" text=".237"/></category>
                  <category text="标准错误"><cell number="0.0528" text=".053"/></category>
                </group>
                <group text="标准化系数"><category text="Beta"><cell number="0.2908" text=".291"/></category></group>
                <category text="t"><cell number="4.4843" text="4.484"/></category>
                <category text="显著性"><cell number="0.00001" text=".000"/></category>
                <group text="共线性统计">
                  <category text="容差"><cell number="0.8756" text=".876"/></category>
                  <category text="VIF"><cell number="1.1421" text="1.142"/></category>
                </group>
              </dimension>
            </category>
          </dimension>
        </category>
      </dimension>
    </pivotTable>
  </command>
</outputTree>"""

    bundle = parse_oms_xml(oxml)
    assert bundle.descriptives is not None
    assert bundle.descriptives.frequencies[0].total_n == 72
    assert bundle.descriptives.descriptives[0].mean == pytest.approx(66.8194, abs=1e-4)
    assert len(bundle.differences) == 2
    ttest = next(d for d in bundle.differences if d.test_type == "independent_t")
    assert ttest.group_var == "Group"
    assert ttest.statistic == pytest.approx(3.0101, abs=1e-4)
    anova = next(d for d in bundle.differences if d.test_type == "oneway_anova")
    assert anova.statistic == pytest.approx(13.4831, abs=1e-4)
    assert len(bundle.regressions) == 1
    assert bundle.regressions[0].dependent_var == "心理健康"
    assert bundle.regressions[0].r_squared == pytest.approx(0.3227, abs=1e-4)
    assert bundle.regressions[0].predictors[0].vif == pytest.approx(1.1421, abs=1e-4)


def test_real_process_effsize_separation_and_error_detector(tmp_path: Path) -> None:
    from src.core.parsers.process_txt_parser import parse_process_txt
    from src.core.spss_runner import _detect_process_error

    txt = """Run MATRIX procedure:
***************** PROCESS Procedure for SPSS Version 4.1 *****************
Model  : 4
    Y  : MentalHe
    X  : Motivati
    M  : SelfEffi

Sample
Size:  187
**************************************************************************
OUTCOME VARIABLE:
 SelfEffi
Model
              coeff         se          t          p       LLCI       ULCI
constant     1.2750      .3700     3.4459      .0007      .5450     2.0050
Motivati      .6084      .1186     5.1275      .0000      .3743      .8425
**************************************************************************
OUTCOME VARIABLE:
 MentalHe
Model
              coeff         se          t          p       LLCI       ULCI
constant     1.7590      .1588    11.0769      .0000     1.4457     2.0723
Motivati      .2366      .0528     4.4843      .0000      .1325      .3406
SelfEffi      .1869      .0306     6.1098      .0000      .1265      .2472
************** TOTAL, DIRECT, AND INDIRECT EFFECTS OF X ON Y **************
Total effect of X on Y
     Effect         se          t          p       LLCI       ULCI       c_cs
      .3503      .0540     6.4872      .0000      .2437      .4568      .4305

Direct effect of X on Y
     Effect         se          t          p       LLCI       ULCI      c'_cs
      .2366      .0528     4.4843      .0000      .1325      .3406      .2908

Indirect effect(s) of X on Y:
             Effect     BootSE   BootLLCI   BootULCI
SelfEffi      .1137      .0272      .0639      .1709

Completely standardized indirect effect(s) of X on Y:
             Effect     BootSE   BootLLCI   BootULCI
SelfEffi      .1397      .0318      .0805      .2057

*********************** ANALYSIS NOTES AND ERRORS ************************
Number of bootstrap samples for percentile bootstrap confidence intervals:
  1000
"""
    res = parse_process_txt(txt)[0]
    # 必须提取非标准化间接效应 0.1137，不能被后续标准化效应 0.1397 覆盖
    assert res.indirect_effect == pytest.approx(0.1137, abs=1e-4)
    assert res.boot_se == pytest.approx(0.0272, abs=1e-4)
    assert res.boot_llci == pytest.approx(0.0639, abs=1e-4)
    assert res.boot_ulci == pytest.approx(0.1709, abs=1e-4)
    assert res.effect_ratio_pct == pytest.approx(32.46, abs=0.05)

    ok_path = tmp_path / "ok.txt"
    ok_path.write_text(txt, encoding="utf-8")
    assert _detect_process_error("", "", ok_path) is False

    err_path = tmp_path / "err.txt"
    err_path.write_text(
        "PROCESS Procedure for SPSS Version 4.1\nANALYSIS NOTES AND ERRORS\nERROR: Variable names should be no more than eight characters.\n",
        encoding="utf-8",
    )
    assert _detect_process_error("", "", err_path) is True
