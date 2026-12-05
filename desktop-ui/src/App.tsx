import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FolderOpen,
  Lock,
  RotateCcw,
  Settings,
} from "lucide-react";
import { apiClient } from "./api/client";
import { openPathInSystem } from "./api/tauriBridge";
import type { AppSettings, LLMProvidersPayload, SessionStateSnapshot } from "./api/types";
import { SettingsModal } from "./components/SettingsModal";
import { Step1Import } from "./pages/Step1Import";
import { Step2CleanDiag } from "./pages/Step2CleanDiag";
import { Step3Analysis } from "./pages/Step3Analysis";
import { Step4Execute } from "./pages/Step4Execute";
import { Step5Export } from "./pages/Step5Export";

const STEPS = [
  { title: "1. 导入问卷与量表", desc: "上传 Excel / CSV / SPSS 数据，自动识别字段角色与李克特选项，配置量表维度" },
  { title: "2. 废卷筛查与体检", desc: "一键剔除作答过短、直线作答、测谎题错误废卷，秒级检验信度 α 与效度 KMO" },
  { title: "3. 选择统计分析", desc: "配置描述、差异、相关、分层回归或中介效应分析，支持 AI 大白话自动规划" },
  { title: "4. 运行本地 SPSS", desc: "自动调用本机 SPSS 跑出原版结果，或按三步引导完成半自动打包与解析" },
  { title: "5. 导出三线表与图", desc: "生成期刊标准 Word 三线表、300 DPI 高清中介路径图与 AI 论文第四章解读" },
];

export const EMPTY_STATE: SessionStateSnapshot = {
  is_demo_mode: false,
  stale_steps: [],
  dataset: null,
  dimensions: [],
  available_columns: [],
  cleaning_rules: null,
  cleaning_summary: null,
  diagnostics: null,
  pipeline_config: null,
  generated_syntax: "",
  oms_balanced: false,
  spss_run_result: null,
  parsed_bundle: null,
  interpretation: null,
  interpretation_unmatched: [],
  last_export_dir: null,
  export_artifacts: {},
};

type StepStatus = "completed" | "current" | "stale" | "locked";

export const App: React.FC = () => {
  const [step, setStep] = useState(0);
  const [state, setState] = useState<SessionStateSnapshot>(EMPTY_STATE);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [llmProviders, setLlmProviders] = useState<LLMProvidersPayload | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTab, setSettingsTab] = useState<"llm" | "spss">("llm");
  const [toast, setToast] = useState<{ msg: string; err: boolean } | null>(null);

  const openSettings = (tab: "llm" | "spss" = "llm") => {
    setSettingsTab(tab);
    setSettingsOpen(true);
  };

  const notify = (msg: string, isErr = false) => {
    setToast({ msg, err: isErr });
    setTimeout(() => setToast(null), 3800);
  };

  useEffect(() => {
    apiClient.getState().then(setState).catch(() => {});
    apiClient.getSettings().then(setSettings).catch(() => {});
    apiClient.getLlmProviders().then(setLlmProviders).catch(() => {});
  }, []);

  const handleStateUpdate = (next: SessionStateSnapshot) => {
    if (next.stale_steps.length > 0) {
      const newlyStale = next.stale_steps.filter((s) => !state.stale_steps.includes(s));
      if (newlyStale.length > 0) {
        notify(`前置配置已修改，第 ${newlyStale.join("、")} 步结果已标记为需更新，请依次重新确认。`, true);
      }
    }
    setState(next);
  };

  // 门禁解锁逻辑：第 1 步始终解锁；后续步依赖前一步是否完成且当前紧邻前一步未过期
  const stepDone = [
    Boolean(state.dataset),
    Boolean(state.cleaning_summary),
    Boolean(state.oms_balanced),
    Boolean(state.parsed_bundle),
    Boolean(state.last_export_dir),
  ];

  const isStepUnlocked = (idx: number): boolean => {
    if (idx === 0) return true;
    return stepDone[idx - 1];
  };

  const getStepStatus = (idx: number): StepStatus => {
    const stepNum = idx + 1;
    if (idx === step) return "current";
    if (state.stale_steps.includes(stepNum)) return "stale";
    if (stepDone[idx]) return "completed";
    if (isStepUnlocked(idx)) return "completed";
    return "locked";
  };

  const nextMissingHint = (): string => {
    if (step === 0 && !stepDone[0]) return "请先上传问卷文件或体验示例问卷";
    if (step === 1 && !stepDone[1]) return "请先点击【开始清洗并做量表体检】";
    if (step === 2 && !stepDone[2]) return "请先配置至少一项分析并点击【生成分析方案】";
    if (step === 3 && !stepDone[3]) return "请先完成 SPSS 运行并解析输出结果";
    return "";
  };

  const canGoNext = step < STEPS.length - 1 && isStepUnlocked(step + 1);

  const handleResetSession = async (skipConfirm = false) => {
    if (!skipConfirm && state.dataset) {
      const ok = window.confirm("确定要新建分析并清空当前所有已导入数据、清洗与分析结果吗？");
      if (!ok) return;
    }
    try {
      const fresh = await apiClient.resetSession();
      setState(fresh);
      setStep(0);
      notify("已重置为全新分析会话");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "重置失败", true);
    }
  };

  const handleOpenWorkspace = async () => {
    const target = state.last_export_dir || state.spss_run_result?.run_dir || settings?.workspace_dir;
    if (!target) {
      notify("当前尚未生成输出目录", true);
      return;
    }
    try {
      await openPathInSystem(target);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "打开目录失败", true);
    }
  };

  const activeProvider = llmProviders?.providers.find(
    (p) => p.id === llmProviders.active_provider_id
  );

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-row">
          <img src="./app-icon.svg" alt="spss-agent" className="brand-icon" />
          <div className="brand-title">spss-agent</div>
        </div>
        <div className="brand-sub">教育心理学问卷分析助手 v0.2</div>

        <div className="nav-list">
          {STEPS.map((s, idx) => {
            const st = getStepStatus(idx);
            const unlocked = isStepUnlocked(idx);
            const isStale = state.stale_steps.includes(idx + 1);
            return (
              <button
                key={s.title}
                disabled={!unlocked && !isStale && idx !== step}
                title={!unlocked && !isStale ? `请先完成第 ${idx} 步` : s.title}
                className={`nav-item ${idx === step ? "active" : ""} ${
                  isStale && idx !== step ? "stale" : ""
                } ${!unlocked && !isStale && idx !== step ? "locked" : ""}`}
                onClick={() => {
                  if (unlocked) setStep(idx);
                }}
              >
                <span>{s.title}</span>
                {isStale && idx !== step ? (
                  <span className="nav-stale-badge">需更新</span>
                ) : st === "completed" && stepDone[idx] ? (
                  <CheckCircle2 size={15} color="#86efac" />
                ) : st === "locked" ? (
                  <Lock size={14} color="#94a3b8" />
                ) : null}
              </button>
            );
          })}
        </div>

        <button className="sidebar-btn" onClick={() => openSettings("llm")}>
          <Settings size={15} /> 环境与 AI 模型设置
        </button>
      </aside>

      <div className="main-area">
        <header className="header-bar">
          <div>
            <h1 className="header-title">{STEPS[step].title}</h1>
            <p className="header-desc">{STEPS[step].desc}</p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <button className="btn" onClick={handleOpenWorkspace}>
              <FolderOpen size={14} /> 打开输出目录
            </button>
            <button className="btn" onClick={() => handleResetSession(false)}>
              <RotateCcw size={14} /> 新建 / 重置分析
            </button>
          </div>
        </header>

        {state.is_demo_mode && (
          <div className="demo-strip">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <AlertTriangle size={16} />
              <span>当前为演示数据模式（仅供功能体验，请勿直接用于论文汇报）</span>
            </div>
            <button className="btn" style={{ padding: "4px 10px", fontSize: 12 }} onClick={() => handleResetSession(true)}>
              退出示例并重置
            </button>
          </div>
        )}

        <main className="content-scroll">
          {/* 5 个步骤全部保活挂载，切换步骤绝不丢失未提交草稿 */}
          <div className={`step-panel ${step === 0 ? "" : "hidden"}`}>
            <Step1Import state={state} onStateChange={handleStateUpdate} notify={notify} />
          </div>
          <div className={`step-panel ${step === 1 ? "" : "hidden"}`}>
            <Step2CleanDiag state={state} onStateChange={handleStateUpdate} notify={notify} />
          </div>
          <div className={`step-panel ${step === 2 ? "" : "hidden"}`}>
            <Step3Analysis state={state} onStateChange={handleStateUpdate} notify={notify} />
          </div>
          <div className={`step-panel ${step === 3 ? "" : "hidden"}`}>
            <Step4Execute
              state={state}
              settings={settings}
              onStateChange={handleStateUpdate}
              onOpenSettings={() => openSettings("spss")}
              notify={notify}
            />
          </div>
          <div className={`step-panel ${step === 4 ? "" : "hidden"}`}>
            <Step5Export state={state} onStateChange={handleStateUpdate} notify={notify} />
          </div>
        </main>

        <footer className="footer-bar">
          <button className="btn" disabled={step === 0} onClick={() => setStep((s) => s - 1)}>
            <ChevronLeft size={15} /> 上一步
          </button>

          <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
            <button
              className="model-pill"
              onClick={() => openSettings("llm")}
              title="点击切换或管理自定义模型"
            >
              <span className={`dsh-status-dot ${activeProvider?.configured ? "ok" : "bad"}`} />
              <span>
                {activeProvider
                  ? `${activeProvider.name}: ${llmProviders?.active_model || activeProvider.effective_model}`
                  : "未配置 AI 模型"}
              </span>
            </button>
            <span style={{ fontSize: 12.5, color: "var(--muted)" }}>
              第 {step + 1} / {STEPS.length} 步
            </span>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {nextMissingHint() && (
              <span style={{ fontSize: 12, color: "var(--muted)" }}>{nextMissingHint()}</span>
            )}
            <button
              className="btn btn-primary"
              disabled={!canGoNext}
              onClick={() => canGoNext && setStep((s) => s + 1)}
            >
              下一步 <ChevronRight size={15} />
            </button>
          </div>
        </footer>
      </div>

      <SettingsModal
        open={settingsOpen}
        initialTab={settingsTab}
        onClose={() => setSettingsOpen(false)}
        onSaved={setSettings}
        onProvidersUpdated={setLlmProviders}
        notify={notify}
      />

      {toast && (
        <div className={`toast ${toast.err ? "err" : "ok"}`}>{toast.msg}</div>
      )}
    </div>
  );
};
