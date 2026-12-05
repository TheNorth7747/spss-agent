import React, { useEffect, useState } from "react";
import { Copy, Download, FileText, FolderOpen, Sparkles, X } from "lucide-react";
import { apiClient } from "../api/client";
import { openPathInSystem } from "../api/tauriBridge";
import type { SessionStateSnapshot } from "../api/types";
import { formatSigStars, formatVarChineseOnly } from "../utils/varLabel";

interface Props {
  state: SessionStateSnapshot;
  onStateChange: (next: SessionStateSnapshot) => void;
  notify: (msg: string, isErr?: boolean) => void;
}

const EXPORT_DIR_STORAGE_KEY = "spss_agent_export_dir";

function normalizeDir(p?: string | null): string {
  return (p || "").trim().replace(/[\\/]+$/, "").toLowerCase();
}

export const Step5Export: React.FC<Props> = ({ state, onStateChange, notify }) => {
  const [tab, setTab] = useState<"tables" | "plot" | "ai">("tables");
  const [medIdx, setMedIdx] = useState(0);
  const [plotUrl, setPlotUrl] = useState<string>("");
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

  useEffect(() => {
    if (med) {
      apiClient.getPlotUrl(medIdx).then(setPlotUrl).catch(() => setPlotUrl(""));
    } else {
      setPlotUrl("");
    }
  }, [medIdx, med?.indirect_effect, med?.x, med?.y]);

  if (!bundle) {
    return (
      <div className="banner neutral">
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

  const handleExportAll = async () => {
    setBusy(true);
    try {
      const target = await resolveOrPickExportDir();
      if (!target) {
        notify("已取消导出，未选定保存路径");
        return;
      }
      const next = await apiClient.exportAll(target);
      onStateChange(next);
      notify(`全套论文成果已保存至：${next.last_export_dir}`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "导出失败", true);
    } finally {
      setBusy(false);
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
        <div className={`banner ${bannerClass}`}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <div style={{ fontWeight: 700, fontSize: 15 }}>
              中介效应判定结论：{med.conclusion_label_zh || med.conclusion}（{zhName(med.x)} →{" "}
              {med.mediators.map(zhName).join(" / ")} → {zhName(med.y)}）
            </div>
            {meds.length > 1 && (
              <select
                className="select"
                style={{ width: "auto", minWidth: 220 }}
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
          <div style={{ marginTop: 6, fontSize: 13 }}>
            总效应 c = {med.c.toFixed(4)} | 直接效应 c' = {med.c_prime.toFixed(4)} | 间接效应 ab ={" "}
            {med.indirect_effect.toFixed(4)} | 95% BootCI [{med.boot_llci.toFixed(4)}, {med.boot_ulci.toFixed(4)}]
            {med.effect_ratio_pct != null && ` | 中介效应占比 = ${med.effect_ratio_pct.toFixed(2)}%`}
            {med.suppression_ratio_pct != null && ` | |ab/c'| = ${med.suppression_ratio_pct.toFixed(2)}%`}
          </div>
          {med.warning_note && <div style={{ marginTop: 6, fontSize: 12.5 }}>⚠️ {med.warning_note}</div>}
        </div>
      ) : (
        <div className="banner info">✅ SPSS 原生统计表已解析就绪，可在下方预览核心指标并导出 Word 三线表。</div>
      )}

      <div className="card">
        <div className="tabs">
          <button className={`tab-btn ${tab === "tables" ? "active" : ""}`} onClick={() => setTab("tables")}>
            📋 论文三线表数据预览
          </button>
          <button className={`tab-btn ${tab === "plot" ? "active" : ""}`} onClick={() => setTab("plot")}>
            📈 300 DPI 中介路径图
          </button>
          <button className={`tab-btn ${tab === "ai" ? "active" : ""}`} onClick={() => setTab("ai")}>
            📝 AI 双视角论文解读
          </button>
        </div>

        {tab === "tables" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {/* 1. 人口学频数分布 */}
            {bundle.descriptives && bundle.descriptives.frequencies.length > 0 && (
              <div>
                <div className="field-label">样本基本情况（人口学频数分布）</div>
                <div className="table-wrap">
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

            {/* 2. 核心变量下三角相关矩阵 */}
            {bundle.correlations.map((cm, cIdx) => {
              const cellMap = new Map(
                cm.cells.map((c) => [`${c.var_x}__${c.var_y}`, c])
              );
              return (
                <div key={`corr-${cIdx}`}>
                  <div className="field-label">核心变量相关矩阵（{cm.method.toUpperCase()}，下三角）</div>
                  <div className="table-wrap">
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

            {/* 3. 描述 / 差异 / 回归 / 中介综合摘要表 */}
            <div>
              <div className="field-label">描述统计、差异检验、回归与中介综合结果</div>
              <div className="table-wrap">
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
          <div style={{ textAlign: "center", padding: 12 }}>
            {meds.length > 1 && (
              <div style={{ marginBottom: 10 }}>
                <select
                  className="select"
                  style={{ width: "auto", minWidth: 260 }}
                  value={medIdx}
                  onChange={(e) => setMedIdx(Number(e.target.value))}
                >
                  {meds.map((m, i) => (
                    <option key={i} value={i}>
                      中介路径图 #{i + 1}: {zhName(m.x)} → {m.mediators.map(zhName).join("/")} → {zhName(m.y)}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {plotUrl ? (
              <img src={plotUrl} alt="中介效应路径图" style={{ maxWidth: "100%", maxHeight: 390, borderRadius: 8, border: "1px solid #e2e8f0" }} />
            ) : (
              <div style={{ color: "var(--muted)", padding: 40 }}>当前结果不包含中介效应模型</div>
            )}
          </div>
        )}

        {tab === "ai" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div>
              <button className="btn btn-primary" onClick={handleAiInterpret} disabled={busy}>
                <Sparkles size={14} /> {busy ? "生成中..." : "生成论文第四章学术描述 + 通俗结论"}
              </button>
            </div>
            {state.interpretation && (
              <>
                <div className={`banner ${state.interpretation_unmatched.length === 0 ? "success" : "warning"}`}>
                  {state.interpretation_unmatched.length === 0
                    ? "✅ 数值一致性核验通过：文中全部统计数值均严格源自 SPSS 确定性结果。"
                    : `⚠️ 以下小数未在原始 JSON 中精确匹配：${state.interpretation_unmatched.join(", ")}`}
                </div>
                <div className="card" style={{ background: "#f8fafc" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                    <strong>论文第四章学术描述：</strong>
                    <button
                      className="btn"
                      style={{ padding: "3px 10px", fontSize: 12 }}
                      onClick={() => copyText(state.interpretation!.academic_text, "论文学术描述")}
                    >
                      <Copy size={12} /> 一键复制
                    </button>
                  </div>
                  <p style={{ whiteSpace: "pre-wrap", marginTop: 0 }}>{state.interpretation.academic_text}</p>

                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                    <strong>研究者通俗结论速览：</strong>
                    <button
                      className="btn"
                      style={{ padding: "3px 10px", fontSize: 12 }}
                      onClick={() => copyText(state.interpretation!.plain_summary, "通俗结论速览")}
                    >
                      <Copy size={12} /> 一键复制
                    </button>
                  </div>
                  <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{state.interpretation.plain_summary}</p>
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {/* 桌面端友好导出栏 */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <label className="field-label" style={{ marginBottom: 0 }}>
            成果导出保存路径（自定义文件夹）
          </label>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input
              className="input"
              style={{ flex: 1, minWidth: 260 }}
              value={customExportDir}
              onChange={(e) => setCustomExportDir(e.target.value)}
              placeholder="点击右侧选择保存文件夹（若留空，点击导出时会自动弹出文件夹选择框）"
            />
            <button className="btn" type="button" onClick={handlePickExportDir} disabled={busy}>
              <FolderOpen size={14} /> 选择文件夹...
            </button>
            {customExportDir.trim() && (
              <button
                className="btn btn-ghost"
                type="button"
                title="清空已选保存路径"
                onClick={() => setCustomExportDir("")}
                disabled={busy}
              >
                <X size={14} /> 清除
              </button>
            )}
          </div>
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn" onClick={() => handleOpenArtifact("docx")} disabled={busy}>
              <FileText size={14} /> 直接打开 Word 三线表报告
            </button>
            {med && (
              <button className="btn" onClick={() => handleOpenArtifact("png")} disabled={busy}>
                <Download size={14} /> 打开 300 DPI 路径图
              </button>
            )}
            {state.last_export_dir && (
              <button className="btn" onClick={() => openPathInSystem(state.last_export_dir!).catch((e) => notify(e.message, true))}>
                <FolderOpen size={14} /> 打开所在文件夹
              </button>
            )}
          </div>
          <button className="btn btn-success" onClick={handleExportAll} disabled={busy}>
            <Download size={14} /> {busy ? "打包中..." : "一键生成并保存全套成果 (.docx + .png + .zip)"}
          </button>
        </div>
        {state.last_export_dir && (
          <div style={{ fontSize: 12.5, color: "var(--muted)" }}>
            最近保存目录：<code>{state.last_export_dir}</code>
          </div>
        )}
      </div>
    </>
  );
};
