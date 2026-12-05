import React, { useEffect, useState } from "react";
import { Play, Trash2 } from "lucide-react";
import { apiClient } from "../api/client";
import type { SessionStateSnapshot } from "../api/types";

interface Props {
  state: SessionStateSnapshot;
  onStateChange: (next: SessionStateSnapshot) => void;
  notify: (msg: string, isErr?: boolean) => void;
}

const REASON_LABELS: Record<string, string> = {
  short_duration: "作答过短",
  straight_lining: "直线连续同选",
  zero_variance: "全卷零方差",
  attention_check: "测谎题答错",
  high_missing: "缺失值超标",
};

export const Step2CleanDiag: React.FC<Props> = ({ state, onStateChange, notify }) => {
  const mappings = state.dataset?.mappings ?? [];
  const [durCol, setDurCol] = useState("");
  const [minDur, setMinDur] = useState(30);
  const [medianRatio, setMedianRatio] = useState(0);
  const [maxConsec, setMaxConsec] = useState(8);
  const [dropZero, setDropZero] = useState(true);
  const [attnCol, setAttnCol] = useState("");
  const [attnVal, setAttnVal] = useState("3");
  const [maxMiss, setMaxMiss] = useState(0.2);
  const [impute, setImpute] = useState<"none" | "mean" | "median" | "mode">("none");
  const [tab, setTab] = useState<"rel" | "val">("rel");
  const [busy, setBusy] = useState(false);

  // 优先从已提交的 cleaning_rules 回填；否则根据 Step 1 字段角色智能预选
  useEffect(() => {
    const r = state.cleaning_rules;
    if (r) {
      setDurCol(r.duration_column || "");
      setMinDur(r.min_duration_seconds ?? 30);
      setMedianRatio(r.min_duration_median_ratio ?? 0);
      setMaxConsec(r.max_consecutive_same ?? 8);
      setDropZero(r.drop_zero_variance);
      if (r.attention_checks && r.attention_checks.length > 0) {
        setAttnCol(r.attention_checks[0].column);
        setAttnVal(String(r.attention_checks[0].expected_value));
      } else {
        setAttnCol("");
      }
      setMaxMiss(r.max_missing_ratio ?? 0.2);
      setImpute(r.missing_imputation);
      return;
    }

    const dur = mappings.find(
      (m) =>
        m.role === "meta" &&
        (m.original_name.includes("时长") ||
          m.original_name.includes("用时") ||
          m.original_name.toLowerCase().includes("duration"))
    );
    const attn = mappings.find((m) => m.role === "attention");
    setDurCol(dur?.spss_name || "");
    setAttnCol(attn?.spss_name || "");
  }, [state.dataset?.file_name, state.cleaning_rules]);

  const handleRun = async () => {
    if (!state.dataset) {
      notify("请先在第 1 步导入问卷数据", true);
      return;
    }
    setBusy(true);
    try {
      const next = await apiClient.cleanAndDiagnose({
        duration_column: durCol || null,
        min_duration_seconds: durCol ? Number(minDur) : null,
        min_duration_median_ratio: durCol && medianRatio > 0 ? Number(medianRatio) : null,
        max_consecutive_same: maxConsec >= 2 ? Number(maxConsec) : null,
        drop_zero_variance: dropZero,
        attention_checks: attnCol ? [{ column: attnCol, expected_value: attnVal }] : [],
        max_missing_ratio: Number(maxMiss),
        missing_imputation: impute,
        dimensions: state.dimensions,
        variable_mappings: mappings,
      });
      onStateChange(next);
      notify(`清洗与体检完成：保留有效样本 ${next.cleaning_summary?.valid_rows ?? 0} 份`);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "清洗失败", true);
    } finally {
      setBusy(false);
    }
  };

  const handleDropBad = async () => {
    setBusy(true);
    try {
      const next = await apiClient.applyDeleteSuggestions();
      onStateChange(next);
      notify("已剔除低信度题项并重新计算信效度指标");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "操作失败", true);
    } finally {
      setBusy(false);
    }
  };

  const summary = state.cleaning_summary;
  const diag = state.diagnostics;
  const suggestDeleteCount =
    diag?.reliability.reduce(
      (acc, rel) => acc + rel.items.filter((it) => it.suggest_delete).length,
      0
    ) ?? 0;

  return (
    <>
      <div className="card">
        <div className="card-title">废卷筛查与缺失值处理规则</div>
        <div className="grid-3">
          <div>
            <label className="field-label">作答时长列</label>
            <select className="select" value={durCol} onChange={(e) => setDurCol(e.target.value)}>
              <option value="">(不使用)</option>
              {mappings.map((m) => (
                <option key={m.spss_name} value={m.spss_name}>
                  {m.original_name} ({m.spss_name})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label">最短有效作答时长（秒）</label>
            <input className="input" type="number" value={minDur} onChange={(e) => setMinDur(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label" title="例如填 0.3 表示剔除作答时间少于全体中位数 30% 的极端快速作答">
              低于中位数比例剔除（0=关闭）
            </label>
            <input
              className="input"
              type="number"
              step="0.05"
              min="0"
              max="1"
              value={medianRatio}
              onChange={(e) => setMedianRatio(Number(e.target.value))}
            />
          </div>

          <div>
            <label className="field-label">直线连续相同选项阈值</label>
            <input className="input" type="number" value={maxConsec} onChange={(e) => setMaxConsec(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">注意力检测 / 测谎题列</label>
            <select className="select" value={attnCol} onChange={(e) => setAttnCol(e.target.value)}>
              <option value="">(不使用)</option>
              {mappings.map((m) => (
                <option key={m.spss_name} value={m.spss_name}>
                  {m.original_name} ({m.spss_name})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label">测谎题唯一正确答案</label>
            <input className="input" value={attnVal} onChange={(e) => setAttnVal(e.target.value)} />
          </div>

          <div>
            <label className="field-label">单份问卷最大允许缺失比例 (0~1)</label>
            <input className="input" type="number" step="0.05" min="0" max="1" value={maxMiss} onChange={(e) => setMaxMiss(Number(e.target.value))} />
          </div>
          <div>
            <label className="field-label">保留样本少量缺失值处理</label>
            <select className="select" value={impute} onChange={(e) => setImpute(e.target.value as "none" | "mean" | "median" | "mode")}>
              <option value="none">不填补（保留缺失）</option>
              <option value="mean">均值填补</option>
              <option value="median">中位数填补</option>
              <option value="mode">众数填补</option>
            </select>
          </div>
          <div style={{ display: "flex", flexDirection: "column", justifyContent: "flex-end", gap: 6 }}>
            <label className="check-item">
              <input type="checkbox" checked={dropZero} onChange={(e) => setDropZero(e.target.checked)} />
              <span>剔除所有量表题全选同一选项的废卷</span>
            </label>
            <button className="btn btn-primary" onClick={handleRun} disabled={busy}>
              <Play size={14} /> {busy ? "计算中..." : "开始清洗并做量表体检"}
            </button>
          </div>
        </div>
      </div>

      {summary && (
        <>
          <div className="grid-4">
            <div className="kpi-card">
              <div className="kpi-value">{summary.total_rows}</div>
              <div className="kpi-label">原始问卷份数</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-value" style={{ color: "var(--success)" }}>{summary.valid_rows}</div>
              <div className="kpi-label">清洗后有效样本</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-value" style={{ color: "var(--warning)" }}>{summary.removed_total}</div>
              <div className="kpi-label">累计剔除废卷（已去重）</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-value">{diag?.validity ? diag.validity.kmo.toFixed(3) : "-"}</div>
              <div className="kpi-label">整体 KMO 效度</div>
            </div>
          </div>

          <div className="card" style={{ padding: "10px 16px" }}>
            <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8, fontSize: 12.5 }}>
              <strong>分项废卷剔除明细：</strong>
              {Object.entries(REASON_LABELS).map(([key, label]) => (
                <span key={key} className="reason-pill">
                  {label} <strong>{summary.removed_by_reason[key] ?? 0}</strong> 份
                </span>
              ))}
              <span style={{ color: "var(--muted)", marginLeft: "auto" }}>
                （部分废卷可能同时命中多项规则，合计去重剔除 {summary.removed_total} 份）
              </span>
            </div>
          </div>
        </>
      )}

      {diag && (
        state.dimensions.length === 0 ? (
          <div className="banner info">
            当前尚未在第 1 步配置量表维度，已仅完成废卷筛查；如需检验各维度 Cronbach's α 信度和 KMO 效度，请返回第 1 步配置量表维度。
          </div>
        ) : (
          <div className="card">
            <div className="tabs">
              <button className={`tab-btn ${tab === "rel" ? "active" : ""}`} onClick={() => setTab("rel")}>
                信度体检 (Cronbach's α 与题项一致性)
              </button>
              <button className={`tab-btn ${tab === "val" ? "active" : ""}`} onClick={() => setTab("val")}>
                效度 (KMO / Bartlett) 与分布正态性
              </button>
            </div>

            {tab === "rel" ? (
              <>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>维度</th>
                        <th>题项</th>
                        <th title="校正项总计相关性，通常应大于 0.30">题总相关 (CITC)</th>
                        <th>删掉此题后 α</th>
                        <th>当前维度 α</th>
                        <th>诊断建议</th>
                      </tr>
                    </thead>
                    <tbody>
                      {diag.reliability.flatMap((rel) =>
                        rel.items.map((it) => (
                          <tr key={`${rel.dimension}-${it.item}`}>
                            <td>{rel.label || rel.dimension}</td>
                            <td>{it.item}</td>
                            <td>{it.citc.toFixed(3)}</td>
                            <td>{it.alpha_if_deleted.toFixed(3)}</td>
                            <td><strong>{rel.cronbach_alpha.toFixed(3)}</strong></td>
                            <td>{it.suggest_delete ? "⚠️ 建议删除" : "保留"}</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 12, gap: 12 }}>
                  <div style={{ fontSize: 12.5, color: "var(--muted)" }}>
                    {diag.reliability.flatMap((r) => r.recommendations).join(" | ")}
                  </div>
                  <button
                    className="btn"
                    onClick={handleDropBad}
                    disabled={busy || suggestDeleteCount === 0}
                  >
                    <Trash2 size={13} />
                    {suggestDeleteCount === 0
                      ? "当前各维度题项信度均达标，无需删题"
                      : `应用 ${suggestDeleteCount} 项删题建议并重算`}
                  </button>
                </div>
              </>
            ) : (
              <>
                {diag.validity && (
                  <div className="banner info" style={{ marginBottom: 12 }}>
                    KMO = <strong>{diag.validity.kmo.toFixed(3)}</strong>（一般 &gt; 0.7 适合做因子分析） | Bartlett 球形检验 χ² ={" "}
                    {diag.validity.bartlett_chi2.toFixed(2)}, df = {diag.validity.bartlett_df}, p ={" "}
                    {diag.validity.bartlett_p.toExponential(2)}
                  </div>
                )}
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>维度变量</th>
                        <th>有效 N</th>
                        <th>均值 M</th>
                        <th>标准差 SD</th>
                        <th title="绝对值一般小于 2 认为接近正态">偏度</th>
                        <th title="绝对值一般小于 7 认为接近正态">峰度</th>
                        <th title="超出均值 ± 3 倍标准差的样本数">3σ 极端值</th>
                        <th title="箱线图 1.5 倍四分位距以外的极端样本数">箱线图 IQR 极端值</th>
                      </tr>
                    </thead>
                    <tbody>
                      {diag.distributions.map((d) => (
                        <tr key={d.variable}>
                          <td><strong>{d.variable}</strong></td>
                          <td>{d.n_valid}</td>
                          <td>{d.mean.toFixed(3)}</td>
                          <td>{d.std.toFixed(3)}</td>
                          <td>{d.skewness.toFixed(3)}</td>
                          <td>{d.kurtosis.toFixed(3)}</td>
                          <td>{d.outlier_count_3sigma}</td>
                          <td>{d.outlier_count_iqr}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        )
      )}
    </>
  );
};
