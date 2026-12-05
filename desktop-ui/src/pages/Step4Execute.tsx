import React, { useRef, useState } from "react";
import { ChevronDown, ChevronRight, FolderOpen, Package, Play, RefreshCw, Sparkles, Upload } from "lucide-react";
import { apiClient } from "../api/client";
import { openPathInSystem } from "../api/tauriBridge";
import type { AppSettings, SessionStateSnapshot } from "../api/types";

interface Props {
  state: SessionStateSnapshot;
  settings: AppSettings | null;
  onStateChange: (next: SessionStateSnapshot) => void;
  onOpenSettings: () => void;
  notify: (msg: string, isErr?: boolean) => void;
}

export const Step4Execute: React.FC<Props> = ({
  state,
  settings,
  onStateChange,
  onOpenSettings,
  notify,
}) => {
  const xmlRef = useRef<HTMLInputElement>(null);
  const txtRef = useRef<HTMLInputElement>(null);
  const [xmlFile, setXmlFile] = useState<File | null>(null);
  const [txtFile, setTxtFile] = useState<File | null>(null);
  const [showDebugSample, setShowDebugSample] = useState(false);
  const [busy, setBusy] = useState(false);

  const handleRunAuto = async () => {
    setBusy(true);
    try {
      const next = await apiClient.runSpssAuto();
      onStateChange(next);
      notify(next.spss_run_result?.message || "SPSS 执行完成", !next.spss_run_result?.success);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "自动执行失败", true);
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

  const handleLoadSample = async () => {
    if (state.dataset && !state.is_demo_mode) {
      const ok = window.confirm("加载内置样例输出将覆盖当前真实数据集的分析结果，并切换为演示数据模式。确定继续吗？");
      if (!ok) return;
    }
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

  const runRes = state.spss_run_result;
  const spssAvailable = Boolean(settings?.spss_available);

  return (
    <>
      <div className={`banner ${spssAvailable ? "success" : "warning"}`} style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <span>
          {spssAvailable
            ? `✅ 已连接本机 SPSS：${settings?.spss_executable_path}`
            : "⚠️ 未检测到本机 SPSS 主程序路径，请先点击右侧设置路径，或使用下方【模式 B】导出任务包手动运行"}
        </span>
        <button className="btn" onClick={onOpenSettings}>⚙️ 设置 SPSS 路径</button>
      </div>

      <div className="grid-2">
        {/* 模式 A */}
        <div className="card" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 12 }}>
          <div>
            <div className="card-title">模式 A：一键自动调用本机 SPSS 运行</div>
            <div style={{ fontSize: 13, color: "var(--muted)" }}>
              {spssAvailable
                ? "后台静默调用本地 IBM SPSS Statistics 执行完整脚本，自动保存原生 .spv 证据并回读全部统计结果。"
                : "未检测到本机 SPSS 可执行文件，当前模式不可用。请先点击上方【设置 SPSS 路径】或直接使用右侧模式 B。"}
            </div>
          </div>
          <button className="btn btn-primary" onClick={handleRunAuto} disabled={busy || !spssAvailable}>
            <Play size={14} /> {busy ? "执行中..." : "自动运行本机 SPSS"}
          </button>
        </div>

        {/* 模式 B：清晰三步流水线 */}
        <div className="card" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 10 }}>
          <div>
            <div className="card-title">模式 B：半自动导出任务包（兼容所有 SPSS 版本）</div>
            <div style={{ fontSize: 12.5, color: "var(--muted)", marginBottom: 10 }}>
              请依次完成以下 3 步（在 SPSS 中打开 <code>analysis.sps</code> → 点击顶部菜单【运行 → 全部】）：
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <button className={`btn ${!runRes ? "btn-primary" : ""}`} onClick={handleExportBundle} disabled={busy}>
                <Package size={14} /> 步骤 ①：打包导出运行文件（数据 + .sps 脚本）
              </button>
              <button
                className={`btn ${runRes && !state.parsed_bundle ? "btn-primary" : ""}`}
                disabled={!runRes?.run_dir}
                onClick={() => runRes?.run_dir && openPathInSystem(runRes.run_dir).catch((e) => notify(e.message, true))}
              >
                <FolderOpen size={14} /> 步骤 ②：打开任务文件夹（在 SPSS 中运行脚本）
              </button>
              <button
                className={`btn ${runRes ? "btn-success" : ""}`}
                disabled={!runRes || busy}
                onClick={handleCheckOutputs}
              >
                <RefreshCw size={14} /> 步骤 ③：检测输出并自动解析结果
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* 手动上传已有输出 */}
      <div className="card">
        <div className="card-title">手动导入已生成的 SPSS 输出文件</div>
        <div className="grid-2" style={{ marginBottom: 12 }}>
          <div>
            <label className="field-label">OMS XML 文件 (.xml)</label>
            <input ref={xmlRef} type="file" accept=".xml" style={{ display: "none" }} onChange={(e) => setXmlFile(e.target.files?.[0] ?? null)} />
            <button className="btn" onClick={() => xmlRef.current?.click()}>
              <Upload size={14} /> {xmlFile ? xmlFile.name : "选择 OMS XML 文件"}
            </button>
          </div>
          <div>
            <label className="field-label">PROCESS 文本文件（可选 .txt）</label>
            <input ref={txtRef} type="file" accept=".txt" style={{ display: "none" }} onChange={(e) => setTxtFile(e.target.files?.[0] ?? null)} />
            <button className="btn" onClick={() => txtRef.current?.click()}>
              <Upload size={14} /> {txtFile ? txtFile.name : "选择 PROCESS TXT 文件"}
            </button>
          </div>
        </div>
        <button className="btn" onClick={handleUploadOutputs} disabled={busy || !xmlFile}>
          解析所选输出文件
        </button>
      </div>

      {/* 离线调试 / 体验样例收口区（默认折叠，防止真假数据混淆） */}
      <div className="card" style={{ padding: "10px 16px" }}>
        <button
          className="btn btn-ghost"
          style={{ padding: "2px 4px", fontSize: 12.5 }}
          onClick={() => setShowDebugSample((s) => !s)}
        >
          {showDebugSample ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          <span>离线调试 / 无 SPSS 时体验样例输出</span>
        </button>
        {(showDebugSample || state.is_demo_mode) && (
          <div style={{ marginTop: 10, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
            <span style={{ fontSize: 12.5, color: "var(--muted)" }}>
              仅用于离线演示第 5 步三线表与路径图效果，请勿与您的真实调研数据混用。
            </span>
            <button className="btn" onClick={handleLoadSample} disabled={busy}>
              <Sparkles size={14} /> 加载内置样例 SPSS 输出
            </button>
          </div>
        )}
      </div>

      {runRes && (
        <div className="banner info">
          <div><strong>执行状态：</strong>{runRes.message}</div>
          <div style={{ fontSize: 12, marginTop: 4 }}>归档目录：{runRes.run_dir}</div>
        </div>
      )}

      {state.parsed_bundle && (
        <div className="banner success">
          ✅ 统计结果已解析就绪：差异检验 {state.parsed_bundle.differences.length} 项 | 相关矩阵{" "}
          {state.parsed_bundle.correlations.length} 项 | 回归模型 {state.parsed_bundle.regressions.length} 层 | 中介效应{" "}
          {state.parsed_bundle.mediations.length} 项。请点击右下角【下一步】预览并导出论文成果！
        </div>
      )}
    </>
  );
};
