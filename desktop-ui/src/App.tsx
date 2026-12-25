import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileBarChart2,
  FileSpreadsheet,
  FolderOpen,
  Lock,
  Minus,
  Moon,
  PlayCircle,
  RotateCcw,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  Sun,
  X,
} from "lucide-react";
import { apiClient } from "./api/client";
import {
  closeWindow,
  isTauriRuntime,
  isWindowMaximized,
  minimizeWindow,
  openPathInSystem,
  startWindowDragging,
  toggleMaximizeWindow,
} from "./api/tauriBridge";
import type { AppSettings, LLMProvidersPayload, SessionStateSnapshot } from "./api/types";
import { SettingsModal } from "./components/SettingsModal";
import type {
  PrimaryActionReporter,
  StepPrimaryAction,
} from "./components/stepPrimaryAction";
import { GlassActionButton } from "@/components/liquid-glass/glass-action-button";
import { GlassButton } from "@/components/liquid-glass/glass-button";
import {
  GlassButtonGroup,
  GlassButtonGroupItem,
  GlassButtonGroupSeparator,
} from "@/components/liquid-glass/glass-button-group";
import { GlassLens } from "@/components/liquid-glass/glass-lens";
import {
  GlassDialog,
  GlassDialogClose,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogFooter,
  GlassDialogTitle,
} from "@/components/liquid-glass/glass-dialog";
import { GlassToaster, toast } from "@/components/liquid-glass/glass-toast";
import { Step1Import } from "./pages/Step1Import";
import { Step2CleanDiag } from "./pages/Step2CleanDiag";
import { Step3Analysis } from "./pages/Step3Analysis";
import { Step4Execute } from "./pages/Step4Execute";
import { Step5Export } from "./pages/Step5Export";
import { useTheme } from "./utils/theme";

const STEPS = [
  {
    idx: 0,
    num: "01",
    title: "导入问卷与量表",
    shortDesc: "上传问卷 · 字段尺度 · 维度划分",
    desc: "上传 Excel / CSV / SPSS 数据，自动识别字段角色与李克特选项，配置量表维度",
    icon: FileSpreadsheet,
  },
  {
    idx: 1,
    num: "02",
    title: "废卷筛查与体检",
    shortDesc: "质控剔除 · 信度 α · 效度 KMO",
    desc: "一键剔除作答过短、直线作答、测谎题错误废卷，秒级检验信度 α 与效度 KMO",
    icon: ShieldCheck,
  },
  {
    idx: 2,
    num: "03",
    title: "选择统计分析",
    shortDesc: "描述 · 差异 · 相关 · 回归 · 中介",
    desc: "配置描述、差异、相关、分层回归或中介效应分析，支持 AI 大白话自动规划",
    icon: SlidersHorizontal,
  },
  {
    idx: 3,
    num: "04",
    title: "运行统计分析",
    shortDesc: "内置秒算 · SPSS 复核 .spv",
    desc: "默认使用内置确定性引擎毫秒级出结果（对齐 SPSS 27 口径），亦可一键调用本机 SPSS 导出 .spv 证据",
    icon: PlayCircle,
  },
  {
    idx: 4,
    num: "05",
    title: "导出三线表与图",
    shortDesc: "Word 三线表 · 300 DPI 图 · 解读",
    desc: "生成期刊标准 Word 三线表、300 DPI 高清论文统计图与 AI 论文第四章解读",
    icon: FileBarChart2,
  },
] as const;

const STEP_MODULES = [
  { key: "prep", label: "阶段一 · 数据准备", stepIndices: [0, 1] },
  { key: "model", label: "阶段二 · 统计建模", stepIndices: [2, 3] },
  { key: "export", label: "阶段三 · 论文产出", stepIndices: [4] },
] as const;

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
  engine_mode: null,
  compute_elapsed_ms: null,
  parsed_bundle: null,
  interpretation: null,
  interpretation_unmatched: [],
  last_export_dir: null,
  export_artifacts: {},
  charts: [],
};

type StepStatus = "completed" | "current" | "stale" | "locked";

export const App: React.FC = () => {
  const { theme, toggleTheme } = useTheme();
  const inDesktop = isTauriRuntime();
  const [step, setStep] = useState(0);
  const [state, setState] = useState<SessionStateSnapshot>(EMPTY_STATE);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [llmProviders, setLlmProviders] = useState<LLMProvidersPayload | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTab, setSettingsTab] = useState<"llm" | "spss">("llm");
  const [resetConfirmOpen, setResetConfirmOpen] = useState(false);
  const [maximized, setMaximized] = useState(false);
  const [primaryActions, setPrimaryActions] = useState<
    Record<number, StepPrimaryAction | null>
  >({});

  const reporters = useMemo<PrimaryActionReporter[]>(
    () =>
      [0, 1, 2, 3, 4].map((i) => (action) => {
        setPrimaryActions((prev) =>
          prev[i] === action ? prev : { ...prev, [i]: action }
        );
      }),
    []
  );

  const openSettings = (tab: "llm" | "spss" = "llm") => {
    setSettingsTab(tab);
    setSettingsOpen(true);
  };

  const notify = (msg: string, isErr = false) => {
    if (isErr) {
      toast.error(msg);
    } else {
      toast.success(msg);
    }
  };

  useEffect(() => {
    apiClient.getState().then(setState).catch(() => {});
    apiClient.getSettings().then(setSettings).catch(() => {});
    apiClient.getLlmProviders().then(setLlmProviders).catch(() => {});
    if (inDesktop) {
      isWindowMaximized().then(setMaximized).catch(() => {});
    }
  }, [inDesktop]);

  const handleStateUpdate = (next: SessionStateSnapshot) => {
    if (next.stale_steps.length > 0) {
      const newlyStale = next.stale_steps.filter((s) => !state.stale_steps.includes(s));
      if (newlyStale.length > 0) {
        notify(`前置配置已修改，第 ${newlyStale.join("、")} 步结果已标记为需更新，请依次重新确认。`, true);
      }
    }
    setState(next);
  };

  const stepDone = [
    Boolean(state.dataset),
    Boolean(state.cleaning_summary),
    Boolean(state.oms_balanced),
    Boolean(state.parsed_bundle),
    Boolean(state.last_export_dir),
  ];

  const completedCount = stepDone.filter(Boolean).length;
  const progressPct = Math.round((completedCount / STEPS.length) * 100);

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
    if (step === 1 && !stepDone[1]) return "请先点击右侧【开始清洗并做量表体检】";
    if (step === 2 && !stepDone[2]) return "请先配置至少一项分析并点击右侧【生成分析方案】";
    if (step === 3 && !stepDone[3]) return "请先点击右侧【立即运行内置统计引擎】或使用 SPSS 复核";
    return "";
  };

  const canGoNext = step < STEPS.length - 1 && isStepUnlocked(step + 1);
  const currentAction = primaryActions[step] ?? null;
  const isLastStep = step === STEPS.length - 1;
  const needsAction = !stepDone[step] || state.stale_steps.includes(step + 1);
  const footerHint = currentAction?.disabled
    ? currentAction.hint || nextMissingHint()
    : currentAction
    ? ""
    : nextMissingHint();

  const executeResetSession = async () => {
    try {
      const fresh = await apiClient.resetSession();
      setState(fresh);
      setStep(0);
      notify("已重置为全新分析会话");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "重置失败", true);
    }
  };

  const handleResetSession = (skipConfirm = false) => {
    if (!skipConfirm && state.dataset) {
      setResetConfirmOpen(true);
      return;
    }
    void executeResetSession();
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

  const handleTitleBarMouseDown = (e: React.MouseEvent<HTMLElement>) => {
    if (!inDesktop || e.button !== 0) return;
    const el = e.target as HTMLElement | null;
    if (el?.closest("button, a, input, select, textarea, [data-no-drag]")) return;
    void startWindowDragging();
  };

  const handleTitleBarDoubleClick = (e: React.MouseEvent<HTMLElement>) => {
    if (!inDesktop) return;
    const el = e.target as HTMLElement | null;
    if (el?.closest("button, a, input, select, textarea, [data-no-drag]")) return;
    void toggleMaximizeWindow().then(setMaximized);
  };

  const activeProvider = llmProviders?.providers.find(
    (p) => p.id === llmProviders.active_provider_id
  );

  return (
    <div
      className={`grid h-dvh w-full grid-cols-[296px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)] overflow-hidden bg-[var(--background)] text-[var(--foreground)] ${
        inDesktop && !maximized ? "ring-1 ring-inset ring-black/10 dark:ring-white/12" : ""
      }`}
    >
      {/* Left Sidebar Rail with 3 Workflow Modules & WebGL2 GlassLens */}
      <aside className="lg-sidebar-rail flex h-full min-h-0 flex-col">
        {/* Seamless Brand Strip (Drag-able in Desktop Window) */}
        <div
          className="flex h-[64px] shrink-0 select-none items-center gap-3 border-b border-[var(--border)] px-4"
          onMouseDown={handleTitleBarMouseDown}
          onDoubleClick={handleTitleBarDoubleClick}
        >
          <img
            src="./app-icon.svg"
            alt="spss-agent"
            className="size-9 shrink-0 rounded-xl shadow-[0_4px_14px_rgba(10,108,255,0.22)]"
          />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="text-[17px] font-bold tracking-tight text-[var(--foreground)]">
                spss-agent
              </span>
              <span className="rounded-md bg-[var(--brand-soft)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--brand)]">
                v0.3
              </span>
            </div>
            <div className="truncate text-[11.5px] text-[var(--muted-foreground)]">
              教育心理学实证分析工作台
            </div>
          </div>
        </div>

        {/* Grouped 3-Module Navigation + Live GlassLens Refraction */}
        <nav
          className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3.5 py-4"
          aria-label="实证分析步骤导航"
        >
          <div
            role="radiogroup"
            aria-label="实证分析步骤导航"
            data-glass-host=""
            className="relative isolate flex flex-col gap-5"
          >
            <GlassLens value={String(step)} />

            {STEP_MODULES.map((mod) => (
              <div key={mod.key} className="flex flex-col gap-1.5">
                <div className="lg-module-label">
                  <span className="size-1.5 rounded-full bg-[var(--brand)] opacity-75" />
                  <span>{mod.label}</span>
                </div>

                {mod.stepIndices.map((idx) => {
                  const s = STEPS[idx];
                  const Icon = s.icon;
                  const st = getStepStatus(idx);
                  const unlocked = isStepUnlocked(idx);
                  const isStale = state.stale_steps.includes(idx + 1);
                  const isActive = idx === step;

                  return (
                    <button
                      key={s.num}
                      type="button"
                      role="radio"
                      aria-checked={isActive}
                      disabled={!unlocked && !isStale && !isActive}
                      title={!unlocked && !isStale ? `请先完成第 ${idx} 步` : `${s.num}. ${s.title}`}
                      className={`lg-step-card ${isStale && !isActive ? "stale" : ""} ${
                        !unlocked && !isStale && !isActive ? "locked" : ""
                      }`}
                      onClick={() => {
                        if (unlocked) setStep(idx);
                      }}
                    >
                      {isActive && (
                        <span
                          data-glass-highlight=""
                          className="pointer-events-none absolute inset-0 rounded-2xl bg-white shadow-[0_2px_14px_rgba(10,108,255,0.12)] ring-1 ring-[#0a6cff]/25 dark:bg-[#1d2028] dark:ring-[#3291ff]/35 [[data-glass-moving]_&]:opacity-0"
                        />
                      )}

                      <span className="relative z-20 flex w-full items-center gap-3">
                        <span
                          className={`flex size-9 shrink-0 items-center justify-center rounded-xl transition-colors ${
                            isActive
                              ? "bg-[var(--brand-soft)] text-[var(--brand)]"
                              : stepDone[idx]
                              ? "bg-[var(--success-bg)] text-[var(--success)]"
                              : "bg-[var(--surface)] text-[var(--muted-foreground)] border border-[var(--border)]"
                          }`}
                        >
                          <Icon className="size-4" />
                        </span>

                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5 text-[13.5px] font-semibold leading-tight">
                            <span className="text-[11px] font-bold opacity-60 tabular-nums">{s.num}</span>
                            <span className="truncate">{s.title}</span>
                          </span>
                          <span className="mt-0.5 block truncate text-[11px] font-normal text-[var(--muted-foreground)]">
                            {s.shortDesc}
                          </span>
                        </span>

                        <span className="shrink-0 pr-0.5">
                          {isStale && !isActive ? (
                            <span className="nav-stale-badge">需更新</span>
                          ) : st === "completed" && stepDone[idx] ? (
                            <CheckCircle2 className="size-4 text-[var(--success)]" />
                          ) : st === "locked" ? (
                            <Lock className="size-3.5 opacity-60" />
                          ) : isActive ? (
                            <ChevronRight className="size-4 text-[var(--brand)]" />
                          ) : null}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </nav>

        {/* Bottom Session Overview Card + Settings Trigger */}
        <div className="flex shrink-0 flex-col gap-3 border-t border-[var(--border)] p-3.5">
          <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] px-4 py-3.5">
            <div className="flex items-center justify-between text-[12px]">
              <span className="font-semibold text-[var(--foreground)]">研究流程进度</span>
              <span
                className={`font-semibold tabular-nums ${
                  completedCount === 0
                    ? "text-[var(--muted-foreground)]"
                    : completedCount === STEPS.length
                    ? "text-[var(--success)]"
                    : "text-[var(--brand)]"
                }`}
              >
                {completedCount} / {STEPS.length} 步
              </span>
            </div>
            <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--neutral-bg)]">
              <div
                className="h-full rounded-full bg-[var(--brand)] transition-[width] duration-300 ease-out"
                style={{ width: `${progressPct}%` }}
              />
            </div>
            <div className="mt-2.5 flex items-center justify-between gap-2 text-[11.5px] text-[var(--muted-foreground)]">
              <span className="truncate">
                {state.dataset
                  ? `${state.dataset.file_name} (${state.cleaning_summary?.valid_rows ?? state.dataset.preview.total_rows} 份)`
                  : "尚未导入问卷数据"}
              </span>
              <span
                className="inline-flex shrink-0 items-center gap-1"
                title={settings?.spss_available ? settings.spss_executable_path : "未连接本机 SPSS"}
              >
                <span className={`dsh-status-dot ${settings?.spss_available ? "ok" : "bad"}`} />
                <span>SPSS</span>
              </span>
            </div>
          </div>

          <GlassButton
            size="sm"
            material="tinted"
            icon={<Settings />}
            iconPosition="start"
            className="w-full justify-center bg-neutral-900 text-white dark:bg-white dark:text-neutral-950"
            onClick={() => openSettings("llm")}
          >
            环境与 AI 模型设置
          </GlassButton>
        </div>
      </aside>

      {/* Main Column */}
      <div className="lg-ambient-bg flex h-full min-h-0 min-w-0 flex-col overflow-hidden">
        {/* Unified Frameless Top Bar (Replaces Native Windows Bar) */}
        <header
          className="flex h-[64px] shrink-0 select-none items-center justify-between gap-4 border-b border-[var(--border)] bg-[var(--surface)]/80 px-6 backdrop-blur-md"
          onMouseDown={handleTitleBarMouseDown}
          onDoubleClick={handleTitleBarDoubleClick}
        >
          <div className="min-w-0">
            <h1 className="m-0 truncate text-[16.5px] font-bold tracking-tight text-[var(--foreground)]">
              {STEPS[step].idx + 1}. {STEPS[step].title}
            </h1>
            <p className="m-0 mt-0.5 truncate text-[12px] text-[var(--muted-foreground)]">
              {STEPS[step].desc}
            </p>
          </div>

          <div data-no-drag="" className="flex shrink-0 items-center gap-3">
            <GlassButtonGroup
              size="sm"
              material="tinted"
              aria-label="全局工具栏"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
            >
              <GlassButtonGroupItem onClick={handleOpenWorkspace}>
                <FolderOpen className="size-4" />
                <span>打开输出目录</span>
              </GlassButtonGroupItem>
              <GlassButtonGroupItem onClick={() => handleResetSession(false)}>
                <RotateCcw className="size-4" />
                <span>新建 / 重置</span>
              </GlassButtonGroupItem>
              <GlassButtonGroupSeparator />
              <GlassButtonGroupItem
                aria-label="切换浅色或深色主题"
                reveal={theme === "dark" ? "浅色" : "深色"}
                onClick={toggleTheme}
              >
                {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
              </GlassButtonGroupItem>
            </GlassButtonGroup>

            {inDesktop && (
              <>
                <span className="h-5 w-px bg-[var(--border)]" />
                <div className="flex items-center gap-0.5" aria-label="窗口控制">
                  <button
                    type="button"
                    aria-label="最小化"
                    title="最小化"
                    className="lg-win-btn"
                    onClick={() => void minimizeWindow()}
                  >
                    <Minus className="size-4" />
                  </button>
                  <button
                    type="button"
                    aria-label={maximized ? "还原窗口" : "最大化"}
                    title={maximized ? "还原" : "最大化"}
                    className="lg-win-btn"
                    onClick={() => void toggleMaximizeWindow().then(setMaximized)}
                  >
                    {maximized ? <Copy className="size-3.5" /> : <Square className="size-3.5" />}
                  </button>
                  <button
                    type="button"
                    aria-label="关闭应用"
                    title="关闭"
                    className="lg-win-btn lg-win-btn-close"
                    onClick={() => void closeWindow()}
                  >
                    <X className="size-4" />
                  </button>
                </div>
              </>
            )}
          </div>
        </header>

        {state.is_demo_mode && (
          <div className="flex shrink-0 items-center justify-between gap-4 border-b border-[var(--warning-border)] bg-[var(--warning-bg)] px-6 py-2 text-[12.5px] font-medium text-[var(--warning)]">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex shrink-0 items-center rounded-full bg-amber-600 px-2.5 py-0.5 text-[11.5px] font-semibold text-white">
                演示模式
              </span>
              <AlertTriangle className="size-4 shrink-0" />
              <span>当前为演示数据模式（仅供功能体验，请勿直接用于论文汇报）</span>
            </div>
            <GlassButton
              size="sm"
              material="tinted"
              className="shrink-0 bg-white text-amber-900 dark:bg-neutral-800 dark:text-amber-200"
              onClick={() => handleResetSession(true)}
            >
              退出示例并重置
            </GlassButton>
          </div>
        )}

        <main className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-6 py-5">
          {/* 5 个步骤全部保活挂载，切换步骤绝不丢失未提交草稿 */}
          <div className={`step-panel ${step === 0 ? "" : "hidden"}`}>
            <Step1Import state={state} onStateChange={handleStateUpdate} notify={notify} />
          </div>
          <div className={`step-panel ${step === 1 ? "" : "hidden"}`}>
            <Step2CleanDiag
              state={state}
              onStateChange={handleStateUpdate}
              onPrimaryActionChange={reporters[1]}
              notify={notify}
            />
          </div>
          <div className={`step-panel ${step === 2 ? "" : "hidden"}`}>
            <Step3Analysis
              state={state}
              onStateChange={handleStateUpdate}
              onPrimaryActionChange={reporters[2]}
              notify={notify}
            />
          </div>
          <div className={`step-panel ${step === 3 ? "" : "hidden"}`}>
            <Step4Execute
              state={state}
              settings={settings}
              onStateChange={handleStateUpdate}
              onOpenSettings={() => openSettings("spss")}
              onPrimaryActionChange={reporters[3]}
              notify={notify}
            />
          </div>
          <div className={`step-panel ${step === 4 ? "" : "hidden"}`}>
            <Step5Export
              state={state}
              onStateChange={handleStateUpdate}
              onPrimaryActionChange={reporters[4]}
              notify={notify}
            />
          </div>
        </main>

        {/* Uniform 32px (sm) Footer Navigation Row */}
        <footer className="flex h-14 shrink-0 items-center justify-between gap-4 border-t border-[var(--border)] bg-[var(--surface)]/85 px-6 backdrop-blur-md">
          <GlassButton
            size="sm"
            material="tinted"
            className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
            disabled={step === 0}
            icon={<ChevronLeft />}
            iconPosition="start"
            onClick={() => setStep((s) => s - 1)}
          >
            上一步
          </GlassButton>

          <div className="flex min-w-0 items-center gap-4">
            <GlassButton
              size="sm"
              material="clear"
              onClick={() => openSettings("llm")}
              title="点击切换或管理自定义模型"
            >
              <span className="inline-flex min-w-0 items-center gap-2">
                <span className={`dsh-status-dot ${activeProvider?.configured ? "ok" : "bad"}`} />
                <span className="max-w-[200px] truncate">
                  {activeProvider
                    ? `${activeProvider.name}: ${llmProviders?.active_model || activeProvider.effective_model}`
                    : "未配置 AI 模型"}
                </span>
              </span>
            </GlassButton>
            <span className="whitespace-nowrap text-[12px] font-medium text-[var(--muted-foreground)] tabular-nums">
              第 {step + 1} / {STEPS.length} 步
            </span>
          </div>

          <div className="flex min-w-0 items-center gap-4">
            {footerHint && (
              <span
                className="max-w-[260px] truncate text-[12px] text-[var(--muted-foreground)]"
                title={footerHint}
              >
                {footerHint}
              </span>
            )}
            {currentAction && (
              <GlassActionButton
                key={currentAction.id}
                aria-label={currentAction.ariaLabel ?? currentAction.label}
                size="sm"
                material="tinted"
                className={
                  currentAction.tone === "success"
                    ? "bg-emerald-600 text-white"
                    : needsAction
                    ? "bg-[#0a6cff] text-white"
                    : "bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                }
                icon={currentAction.icon}
                pendingLabel={currentAction.pendingLabel}
                successLabel={currentAction.successLabel}
                resetAfter={currentAction.resetAfter}
                disabled={currentAction.disabled}
                sweep={
                  currentAction.tone === "success"
                    ? {
                        from: "center",
                        colors: ["#047857", "#10b981", "#6ee7b7", "#d1fae5"],
                      }
                    : undefined
                }
                onAction={currentAction.onAction}
                onActionError={() => {
                  /* 各步骤自行 notify */
                }}
              >
                {currentAction.label}
              </GlassActionButton>
            )}
            {currentAction && !isLastStep && (
              <span className="h-5 w-px shrink-0 bg-[var(--border)]" />
            )}
            {!isLastStep && (
              <GlassButton
                size="sm"
                material="tinted"
                className={
                  canGoNext
                    ? "bg-[#0a6cff] text-white"
                    : "bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                }
                disabled={!canGoNext}
                icon={<ChevronRight />}
                iconPosition="end"
                onClick={() => canGoNext && setStep((s) => s + 1)}
              >
                下一步
              </GlassButton>
            )}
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

      <GlassDialog alert open={resetConfirmOpen} onOpenChange={setResetConfirmOpen}>
        <GlassDialogContent>
          <GlassDialogTitle>新建并重置分析？</GlassDialogTitle>
          <GlassDialogDescription>
            确定要新建分析并清空当前所有已导入数据、清洗与分析结果吗？此操作无法撤销。
          </GlassDialogDescription>
          <GlassDialogFooter>
            <GlassDialogClose variant="quiet">取消</GlassDialogClose>
            <GlassDialogClose
              variant="destructive"
              onClick={() => {
                void executeResetSession();
              }}
            >
              确认重置
            </GlassDialogClose>
          </GlassDialogFooter>
        </GlassDialogContent>
      </GlassDialog>

      <GlassToaster
        side="bottom"
        align="end"
        offset={72}
        gather={false}
        title="系统通知"
        labels={{ less: "收起", clear: "清空" }}
      />
    </div>
  );
};
