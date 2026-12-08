import React, { useRef, useState } from "react";
import { ChevronDown, ChevronRight, FolderOpen, Package, Play, RefreshCw, Settings2, Sparkles, Upload } from "lucide-react";
import { apiClient } from "../api/client";
import { openPathInSystem } from "../api/tauriBridge";
import type { AppSettings, SessionStateSnapshot } from "../api/types";
import type { PrimaryActionReporter } from "../components/stepPrimaryAction";
import { useStepPrimaryAction } from "../components/stepPrimaryAction";
import { GlassButton } from "@/components/liquid-glass";
import {
  GlassDialog,
  GlassDialogClose,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogFooter,
  GlassDialogTitle,
} from "@/components/liquid-glass/glass-dialog";

interface Props {
  state: SessionStateSnapshot;
  settings: AppSettings | null;
  onStateChange: (next: SessionStateSnapshot) => void;
  onOpenSettings: () => void;
  onPrimaryActionChange?: PrimaryActionReporter;
  notify: (msg: string, isErr?: boolean) => void;
}

export const Step4Execute: React.FC<Props> = ({
  state,
  settings,
  onStateChange,
  onOpenSettings,
  onPrimaryActionChange,
  notify,
}) => {
  const xmlRef = useRef<HTMLInputElement>(null);
  const txtRef = useRef<HTMLInputElement>(null);
  const [xmlFile, setXmlFile] = useState<File | null>(null);
  const [txtFile, setTxtFile] = useState<File | null>(null);
  const [showDebugSample, setShowDebugSample] = useState(false);
  const [sampleConfirmOpen, setSampleConfirmOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const handleRunAuto = async () => {
    setBusy(true);
    try {
      const next = await apiClient.runSpssAuto();
      onStateChange(next);
      const ok = Boolean(next.spss_run_result?.success);
      notify(next.spss_run_result?.message || "SPSS 执行完成", !ok);
      if (!ok) {
        throw new Error(next.spss_run_result?.message || "SPSS 执行失败");
      }
    } catch (e: unknown) {
      if (e instanceof Error) {
        notify(e.message, true);
      }
      throw e;
    } finally {
      setBusy(false);
    }
  };

  const handleExportBundle = async () => {
    setBusy(true);
    try {
      const next = await apiClient.exportSpssBundle();
      onStateChange(next);
      notify("① 已导出半自动运行任务包，请点击②打开文件夹并在 SPSS 中运行");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "导出失败", true);
    } finally {
      setBusy(false);
    }
  };

  const handleCheckOutputs = async () => {
    setBusy(true);
    try {
      const next = await apiClient.checkAndParseOutputs();
      onStateChange(next);
      notify("③ 已成功解析本地 SPSS 输出结果！请点击右下角【下一步】导出报告");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "尚未检测到输出文件，请先在 SPSS 中运行分析脚本", true);
    } finally {
      setBusy(false);
    }
  };

  const handleUploadOutputs = async () => {
    if (!xmlFile) {
      notify("请先选择 OMS XML 文件", true);
      return;
    }
    setBusy(true);
    try {
      const next = await apiClient.uploadSpssOutputs(xmlFile, txtFile);
      onStateChange(next);
      notify("SPSS 输出文件解析完成！");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "解析失败", true);
    } finally {
      setBusy(false);
    }
  };

  const executeLoadSample = async () => {
    setBusy(true);
    try {
      const next = await apiClient.loadSampleOutputs();
      onStateChange(next);
      notify("已加载内置样例 SPSS 输出（演示模式），请前往第 5 步查看成果");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "加载失败", true);
    } finally {
      setBusy(false);
    }
  };

  const handleLoadSample = () => {
    if (state.dataset && !state.is_demo_mode) {
      setSampleConfirmOpen(true);
      return;
    }
    void executeLoadSample();
  };

  const runRes = state.spss_run_result;
  const spssAvailable = Boolean(settings?.spss_available);

  useStepPrimaryAction(onPrimaryActionChange, {
    id: "run-spss",
    label: "自动运行本机 SPSS",
    icon: <Play className="size-3.5" />,
    pendingLabel: "SPSS 运行中",
    successLabel: "分析完成",
    resetAfter: 2400,
    tone: "brand",
    disabled: busy || !spssAvailable,
    hint: spssAvailable ? undefined : "未检测到本机 SPSS，可设置路径或使用模式 B",
    run: handleRunAuto,
  });

  return (
    <>
      <div className={`lg-banner ${spssAvailable ? "success" : "warning"} flex flex-wrap items-center justify-between gap-3`}>
        <span className="min-w-0 truncate">
          {spssAvailable
            ? `✅ 已连接本机 SPSS：${settings?.spss_executable_path}`
            : "⚠️ 未检测到本机 SPSS 主程序路径，请先点击右侧设置路径，或使用下方【模式 B】导出任务包手动运行"}
        </span>
        <GlassButton
          size="sm"
          material="tinted"
          className="shrink-0 bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
          icon={<Settings2 />}
          iconPosition="start"
          onClick={onOpenSettings}
        >
          设置 SPSS 路径
        </GlassButton>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {/* 模式 A */}
        <div className="lg-panel flex flex-col justify-between gap-4">
          <div>
            <div className="lg-panel-title">模式 A：一键自动调用本机 SPSS 运行</div>
            <div className="text-[13px] text-[var(--muted-foreground)]">
              {spssAvailable
                ? "后台静默调用本地 IBM SPSS Statistics 执行完整脚本，自动保存原生 .spv 证据并回读全部统计结果。"
                : "未检测到本机 SPSS 可执行文件，当前模式不可用。请先点击上方【设置 SPSS 路径】或直接使用右侧模式 B。"}
            </div>
          </div>
          <div className="text-[12.5px] text-[var(--muted-foreground)]">
            {spssAvailable
              ? "👉 点击右下角【自动运行本机 SPSS】开始执行"
              : "设置好 SPSS 路径后，可在右下角一键运行"}
          </div>
        </div>

        {/* 模式 B：清晰三步流水线 */}
        <div className="lg-panel flex flex-col justify-between gap-3">
          <div>
            <div className="lg-panel-title">模式 B：半自动导出任务包（兼容所有 SPSS 版本）</div>
            <div className="mb-3 text-[12.5px] text-[var(--muted-foreground)]">
              请依次完成以下 3 步（在 SPSS 中打开 <code>analysis.sps</code> → 点击顶部菜单【运行 → 全部】）：
            </div>
            <div className="flex flex-col gap-3">
              <GlassButton
                size="sm"
                material="tinted"
                className={
                  !runRes
                    ? "w-full justify-start bg-[#0a6cff] text-white"
                    : "w-full justify-start bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                }
                icon={<Package />}
                iconPosition="start"
                disabled={busy}
                onClick={handleExportBundle}
              >
                步骤 ①：打包导出运行文件（数据 + .sps 脚本）
              </GlassButton>
              <GlassButton
                size="sm"
                material="tinted"
                className={
                  runRes && !state.parsed_bundle
                    ? "w-full justify-start bg-[#0a6cff] text-white"
                    : "w-full justify-start bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                }
                icon={<FolderOpen />}
                iconPosition="start"
                disabled={!runRes?.run_dir}
                onClick={() => runRes?.run_dir && openPathInSystem(runRes.run_dir).catch((e) => notify(e.message, true))}
              >
                步骤 ②：打开任务文件夹（在 SPSS 中运行脚本）
              </GlassButton>
              <GlassButton
                size="sm"
                material="tinted"
                className={
                  runRes
                    ? "w-full justify-start bg-emerald-600 text-white"
                    : "w-full justify-start bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                }
                icon={<RefreshCw />}
                iconPosition="start"
                disabled={!runRes || busy}
                onClick={handleCheckOutputs}
              >
                步骤 ③：检测输出并自动解析结果
              </GlassButton>
            </div>
          </div>
        </div>
      </div>

      {/* 手动上传已有输出 */}
      <div className="lg-panel">
        <div className="lg-panel-title">手动导入已生成的 SPSS 输出文件</div>
        <div className="mb-4 grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <label className="field-label">OMS XML 文件 (.xml)</label>
            <input ref={xmlRef} type="file" accept=".xml" className="hidden" onChange={(e) => setXmlFile(e.target.files?.[0] ?? null)} />
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
              icon={<Upload />}
              iconPosition="start"
              onClick={() => xmlRef.current?.click()}
            >
              {xmlFile ? xmlFile.name : "选择 OMS XML 文件"}
            </GlassButton>
          </div>
          <div>
            <label className="field-label">PROCESS 文本文件（可选 .txt）</label>
            <input ref={txtRef} type="file" accept=".txt" className="hidden" onChange={(e) => setTxtFile(e.target.files?.[0] ?? null)} />
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
              icon={<Upload />}
              iconPosition="start"
              onClick={() => txtRef.current?.click()}
            >
              {txtFile ? txtFile.name : "选择 PROCESS TXT 文件"}
            </GlassButton>
          </div>
        </div>
        <GlassButton
          size="sm"
          material="tinted"
          className="bg-neutral-900 text-white dark:bg-white dark:text-neutral-950"
          disabled={busy || !xmlFile}
          onClick={handleUploadOutputs}
        >
          解析所选输出文件
        </GlassButton>
      </div>

      {/* 离线调试 / 体验样例收口区 */}
      <div className="lg-panel !py-3 !px-4">
        <button
          type="button"
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border-0 bg-transparent px-1 py-0.5 text-[12.5px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          onClick={() => setShowDebugSample((s) => !s)}
        >
          {showDebugSample ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
          <span>离线调试 / 无 SPSS 时体验样例输出</span>
        </button>
        {(showDebugSample || state.is_demo_mode) && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <span className="text-[12.5px] text-[var(--muted-foreground)]">
              仅用于离线演示第 5 步三线表与路径图效果，请勿与您的真实调研数据混用。
            </span>
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
              icon={<Sparkles />}
              iconPosition="start"
              disabled={busy}
              onClick={handleLoadSample}
            >
              加载内置样例 SPSS 输出
            </GlassButton>
          </div>
        )}
      </div>

      {runRes && (
        <div className="lg-banner info">
          <div><strong>执行状态：</strong>{runRes.message}</div>
          <div className="mt-1 text-[12px] opacity-85">归档目录：{runRes.run_dir}</div>
        </div>
      )}

      {state.parsed_bundle && (
        <div className="lg-banner success">
          ✅ 统计结果已解析就绪：差异检验 {state.parsed_bundle.differences.length} 项 | 相关矩阵{" "}
          {state.parsed_bundle.correlations.length} 项 | 回归模型 {state.parsed_bundle.regressions.length} 层 | 中介效应{" "}
          {state.parsed_bundle.mediations.length} 项。请点击右下角【下一步】预览并导出论文成果！
        </div>
      )}

      <GlassDialog alert open={sampleConfirmOpen} onOpenChange={setSampleConfirmOpen}>
        <GlassDialogContent>
          <GlassDialogTitle>覆盖当前真实数据集结果？</GlassDialogTitle>
          <GlassDialogDescription>
            加载内置样例输出将覆盖当前真实数据集的分析结果，并切换为演示数据模式。确定继续吗？
          </GlassDialogDescription>
          <GlassDialogFooter>
            <GlassDialogClose variant="quiet">取消</GlassDialogClose>
            <GlassDialogClose
              variant="destructive"
              onClick={() => {
                void executeLoadSample();
              }}
            >
              确认加载样例
            </GlassDialogClose>
          </GlassDialogFooter>
        </GlassDialogContent>
      </GlassDialog>
    </>
  );
};
