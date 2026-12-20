# spss-agent

面向教育心理学与实证研究者的 **SPSS 问卷数据分析桌面工作台**（`TS + React 19 + Vite 6 + Tailwind CSS v4 + Liquid Glass UI + Tauri v2 + Python FastAPI` 三层架构）。

核心设计原则：**计算确定性，语义智能化**。  
所有数据清洗、信效度预检、SPSS 语法编译、OMS OXML / Hayes PROCESS 纯文本双轨解析、中介效应判定、APA/心理学标准三线表 Word 导出以及 300 DPI 统计图表与中介路径图绘制，均由本地确定性引擎完成；AI 大模型仅承担量表维度语义识别、自然语言分析规划与第四章学术文本撰写，并通过数值一致性审计防止“数字幻觉”。

---

## 核心特性

- **五步防呆向导与状态机门禁**
  1. **导入问卷与量表**：支持 `.xlsx` / `.csv` / `.sav`，自动识别字段角色（量表题项 / 人口学分组 / 作答时长 / 前后测总分 / 测谎题）、中文李克特 5/7 点自动编码，以及 **旧版中文 `.sav`（Windows-1252 头 GBK 伪乱码）自动回退恢复**。
  2. **废卷筛查与体检**：按作答时长、连续同答（直线作答）、零方差、注意力测谎题、缺失比例筛查废卷，实时计算 Cronbach's $\alpha$、CITC、删除后 $\alpha$ 建议及 KMO / Bartlett 球形检验。
  3. **选择统计分析**：可视化配置描述统计、差异检验（独立 *t* / 配对 *t* / 单因素 ANOVA / ANCOVA）、相关分析（Pearson / Spearman）、分层多元线性回归与中介效应检验（温忠麟三步法 + Hayes PROCESS Model 4），支持 AI 大白话自动规划与可选 **SPSS 原生图表语法输出**（`/BARCHART FREQ`、`/PLOT MEANS`、`GRAPH /BAR(SIMPLE)=MEAN(...) BY ...`）。
  4. **运行本地 SPSS**：
     - **模式 A（静默自动运行）**：调用本地 `stats.exe -production silent` 自动运行并保留 `.spv` 证据文件与 `oms_output.xml` / `process_output.txt`；支持设置面板直达“本地 SPSS 环境”与一键自动扫描本机 SPSS 路径。
     - **模式 B（半自动任务包）**：一键生成 `cleaned_data.sav` + `analysis.sps` + 运行说明，兼容任意版本 SPSS 手动“运行 → 全部”后回读解析。
     - 演示数据隔离条与折叠式离线调试区，防止示例结果混入真实论文数据。
  5. **导出三线表与图（含 300 DPI 统计图表工坊 Chart Studio）**：
     - 预览标准统计表、300 DPI 中介路径图（含部分/完全/遮掩/不显著自动判定）、AI 双视角解读与数值审计。
     - **300 DPI 统计图表工坊**：根据分析结果智能推荐学术图表，并支持基于清洗后数据自由定制 **6 类统计图表（分组柱状图、堆叠柱状图、单变量柱状图、均值±误差棒图、箱线图、散点回归拟合图）与相关矩阵热力图**，内置 4 套学术配色（含 `academic_blue`），同时导出 300 DPI `.png` 与矢量 `.svg`，勾选后自动按 `图 1 ...` 图注嵌入 Word 报告“统计分析图表”章节并打包进 `spss_agent_deliverables.zip`。
     - 支持通过 **Windows 原生文件夹选择器** 自定义成果保存目录，一键保存 `.docx`、`.png`、`.svg` 与 `.zip`。
- **Liquid Glass UI 与无边框原生桌面体验**
  - 采用 React 19 + Tailwind CSS v4 + WebGL2 液态玻璃组件，支持 **浅色 / 深色主题** 一键切换与 **Tauri v2 无边框自定义顶栏 / 窗口控制按钮**（支持拖拽与双击最大化）。
  - 左侧三阶段分组步骤导航（`阶段一 · 数据准备` / `阶段二 · 统计建模` / `阶段三 · 论文产出`）配备 `GlassLens` 实时折射滑块，底部提供实时流程进度概览；设置弹窗支持“模型设置 / 本地 SPSS 环境”页签切换时的高度平滑变形与模糊滑入动效。
- **多提供商与自定义模型管理**
  - 内置 DeepSeek / OpenAI / Anthropic 等主流提供商，同时支持任意兼容 OpenAI 协议的自建/中转接口，支持拉取可用模型列表、一键切换或删除配置。
- **绿色桌面发布形态**
  - 支持 Tauri v2 + PyInstaller `--onedir` 打包为 Windows 免环境绿色版（[build_python_sidecar.py](./scripts/build_python_sidecar.py) + `cargo build --release --features custom-protocol`）。

---

## 详细使用手册

完整图文级步骤说明与常见问题排查请阅读：[USER_MANUAL.md](./USER_MANUAL.md)。

---

## 环境安装与开发运行

### 1. Python 引擎环境（需要 Python >= 3.11）

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
```

如需在本机静默调用 IBM SPSS Statistics 与 Hayes PROCESS 宏，可在 `.env` 中配置（也可在桌面端设置弹窗中图形化扫描与保存）：

```env
SPSS_EXECUTABLE_PATH=C:\Program Files\IBM\SPSS\Statistics\27\stats.exe
PROCESS_MACRO_PATH=C:\SPSS\PROCESS\process.sps
```

### 2. 前端与桌面端启动（需要 Node.js >= 20，推荐 Node 24 LTS；Tauri 原生打包另需 Rust + MSVC）

```powershell
# 构建 TS + React 前端
cd desktop-ui
npm install
npm run build
cd ..
```

- **方式 1（Tauri v2 开发模式）**：双击 [run_tauri_dev.bat](./run_tauri_dev.bat)
- **方式 2（Edge 无边框桌面模式，无需 Rust）**：双击 [run_react_desktop.bat](./run_react_desktop.bat)
- **方式 3（构建独立 Windows 绿色版 / 安装包）**：
  ```powershell
  .\.venv\Scripts\python.exe scripts\build_python_sidecar.py
  cd desktop-ui
  npm run build
  cargo build --release --features custom-protocol --manifest-path src-tauri\Cargo.toml
  ```
- **备选入口**：PySide6 版（[run_desktop.bat](./run_desktop.bat)）与 Streamlit 版（[run.bat](./run.bat)）。

---

## 运行自动化测试

```powershell
.\.venv\Scripts\pytest.exe -v
```

当前测试套件覆盖清洗/信效度、Syntax 编译与 OMS 闭合校验、SPSS 27 中文 OXML / PROCESS v4.1 双轨解析、300 DPI 统计图表与中介路径图绘制、Word 三线表与自动插图导出、FastAPI 全五步闭环、多模型注册表与自定义目录导出（共 29 项测试）。

---

## 项目架构

```text
spss-agent/
├── README.md                        # 项目总览与开发指南
├── USER_MANUAL.md                   # 研究者向详细使用手册
├── PRD.md                           # 原始需求与算法规范文档
├── UI_UX_OPTIMIZATION_SPEC.md       # 桌面端全链路交互优化规范
├── pyproject.toml                   # Python 依赖与 pytest 配置
├── .env.example                     # 环境变量模板
├── LICENSE                          # MITNC-1.0 源代码可用协议（排除 Anthropic / Claude）
├── desktop-ui/                      # 前端 (TS + React 19 + Vite 6 + Tailwind v4) 与 Tauri v2 桌面壳
│   ├── src/
│   │   ├── App.tsx                  # 三阶段门禁导航、无边框顶栏与全局会话骨架
│   │   ├── api/                     # FastAPI 客户端与 Tauri 窗口/文件 IPC 桥接
│   │   ├── utils/theme.ts           # 浅色 / 深色主题切换与持久化
│   │   ├── components/
│   │   │   ├── liquid-glass/        # WebGL2 Liquid Glass UI 液态玻璃组件库
│   │   │   ├── ChartStudio.tsx      # 300 DPI 学术统计图表工坊
│   │   │   ├── SettingsModal.tsx    # 模型与本地 SPSS 环境设置弹窗
│   │   │   └── DimensionModal.tsx   # 量表维度编辑弹窗
│   │   └── pages/                   # Step1 ~ Step5 五个向导工作区页面
│   └── src-tauri/                   # Rust 桌面壳、窗口 IPC、图标资源与侧车拉起逻辑
├── src/                             # Python 本地数据/AI 引擎
│   ├── config.py                    # 配置加载与目录隔离
│   ├── api/                         # FastAPI 服务与本地会话状态机
│   ├── core/                        # 加载器、清洗、信效度体检、语法编译、SPSS 调度、OXML/PROCESS 解析
│   ├── desktop/                     # 本机 SPSS 扫描、.env 读写与 Windows 原生文件夹选择器
│   ├── exporters/                   # Word 三线表、统计图表工坊与 300 DPI 中介路径图导出
│   ├── llm/                         # 多提供商模型管理、Prompt 与数值核验审计
│   └── schemas/                     # Pydantic v2 强类型契约模型（含 charts 图表契约）
├── templates/spss/                  # 7 套 Jinja2 SPSS 标准语法模板（含 OXML 与 PROCESS /longname=1）
├── scripts/                         # PyInstaller Sidecar 与独立可执行文件构建脚本
└── tests/                           # 29 项端到端与模块单元测试及离线夹具（含 test_charts_and_docx_figures.py）
```

---

## 许可证与第三方软件声明

- 本项目原创代码采用 [MIT + NO CLAUDE License (MITNC-1.0)](./LICENSE) 发布（SPDX: `LicenseRef-MITNC-1.0`，属源代码可用协议，非 OSI 认证开源协议；明确排除 Anthropic, PBC 及其关联方与 Claude 相关产品/训练/评估用途）。此前已按 MIT 发布的提交仍受 MIT 协议约束。
- **前端组件致谢**：桌面端 `desktop-ui/src/components/liquid-glass/` 集成了 [Liquid Glass UI (`bilalgursen/liquid-glass`)](https://github.com/bilalgursen/liquid-glass) 的 WebGL2 液态玻璃组件（采用 MIT License 授权）。
- **第三方软件声明**：本工具本身不包含也不分发 IBM SPSS Statistics 与 Andrew F. Hayes PROCESS 宏文件。如需使用本地自动运行或 PROCESS 中介分析功能，请自行从官方合法渠道获取并在本机安装对应软件及宏文件后在设置中指定其路径。
