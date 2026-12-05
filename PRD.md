# spss-agent 软件开发需求文档 (PRD)

## 1. 背景与痛点

教育心理学、应用心理学及教育实证研究中的问卷调查与教学干预实验（如前测-后测、实验班 vs. 对照班、学习动机/心理健康量表、中介效应检验等），在传统 SPSS 手工分析流程中普遍面临以下痛点：

1. **原始问卷数据清洗繁琐且易出错**：问卷星/Credamo 导出的 `.xlsx`/`.csv` 文件通常包含冗长中文题干、文本型李克特选项、反向计分题、注意力检测题（测谎题）、直线作答与作答时长过短的废卷，手工处理耗时且缺乏可复现记录。
2. **信效度诊断与删题决策成本高**：需要在 SPSS 中反复点选 Reliability Analysis 与 Factor Analysis，人工核对 CITC、删除该题后 Cronbach's $\alpha$、KMO 与 Bartlett 球形检验结果。
3. **SPSS 语法与 Hayes PROCESS 操作门槛高**：中介效应（特别是多分类自变量 `/mcx=1`、协变量 `/cov=`、Bootstrap 5000 次重抽样、遮掩效应 vs. 部分/完全中介判定）极易因勾选错误导致结论偏差。
4. **统计结果向论文三线表与路径图转换耗时**：从 SPSS Viewer 拷贝数值、计算效应占比、整理 APA / 中文核心期刊三线表（顶线 1.5pt、栏目线 0.75pt、底线 1.5pt、无竖线、显著性星号标注）以及手绘中介路径图需要大量重复劳动。
5. **纯 LLM 统计计算的幻觉风险**：直接将原始数据交给大语言模型进行数值计算存在严重的数值幻觉问题，学术场景要求**零幻觉、完全可审计、可复现**。

---

## 2. 核心设计原则

**计算确定性，语义智能化（Deterministic Computation, Intelligent Semantics）**

- **统计计算 100% 确定性**：所有数据清洗、信效度预检、SPSS 语法生成、OMS/PROCESS 结果解析、中介效应类型判定、三线表排版与路径图绘制，均由本地确定性 Python 引擎和本地 SPSS 引擎执行，严禁 LLM 凭空生成或修改任何统计数值。
- **语义理解与文字撰写智能化**：LLM 仅在明确边界内负责问卷结构映射建议、分析方案规划、以及基于确定性解析结果（JSON/Pydantic Schema）生成符合学术规范的结果解读草稿。
- **离线可验证与可追溯**：每次运行均在 `workspace/run_YYYYMMDD_HHMMSS/` 归档原始数据映射、生成的 `.sps` 语法文件、SPSS OMS XML / PROCESS TXT 原始输出与最终导出物。

---

## 3. 端到端业务流程

```text
[原始问卷 Excel/CSV/SAV]
        │
        ▼
[M1: 数据加载、变量映射与清洗诊断]
  ├─ 中文题干 -> 合法 SPSS 变量名 + Variable/Value Labels
  ├─ 中文李克特文本 -> 数值编码
  ├─ 废卷筛查 (作答时长 / 直线作答 / 测谎题 / 缺失比例)
  ├─ 反向计分 + 维度均分/总分合成
  └─ 本地确定性预检 (Cronbach's α / CITC / 删题建议 / KMO & Bartlett / 偏度峰度与 3σ)
        │
        ▼
[M2: SPSS 语法编译与双轨 OMS 包装]
  ├─ 参数校验 (Pydantic v2 + 变量名防注入校验)
  ├─ Jinja2 渲染标准 .sps 语法 (清洗 / 描述 / 差异 / 相关 / 回归 / 温忠麟三步法 + PROCESS Model 4)
  └─ 双轨 OMS 包装 (原生表格 -> FORMAT=XML；PROCESS 文本 -> FORMAT=TEXT)
        │
        ▼
[M3: SPSS 双模式执行调度]
  ├─ 模式 A: 静默命令行调用 stats.exe -production（超时与返回码监控）
  └─ 模式 B: 半自动导出 .sps 与数据打包，监测目标输出文件就绪
        │
        ▼
[M4: 确定性结果解析与效应判定]
  ├─ OMS XML 解析器 -> 标准化结果模型
  ├─ PROCESS TXT 正则解析器 -> a, b, c, c', BootLLCI, BootULCI
  └─ 确定性中介判定 (不显著 / 完全中介 / 部分中介+效应占比 / 遮掩效应)
        │
        ▼
[M5: 学术成果导出与智能解读]
  ├─ python-docx 标准三线表导出 (.docx，含 * / ** / *** 标注)
  ├─ matplotlib 300 DPI 三角中介路径图 (.png)
  └─ (Phase 2/3) 基于确定性 JSON 的 LLM 学术解读与 Streamlit 交互工作台
```

---

## 4. 五大核心模块规格 (M1 ~ M5)

### M1：数据内核与本地确定性诊断 (`src/core/data_loader.py`, `cleaner.py`, `diagnostics.py`)
- **多格式读取**：支持 `.xlsx`、`.csv`、`.sav`，输出标准化 DataFrame 与元数据（`variable_labels`, `value_labels`）。
- **自动编码映射**：将冗长中文题干自动映射为合法 SPSS 变量名（如 `Q1, Q2...`），保留已有合法短英文变量名；内置常见 5 点 / 7 点中文李克特文本选项到数值的批量映射。
- **固定规则废卷筛查**：
  - 作答时长过短检测（`min_duration_seconds`）；
  - 直线作答（最长连续相同选项数阈值 `max_consecutive_same`）与行标准差为 0 检测（`drop_zero_variance`）；
  - 注意力检测题 / 测谎题精确校验（`attention_checks`）；
  - 行缺失值比例超限检测（`max_missing_ratio`）；
  - 输出分规则剔除计数明细与最终有效样本数。
- **反向计分与维度合成**：按 `max_val + min_val - x` 执行反向计分，支持按维度合成均分（mean）或总分（sum）。
- **确定性信效度与分布诊断**：
  - **Cronbach's $\alpha$**：计算每个维度整体 $\alpha$、各题项校正项总计相关性（CITC）及删除该题后的 $\alpha$（`alpha_if_deleted`），当删除某题能提升 $\alpha$ 时自动生成可读优化建议。
  - **效度预检**：KMO 抽样适切性检验值与 Bartlett 球形检验（$\chi^2, df, p$）。
  - **分布预检**：各维度偏度（Skewness）、峰度（Kurtosis）与 $3\sigma$ 极端值计数。

### M2：Pydantic Schema 与 SPSS 语法模板引擎 (`src/schemas/`, `templates/spss/`, `src/core/syntax_builder.py`)
- **严格 Schema 约束（Pydantic v2）**：涵盖变量映射、量表维度、清洗规则、五大统计分析配置（描述、差异、相关、分层回归、中介效应）及标准化输出模型。
- **变量名合法性校验**：严格限制变量名符合 SPSS 规范（首字符字母、仅含字母/数字/下划线/点号、禁用保留字与注入字符）。
- **7 套标准 Jinja2 SPSS 模板**：
  1. `base_oms_wrapper.sps.j2`：双轨 OMS 包装，原生透视表输出 `FORMAT=XML`，PROCESS 文本输出 `FORMAT=TEXT`，保证 `OMS` / `OMSEND` 严格成对闭合。
  2. `cleaning.sps.j2`：`VARIABLE LABELS`, `VALUE LABELS`, `SELECT IF`, `RECODE`, `COMPUTE`。
  3. `descriptives.sps.j2`：`FREQUENCIES`（分类变量）与 `DESCRIPTIVES`（连续变量）。
  4. `difference.sps.j2`：独立样本 `T-TEST`、配对样本 `T-TEST`、单因素 `ONEWAY`（含事后比较）、协方差分析 `UNIANOVA`（ANCOVA）。
  5. `correlation.sps.j2`：`CORRELATIONS`（Pearson）与 `NONPAR CORR`（Spearman）。
  6. `regression.sps.j2`：分层多元线性回归 `REGRESSION`（支持多 `blocks` 分层 `METHOD=ENTER` 与 `COLLIN TOL` 输出 VIF）。
  7. `mediation_process.sps.j2`：双轨中介语法——先执行原生温忠麟三步法 `REGRESSION`，再独立包裹 `OMS /SELECT TEXTS /DESTINATION FORMAT=TEXT` 执行 `PROCESS y=... /x=... /m=... /model=4 /boot=5000`，按配置自动注入 `/cov=`、`/mcx=1` 及连续变量标准化逻辑。

### M3：SPSS 双模式执行调度器 (`src/core/spss_runner.py`)
- **模式 A（静默命令行执行）**：调用本地 `stats.exe -production`，内置超时控制、标准输出/错误捕获与退出码校验。
- **模式 B（半自动导出与检测）**：在 `workspace/run_YYYYMMDD_HHMMSS/` 归档打包 `.sps` 语法文件与清洗后数据文件，提供输出文件（OMS XML / PROCESS TXT）存在性与非空就绪检查函数。

### M4：双轨输出解析与确定性中介判定 (`src/core/parsers/`)
- **`oms_xml_parser.py`**：支持带 XML 命名空间的 SPSS `outputTree` 结构解析，提取描述统计、差异检验（$t / F / p / M \pm SD$）、相关矩阵、回归系数（含 VIF / $R^2$）与三步法回归结果。
- **`process_txt_parser.py`**：基于稳健正则解析 Hayes PROCESS v4 文本输出，提取路径系数（$a, b, c, c'$）、标准误、$t$ 值、$p$ 值以及 Bootstrap 95% 置信区间（`BootLLCI`, `BootULCI`），并严格执行四类确定性中介判定：
  - `boot_llci <= 0 <= boot_ulci` → `NOT_SIGNIFICANT`（中介效应不显著）
  - CI 不含 0 且 $c'$ 不显著（$p \ge 0.05$）→ `FULL_MEDIATION`（完全中介）
  - CI 不含 0 且 $c'$ 显著（$p < 0.05$）且 $a \times b$ 与 $c'$ 同号 → `PARTIAL_MEDIATION`（部分中介，计算效应占比 `effect_ratio_pct = (ab / c) * 100`）
  - CI 不含 0 且 $c'$ 显著（$p < 0.05$）且 $a \times b$ 与 $c'$ 异号 → `SUPPRESSION_EFFECT`（遮掩效应）

### M5：三线表与高清路径图导出 (`src/exporters/`)
- **`docx_tables.py`**：通过 `python-docx` 操作底层 OOXML 边框属性，生成标准中文教育心理学 / APA 三线表（顶线 1.5pt、栏目线 0.75pt、底线 1.5pt、无竖线），自动标注显著性星号（`* p < .05`, `** p < .01`, `*** p < .001`），覆盖全部 5 大类分析表（含中介回归表 1 与 Bootstrap 效应分解表 2）。
- **`mediation_plot.py`**：基于 `matplotlib` 输出 300 DPI 标准三角中介路径图（$X$ 左下、$M$ 顶部、$Y$ 右下，带变量框、有向箭头、路径系数 $a, b, c'$ 及显著性星号），自动适配中文字体（`SimHei` / `Microsoft YaHei` 等）并消除负号与字体乱码警告。

---

## 5. 技术栈

| 层次 | 选型 |
| --- | --- |
| 运行环境 | Python >= 3.11 |
| 数据与统计内核 | `pandas`, `numpy`, `scipy`, `openpyxl`, `pyreadstat` |
| 数据校验与配置 | `pydantic>=2.8`, `python-dotenv` |
| 语法模板与解析 | `jinja2`, `lxml` |
| 文档与可视化导出 | `python-docx`, `matplotlib` |
| LLM 与 Web UI (Phase 2/3) | `openai` (兼容 OpenAI 接口), `streamlit` |
| 自动化测试 | `pytest` |

---

## 6. 目录结构

```text
spss-agent/
├── PRD.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── README.md
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── cleaning.py
│   │   ├── analysis.py
│   │   └── results.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── data_loader.py
│   │   ├── cleaner.py
│   │   ├── diagnostics.py
│   │   ├── syntax_builder.py
│   │   ├── spss_runner.py
│   │   └── parsers/
│   │       ├── __init__.py
│   │       ├── oms_xml_parser.py
│   │       └── process_txt_parser.py
│   └── exporters/
│       ├── __init__.py
│       ├── docx_tables.py
│       └── mediation_plot.py
├── templates/
│   └── spss/
│       ├── base_oms_wrapper.sps.j2
│       ├── cleaning.sps.j2
│       ├── descriptives.sps.j2
│       ├── difference.sps.j2
│       ├── correlation.sps.j2
│       ├── regression.sps.j2
│       └── mediation_process.sps.j2
└── tests/
    ├── fixtures/
    ├── test_cleaner_diagnostics.py
    ├── test_syntax_builder.py
    ├── test_parsers.py
    └── test_exporters.py
```

---

## 7. 分阶段开发路线图与验收标准

### Phase 1：数据内核与确定性引擎（当前阶段）
- **交付内容**：工程脚手架、`PRD.md`、Pydantic Schema、数据加载与清洗诊断引擎、7 套 SPSS Jinja2 模板与语法编译器、SPSS 双模式调度框架、OMS XML / PROCESS TXT 解析器与中介判定、三线表 `.docx` 与 300 DPI 中介路径图导出器、完整离线测试夹具与 `pytest` 闭环测试。
- **验收标准**：
  - 废卷筛查 100% 精准识别预设测试样本，反向计分与维度合成无误；
  - Cronbach's $\alpha$ 与参考值误差 `< 1e-4`，KMO/Bartlett 及删题建议输出准确；
  - 所有 SPSS 模板生成的 `.sps` 合法、`OMS`/`OMSEND` 成对闭合、双轨 OMS 完整、`/mcx=1` 与 `/cov=` 按需注入；
  - OMS XML 解析准确，PROCESS TXT 对 4 类中介情形的系数提取、结论判定与效应占比 100% 准确；
  - `.docx` 可重新读取且包含标准三线表 OOXML 边框与星号标注，`.png` 为 300 DPI 有效图像；
  - `pytest -v` 全部通过（100% PASSED），离线无外部依赖运行。

### Phase 2：LLM 语义编排层
- **交付内容**：问卷题干智能维度归类与反向题推荐、自然语言分析需求到 `AnalysisPipelineConfig` 的结构化转换、基于确定性解析结果的 APA/中文教育心理学学术文字报告生成器（带数值一致性校验守卫）。
- **验收标准**：所有生成文本中的数值均与确定性解析结果严格一致，无幻觉数字。

### Phase 3：Streamlit 交互工作台与实机 SPSS 联调
- **交付内容**：多步骤 Web UI（上传与诊断 → 清洗确认 → 分析配置与语法预览 → SPSS 一键/半自动执行 → 三线表/路径图/解读报告打包下载）、本地 SPSS Statistics + PROCESS 实机端到端验证。
- **验收标准**：非编程背景教育心理学研究者可在 10 分钟内完成从问卷原始表到论文结果初稿的全流程交付。
