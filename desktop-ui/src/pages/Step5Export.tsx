import React, { useEffect, useState } from "react";
import { Copy, Download, FileText, FolderOpen, Sparkles, X } from "lucide-react";
import { apiClient } from "../api/client";
import { openPathInSystem } from "../api/tauriBridge";
import type { SessionStateSnapshot } from "../api/types";
import { ChartStudio } from "../components/ChartStudio";
import { formatSigStars, formatVarChineseOnly } from "../utils/varLabel";
import type { PrimaryActionReporter } from "../components/stepPrimaryAction";
import { useStepPrimaryAction } from "../components/stepPrimaryAction";
import { GlassButton } from "@/components/liquid-glass/glass-button";
import {
  GlassButtonGroup,
  GlassButtonGroupItem,
  GlassButtonGroupSeparator,
} from "@/components/liquid-glass/glass-button-group";
import { GlassTabs } from "@/components/liquid-glass/glass-tabs";
import { GlassInput } from "@/components/liquid-glass/glass-input";

interface Props {
  state: SessionStateSnapshot;
  onStateChange: (next: SessionStateSnapshot) => void;
  onPrimaryActionChange?: PrimaryActionReporter;
  notify: (msg: string, isErr?: boolean) => void;
}

const EXPORT_DIR_STORAGE_KEY = "spss_agent_export_dir";

function normalizeDir(p?: string | null): string {
  return (p || "").trim().replace(/[\\/]+$/, "").toLowerCase();
}

export const Step5Export: React.FC<Props> = ({
  state,
  onStateChange,
  onPrimaryActionChange,
  notify,
}) => {
  const [tab, setTab] = useState<"tables" | "plot" | "ai">("tables");
  const [medIdx, setMedIdx] = useState(0);
  const [busy, setBusy] = useState(false);
  const [customExportDir, setCustomExportDir] = useState<string>(() => {
    try {
      return window.localStorage.getItem(EXPORT_DIR_STORAGE_KEY) || "";
    } catch {
      return "";
    }
  });

  useEffect(() => {
    try {
      const val = customExportDir.trim();
      if (val) {
        window.localStorage.setItem(EXPORT_DIR_STORAGE_KEY, val);
      } else {
        window.localStorage.removeItem(EXPORT_DIR_STORAGE_KEY);
      }
    } catch {
      // ignore storage failure
    }
  }, [customExportDir]);

  const bundle = state.parsed_bundle;
  const mappings = state.dataset?.mappings ?? [];
  const dimensions = state.dimensions;
  const meds = bundle?.mediations ?? [];
  const med = meds[medIdx] ?? meds[0];

  const zhName = (v: string) => formatVarChineseOnly(v, mappings, dimensions);

  useEffect(() => {
    if (medIdx >= meds.length && meds.length > 0) {
      setMedIdx(0);
    }
  }, [meds.length]);

  const resolveOrPickExportDir = async (): Promise<string | null> => {
    const curDir = customExportDir.trim();
    if (curDir) return curDir;
    const picked = await apiClient.pickFolder({
      title: "请选择论文成果保存文件夹",
      initial_dir: state.last_export_dir || undefined,
    });
    if (picked.cancelled || !picked.path) {
      return null;
    }
    setCustomExportDir(picked.path);
    return picked.path;
  };

  const handleExportAll = async () => {
    setBusy(true);
    try {
      const target = await resolveOrPickExportDir();
      if (!target) {
        notify("已取消导出，未选定保存路径");
        throw new Error("CANCELLED");
      }
      const next = await apiClient.exportAll(target);
      onStateChange(next);
      notify(`全套论文成果已保存至：${next.last_export_dir}`);
    } catch (e: unknown) {
      if (!(e instanceof Error && e.message === "CANCELLED")) {
        notify(e instanceof Error ? e.message : "导出失败", true);
      }
      throw e;
    } finally {
      setBusy(false);
    }
  };

  useStepPrimaryAction(
    onPrimaryActionChange,
    bundle
      ? {
          id: "export-all",
          label: "一键导出全套成果",
          ariaLabel: "一键生成并保存全套成果 (.docx + .png + .zip)",
          icon: <Download className="size-3.5" />,
          pendingLabel: "打包导出中",
          successLabel: "已保存成果",
          resetAfter: 2600,
          tone: "success",
          disabled: busy,
          run: handleExportAll,
        }
      : null
  );

  if (!bundle) {
    return (
      <div className="lg-banner neutral">
        尚未解析任何统计结果，请先在第 4 步运行 SPSS 或加载分析结果。
      </div>
    );
  }

  const bannerClass = !med
    ? "info"
    : med.conclusion === "PARTIAL_MEDIATION"
    ? "success"
    : med.conclusion === "FULL_MEDIATION"
    ? "info"
    : med.conclusion === "SUPPRESSION_EFFECT"
    ? "warning"
    : "neutral";

  const handlePickExportDir = async () => {
    try {
      const res = await apiClient.pickFolder({
        title: "选择论文成果保存文件夹",
        initial_dir: customExportDir.trim() || state.last_export_dir || undefined,
      });
      if (!res.cancelled && res.path) {
        setCustomExportDir(res.path);
        notify(`已选定保存目录：${res.path}`);
      }
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "打开文件夹选择框失败", true);
    }
  };

  const handleOpenArtifact = async (kind: "docx" | "png" | "zip") => {
    let cur = state;
    const wantedDir = customExportDir.trim();
    const dirChanged =
      Boolean(wantedDir) && normalizeDir(cur.last_export_dir) !== normalizeDir(wantedDir);

    if (!cur.export_artifacts[kind] || dirChanged) {
      setBusy(true);
      try {
        const target = await resolveOrPickExportDir();
        if (!target) {
          notify("已取消操作，未选定保存路径");
          return;
        }
        cur = await apiClient.exportAll(target);
        onStateChange(cur);
      } catch (e: unknown) {
        notify(e instanceof Error ? e.message : "生成文件失败", true);
        return;
      } finally {
        setBusy(false);
      }
    }
    const targetPath = cur.export_artifacts[kind] || cur.last_export_dir;
    if (!targetPath) return;
    try {
      await openPathInSystem(targetPath);
      notify(`已在本地打开：${targetPath}`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "打开文件失败", true);
    }
  };

  const handleAiInterpret = async () => {
    setBusy(true);
    try {
      const next = await apiClient.aiInterpret();
      onStateChange(next);
      notify("已生成双视角论文解读与数值核验报告");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "生成解读失败", true);
    } finally {
      setBusy(false);
    }
  };

  const copyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      notify(`已复制${label}到剪贴板`);
    } catch {
      notify("复制失败，请手动选中复制", true);
    }
  };

  return (
    <>
      {med ? (
        <div className={`lg-banner ${bannerClass}`}>
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="text-[15px] font-bold">
              中介效应判定结论：{med.conclusion_label_zh || med.conclusion}（{zhName(med.x)} →{" "}
              {med.mediators.map(zhName).join(" / ")} → {zhName(med.y)}）
            </div>
            {meds.length > 1 && (
              <select
                className="lg-select !w-auto min-w-[220px]"
                value={medIdx}
                onChange={(e) => setMedIdx(Number(e.target.value))}
              >
                {meds.map((m, i) => (
                  <option key={i} value={i}>
                    模型 {i + 1}: {zhName(m.x)} → {zhName(m.y)}
                  </option>
                ))}
              </select>
            )}
          </div>
          <div className="mt-1.5 text-[13px]">
            总效应 c = {med.c.toFixed(4)} | 直接效应 c' = {med.c_prime.toFixed(4)} | 间接效应 ab ={" "}
            {med.indirect_effect.toFixed(4)} | 95% BootCI [{med.boot_llci.toFixed(4)}, {med.boot_ulci.toFixed(4)}]
            {med.effect_ratio_pct != null && ` | 中介效应占比 = ${med.effect_ratio_pct.toFixed(2)}%`}
            {med.suppression_ratio_pct != null && ` | |ab/c'| = ${med.suppression_ratio_pct.toFixed(2)}%`}
          </div>
          {med.warning_note && <div className="mt-1.5 text-[12.5px]">⚠️ {med.warning_note}</div>}
        </div>
      ) : (
        <div className="lg-banner info">
          {state.engine_mode === "native"
            ? `⚡ 内置确定性统计引擎计算就绪${state.compute_elapsed_ms != null ? `（耗时 ${state.compute_elapsed_ms.toFixed(1)} ms，与 SPSS 27 口径对齐）` : ""}，可在下方预览核心指标与矢量图表并导出 Word 三线表。`
            : "✅ SPSS 原生统计表已解析就绪，可在下方预览核心指标并导出 Word 三线表。"}
        </div>
      )}

      <div className="lg-panel flex flex-col gap-3.5">
        <div className="overflow-x-auto pb-0.5">
          <GlassTabs
            size="sm"
            aria-label="成果预览视图"
            value={tab}
            onValueChange={setTab}
            options={[
              { value: "tables", label: "📋 论文三线表数据预览" },
              { value: "plot", label: `📊 统计图表与路径图 (${(state.charts?.length ?? 0) + meds.length})` },
              { value: "ai", label: "📝 AI 双视角论文解读" },
            ]}
          />
        </div>

        {tab === "tables" && (
          <div className="flex flex-col gap-3.5">
            {bundle.descriptives && bundle.descriptives.frequencies.length > 0 && (
              <div>
                <div className="field-label">样本基本情况（人口学频数分布）</div>
                <div className="lg-table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>变量</th>
                        <th>类别</th>
                        <th>人数 (N)</th>
                        <th>百分比 (%)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {bundle.descriptives.frequencies.flatMap((ft) =>
                        ft.rows.map((fr, idx) => (
                          <tr key={`${ft.variable}-${fr.category}-${idx}`}>
                            <td>{idx === 0 ? zhName(ft.variable) : ""}</td>
                            <td>{fr.category}</td>
                            <td>{fr.count}</td>
                            <td>{fr.percent.toFixed(2)}%</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {bundle.correlations.map((cm, cIdx) => {
              const cellMap = new Map(
                cm.cells.map((c) => [`${c.var_x}__${c.var_y}`, c])
              );
              return (
                <div key={`corr-${cIdx}`}>
                  <div className="field-label">核心变量相关矩阵（{cm.method.toUpperCase()}，下三角）</div>
                  <div className="lg-table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>变量</th>
                          {cm.variables.map((_, i) => <th key={i}>{i + 1}</th>)}
                        </tr>
                      </thead>
                      <tbody>
                        {cm.variables.map((vx, i) => (
                          <tr key={vx}>
                            <td><strong>{i + 1}. {zhName(vx)}</strong></td>
                            {cm.variables.map((vy, j) => {
                              if (j > i) return <td key={vy} />;
                              if (j === i) return <td key={vy}>1</td>;
                              const cell = cellMap.get(`${vx}__${vy}`) || cellMap.get(`${vy}__${vx}`);
                              return (
                                <td key={vy}>
                                  {cell ? `${cell.r.toFixed(3)}${formatSigStars(cell.p_value)}` : "-"}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              );
            })}

            <div>
              <div className="field-label">描述统计、差异检验、回归与中介综合结果</div>
              <div className="lg-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>分析模块</th>
                      <th>变量/模型</th>
                      <th>主要统计量</th>
                      <th>p 值 / 95% CI</th>
                      <th>结论/效应量</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bundle.descriptives?.descriptives.map((d) => (
                      <tr key={`desc-${d.variable}`}>
                        <td>描述统计</td>
                        <td>{zhName(d.variable)}</td>
                        <td>M={d.mean.toFixed(3)}, SD={d.sd.toFixed(3)}</td>
                        <td>N={d.n}</td>
                        <td>[{d.min_val}, {d.max_val}]</td>
                      </tr>
                    ))}
                    {bundle.differences.map((d, i) => (
                      <tr key={`diff-${i}`}>
                        <td>差异检验 ({d.test_type})</td>
                        <td>{zhName(d.dependent_var)}</td>
                        <td>{d.statistic_name} = {d.statistic.toFixed(3)}{formatSigStars(d.p_value)}</td>
                        <td>p = {d.p_value.toFixed(4)}</td>
                        <td>{d.effect_size != null ? `${d.effect_size_name} = ${d.effect_size.toFixed(3)}` : "-"}</td>
                      </tr>
                    ))}
                    {bundle.regressions.map((r) => (
                      <tr key={`reg-${r.model_index}`}>
                        <td>分层回归</td>
                        <td>模型 {r.model_index} ({zhName(r.dependent_var)})</td>
                        <td>R² = {r.r_squared.toFixed(3)}</td>
                        <td>{r.f_value != null ? `F = ${r.f_value.toFixed(3)}` : "-"}</td>
                        <td>{r.delta_r_squared != null ? `ΔR² = ${r.delta_r_squared.toFixed(3)}` : "-"}</td>
                      </tr>
                    ))}
                    {meds.map((m, i) => (
                      <tr key={`med-${i}`}>
                        <td>中介效应</td>
                        <td>{zhName(m.x)} → {m.mediators.map(zhName).join("/")} → {zhName(m.y)}</td>
                        <td>ab = {m.indirect_effect.toFixed(4)}</td>
                        <td>[{m.boot_llci.toFixed(4)}, {m.boot_ulci.toFixed(4)}]</td>
                        <td><strong>{m.conclusion_label_zh || m.conclusion}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {tab === "plot" && (
          <ChartStudio state={state} onStateChange={onStateChange} notify={notify} />
        )}

        {tab === "ai" && (
          <div className="flex flex-col gap-3">
            <div>
              <GlassButton
                size="sm"
                material="tinted"
                className="bg-[#0a6cff] text-white"
                icon={<Sparkles />}
                iconPosition="start"
                disabled={busy}
                onClick={handleAiInterpret}
              >
                {busy ? "生成中..." : "生成论文第四章学术描述 + 通俗结论"}
              </GlassButton>
            </div>
            {state.interpretation && (
              <>
                <div className={`lg-banner ${state.interpretation_unmatched.length === 0 ? "success" : "warning"}`}>
                  {state.interpretation_unmatched.length === 0
                    ? "✅ 数值一致性核验通过：文中全部统计数值均严格源自 SPSS 确定性结果。"
                    : `⚠️ 以下小数未在原始 JSON 中精确匹配：${state.interpretation_unmatched.join(", ")}`}
                </div>
                <div className="lg-panel-subtle flex flex-col gap-3">
                  <div>
                    <div className="mb-1.5 flex items-center justify-between">
                      <strong>论文第四章学术描述：</strong>
                      <GlassButton
                        size="sm"
                        material="tinted"
                        className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                        icon={<Copy />}
                        iconPosition="start"
                        onClick={() => copyText(state.interpretation!.academic_text, "论文学术描述")}
                      >
                        一键复制
                      </GlassButton>
                    </div>
                    <p className="m-0 whitespace-pre-wrap text-[13.5px]">{state.interpretation.academic_text}</p>
                  </div>

                  <div className="border-t border-[var(--border)] pt-3">
                    <div className="mb-1.5 flex items-center justify-between">
                      <strong>研究者通俗结论速览：</strong>
                      <GlassButton
                        size="sm"
                        material="tinted"
                        className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                        icon={<Copy />}
                        iconPosition="start"
                        onClick={() => copyText(state.interpretation!.plain_summary, "通俗结论速览")}
                      >
                        一键复制
                      </GlassButton>
                    </div>
                    <p className="m-0 whitespace-pre-wrap text-[13.5px]">{state.interpretation.plain_summary}</p>
                  </div>
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {/* 桌面端友好导出栏 */}
      <div className="lg-panel flex flex-col gap-3.5">
        <div className="flex flex-col gap-2">
          <label className="field-label !mb-0">
            成果导出保存路径（自定义文件夹）
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <GlassInput
              size="sm"
              className="min-w-[260px] flex-1"
              clearLabel="清空路径"
              value={customExportDir}
              onValueChange={setCustomExportDir}
              placeholder="点击右侧选择保存文件夹（若留空，点击导出时会自动弹出文件夹选择框）"
            />
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
              icon={<FolderOpen />}
              iconPosition="start"
              disabled={busy}
              onClick={handlePickExportDir}
            >
              选择文件夹...
            </GlassButton>
            {customExportDir.trim() && (
              <GlassButton
                size="sm"
                material="clear"
                icon={<X />}
                iconPosition="start"
                disabled={busy}
                onClick={() => setCustomExportDir("")}
              >
                清除
              </GlassButton>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border)] pt-3.5">
          <GlassButtonGroup
            size="sm"
            material="tinted"
            aria-label="快捷打开成果"
            className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
          >
            <GlassButtonGroupItem disabled={busy} onClick={() => void handleOpenArtifact("docx")}>
              <FileText className="size-3.5" />
              <span>打开 Word 三线表报告</span>
            </GlassButtonGroupItem>
            {(med || (state.charts ?? []).some((c) => c.included_in_export)) && (
              <>
                <GlassButtonGroupSeparator />
                <GlassButtonGroupItem disabled={busy} onClick={() => void handleOpenArtifact("png")}>
                  <Download className="size-3.5" />
                  <span>{med ? "打开 300 DPI 路径图" : "打开 300 DPI 统计图"}</span>
                </GlassButtonGroupItem>
              </>
            )}
            {state.last_export_dir && (
              <>
                <GlassButtonGroupSeparator />
                <GlassButtonGroupItem
                  onClick={() => openPathInSystem(state.last_export_dir!).catch((e) => notify(e.message, true))}
                >
                  <FolderOpen className="size-3.5" />
                  <span>打开所在文件夹</span>
                </GlassButtonGroupItem>
              </>
            )}
          </GlassButtonGroup>

          <span className="text-[12px] text-[var(--muted-foreground)]">
            点击右下角【一键导出全套成果】保存 .docx / .png / .svg / .zip
          </span>
        </div>

        {state.last_export_dir && (
          <div className="text-[12.5px] text-[var(--muted-foreground)]">
            最近保存目录：<code>{state.last_export_dir}</code>
          </div>
        )}
      </div>
    </>
  );
};
