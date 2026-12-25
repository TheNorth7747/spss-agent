import React, { useEffect, useMemo, useState } from "react";
import { BarChart3, ChevronDown, ChevronRight, Plus, Trash2 } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  ChartAggregation,
  ChartPalette,
  ChartSpec,
  ChartType,
  SessionStateSnapshot,
} from "../api/types";
import { formatVarChineseOnly, formatVarLabel } from "../utils/varLabel";
import { GlassButton } from "@/components/liquid-glass/glass-button";
import { GlassInput } from "@/components/liquid-glass/glass-input";
import { Switch } from "@/components/liquid-glass/controls/Switch";

interface Props {
  state: SessionStateSnapshot;
  onStateChange: (next: SessionStateSnapshot) => void;
  notify: (msg: string, isErr?: boolean) => void;
}

const CHART_TYPE_OPTIONS: Array<{ value: ChartType; label: string; hint: string }> = [
  { value: "grouped_bar", label: "分组簇状柱状图（论文示例同款）", hint: "适合“不同组别 × 多个维度/指标”对比，或两分类变量交叉频数" },
  { value: "bar", label: "单变量柱状图", hint: "展示分类计数或单一连续指标在各组上的柱形对比" },
  { value: "error_bar", label: "均值 ± SD 误差线图", hint: "期刊常用差异比较图，展示均值及标准差波动区间" },
  { value: "line", label: "折线对比图", hint: "适合前后测对比或不同组别在多维度上的轮廓趋势线" },
  { value: "boxplot", label: "箱线图", hint: "展示各组数据中位数、四分位距与潜在离群点" },
  { value: "scatter", label: "散点回归拟合图", hint: "展示两个连续变量间的线性关系与拟合趋势线" },
];

const PALETTE_OPTIONS: Array<{ value: ChartPalette; label: string }> = [
  { value: "academic_blue", label: "论文深浅蓝（示例同款）" },
  { value: "grayscale", label: "期刊黑白灰" },
  { value: "warm_academic", label: "暖色学术对比" },
  { value: "soft_morandi", label: "柔和莫兰迪" },
];

export const ChartStudio: React.FC<Props> = ({ state, onStateChange, notify }) => {
  const charts = state.charts ?? [];
  const bundle = state.parsed_bundle;
  const meds = bundle?.mediations ?? [];
  const cols = state.available_columns ?? [];
  const mappings = state.dataset?.mappings ?? [];
  const dimensions = state.dimensions ?? [];
  const hasDf = Boolean(state.dataset);

  // 选中项格式： "chart:<id>" 或 "med:<index>"
  const [selectedKey, setSelectedKey] = useState<string>("");
  const [imgUrl, setImgUrl] = useState<string>("");
  const [imgLoading, setImgLoading] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [builderOpen, setBuilderOpen] = useState(false);

  // 自定义图表构建器表单状态
  const [newType, setNewType] = useState<ChartType>("grouped_bar");
  const [newXVar, setNewXVar] = useState<string>("");
  const [newYVars, setNewYVars] = useState<string[]>([]);
  const [newHueVar, setNewHueVar] = useState<string>("");
  const [newAgg, setNewAgg] = useState<ChartAggregation>("mean");
  const [newPalette, setNewPalette] = useState<ChartPalette>("academic_blue");
  const [newTitle, setNewTitle] = useState<string>("");
  const [newShowValues, setNewShowValues] = useState(false);
  const [newShowErr, setNewShowErr] = useState(false);

  const zhName = (v: string) => formatVarChineseOnly(v, mappings, dimensions);

  const { groupCandidates, metricCandidates } = useMemo(() => {
    const dimNames = new Set(dimensions.map((d) => d.name));
    const mapBySpss = new Map(mappings.map((m) => [m.spss_name, m]));
    const groups: string[] = [];
    const metrics: string[] = [];
    for (const c of cols) {
      if (dimNames.has(c)) {
        metrics.push(c);
        continue;
      }
      const m = mapBySpss.get(c);
      if (m && (m.role === "demographic" || m.measure === "nominal")) {
        groups.push(c);
      }
      if (!m || (m.role !== "meta" && m.role !== "attention")) {
        metrics.push(c);
      }
    }
    return {
      groupCandidates: groups.length > 0 ? groups : cols,
      metricCandidates: metrics.length > 0 ? metrics : cols,
    };
  }, [cols, mappings, dimensions]);

  useEffect(() => {
    if (!newXVar && groupCandidates.length > 0) {
      setNewXVar(groupCandidates[0]);
    }
    if (newYVars.length === 0 && metricCandidates.length > 0) {
      const defaults = dimensions.map((d) => d.name).filter((n) => metricCandidates.includes(n));
      if (defaults.length >= 2) {
        setNewYVars(defaults);
      } else {
        setNewYVars(metricCandidates.slice(0, Math.min(3, metricCandidates.length)));
      }
    }
  }, [groupCandidates.length, metricCandidates.length, dimensions.length]);

  useEffect(() => {
    const validKeys = [
      ...charts.map((c) => `chart:${c.id}`),
      ...meds.map((_, i) => `med:${i}`),
    ];
    if (validKeys.length === 0) {
      if (selectedKey) setSelectedKey("");
      return;
    }
    if (!selectedKey || !validKeys.includes(selectedKey)) {
      setSelectedKey(validKeys[0]);
    }
  }, [charts.length, meds.length, charts.map((c) => c.id).join("|")]);

  const activeChart: ChartSpec | undefined = useMemo(() => {
    if (!selectedKey.startsWith("chart:")) return undefined;
    const id = selectedKey.slice(6);
    return charts.find((c) => c.id === id);
  }, [selectedKey, charts]);

  const activeMedIdx: number | null = useMemo(() => {
    if (!selectedKey.startsWith("med:")) return null;
    const idx = Number(selectedKey.slice(4));
    return Number.isFinite(idx) && meds[idx] ? idx : null;
  }, [selectedKey, meds]);

  useEffect(() => {
    if (activeChart) {
      setTitleDraft(activeChart.title || "");
    }
  }, [activeChart?.id, activeChart?.title]);

  const refreshPreviewImage = async (key: string) => {
    if (!key) {
      setImgUrl("");
      return;
    }
    setImgLoading(true);
    try {
      if (key.startsWith("chart:")) {
        // 使用 <0.5ms 纯矢量 SVG 端点做瞬时无损预览，改配色/标题零延迟
        const url = await apiClient.getChartSvgUrl(key.slice(6));
        setImgUrl(url);
      } else if (key.startsWith("med:")) {
        const url = await apiClient.getPlotSvgUrl(Number(key.slice(4)));
        setImgUrl(url);
      }
    } catch {
      setImgUrl("");
    } finally {
      setImgLoading(false);
    }
  };

  useEffect(() => {
    void refreshPreviewImage(selectedKey);
  }, [
    selectedKey,
    activeChart?.palette,
    activeChart?.show_values,
    activeChart?.show_error_bars,
    activeChart?.legend_position,
    activeChart?.title,
    activeChart?.aggregation,
  ]);

  const handlePatchActive = async (patch: Partial<ChartSpec>) => {
    if (!activeChart) return;
    setBusy(true);
    try {
      const next = await apiClient.updateChart(activeChart.id, patch);
      onStateChange(next);
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "更新图表样式失败", true);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteChart = async (chartId: string) => {
    setBusy(true);
    try {
      const next = await apiClient.deleteChart(chartId);
      onStateChange(next);
      notify("已删除自定义图表");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "删除图表失败", true);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateCustom = async () => {
    if (!hasDf) {
      notify("请先导入数据后再新建自定义统计图表（演示样例仅支持预设结果图）", true);
      return;
    }
    if (!newXVar) {
      notify("请选择 X 轴 / 分组变量", true);
      return;
    }
    if (newType === "scatter" && newYVars.length === 0) {
      notify("散点图请至少选择 1 个 Y 轴数值变量", true);
      return;
    }
    if (newType === "boxplot" && newYVars.length === 0) {
      notify("箱线图请至少选择 1 个 Y 轴数值变量", true);
      return;
    }

    setBusy(true);
    try {
      const prevIds = new Set(charts.map((c) => c.id));
      const next = await apiClient.createCustomChart({
        chart_type: newType,
        title: newTitle.trim(),
        x_var: newXVar,
        y_vars: newType === "scatter" || newType === "boxplot" ? newYVars.slice(0, 1) : newYVars,
        hue_var: newHueVar || null,
        aggregation: newAgg,
        palette: newPalette,
        show_values: newShowValues,
        show_error_bars: newShowErr,
        legend_position: "bottom",
        included_in_export: true,
      });
      onStateChange(next);
      const created = next.charts.find((c) => !prevIds.has(c.id)) || next.charts[next.charts.length - 1];
      if (created) {
        setSelectedKey(`chart:${created.id}`);
      }
      setBuilderOpen(false);
      notify("已生成 300 DPI 论文统计图表并加入导出清单");
    } catch (e: unknown) {
      notify(e instanceof Error ? e.message : "创建自定义图表失败", true);
    } finally {
      setBusy(false);
    }
  };

  const toggleYVar = (col: string) =>
    setNewYVars((prev) => (prev.includes(col) ? prev.filter((x) => x !== col) : [...prev, col]));

  const currentTypeHint = CHART_TYPE_OPTIONS.find((o) => o.value === newType)?.hint || "";

  return (
    <div className="flex flex-col gap-3.5">
      {/* 图表清单切换栏 */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-2.5">
          {charts.map((c) => {
            const active = selectedKey === `chart:${c.id}`;
            return (
              <GlassButton
                key={c.id}
                size="sm"
                material="tinted"
                className={
                  active
                    ? "bg-[#0a6cff] text-white"
                    : "bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                }
                icon={<BarChart3 />}
                iconPosition="start"
                onClick={() => setSelectedKey(`chart:${c.id}`)}
              >
                <span>{c.title || c.chart_type}</span>
                {!c.included_in_export && <span className="ml-1 text-[11px] opacity-75">(不导出)</span>}
              </GlassButton>
            );
          })}
          {meds.map((m, idx) => {
            const active = selectedKey === `med:${idx}`;
            return (
              <GlassButton
                key={`med-${idx}`}
                size="sm"
                material="tinted"
                className={
                  active
                    ? "bg-[#0a6cff] text-white"
                    : "bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
                }
                onClick={() => setSelectedKey(`med:${idx}`)}
              >
                中介路径图 #{idx + 1}: {zhName(m.x)} → {zhName(m.y)}
              </GlassButton>
            );
          })}
        </div>

        <GlassButton
          size="sm"
          material="tinted"
          className="bg-neutral-900 text-white dark:bg-white dark:text-neutral-950"
          icon={builderOpen ? <ChevronDown /> : <Plus />}
          iconPosition="start"
          disabled={!hasDf}
          title={hasDf ? "使用当前数据自由搭配分组与维度绘制论文图表" : "需先导入问卷数据才能自由组合变量绘图"}
          onClick={() => setBuilderOpen((o) => !o)}
        >
          新建自定义论文图表
        </GlassButton>
      </div>

      {/* 折叠式自定义图表构建器 */}
      {builderOpen && (
        <div className="lg-panel-subtle flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong className="text-[13.5px]">自定义论文图表构建器（300 DPI + SVG）</strong>
            <span className="text-[12px] text-[var(--muted-foreground)]">{currentTypeHint}</span>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="field-label">图表类型</label>
              <select className="lg-select" value={newType} onChange={(e) => setNewType(e.target.value as ChartType)}>
                {CHART_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>{opt.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="field-label">{newType === "scatter" ? "X 轴自变量" : "分组变量 / X 轴"}</label>
              <select className="lg-select" value={newXVar} onChange={(e) => setNewXVar(e.target.value)}>
                <option value="">请选择...</option>
                {(newType === "scatter" ? metricCandidates : cols).map((c) => (
                  <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="field-label">配色方案</label>
              <select className="lg-select" value={newPalette} onChange={(e) => setNewPalette(e.target.value as ChartPalette)}>
                {PALETTE_OPTIONS.map((p) => (
                  <option key={p.value} value={p.value}>{p.label}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
            <div>
              <label className="field-label">
                {newType === "grouped_bar" || newType === "line"
                  ? "指标 / 维度变量（支持多选，如思考、语言伴随、求助...；也可不选搭配次分组做交叉计数）"
                  : newType === "scatter" || newType === "boxplot"
                  ? "Y 轴数值变量（取第 1 个勾选变量）"
                  : "数值指标变量（留空则绘制分组频数计数）"}
              </label>
              <div className="lg-checklist max-h-[145px]">
                {metricCandidates.map((c) => (
                  <label className="lg-check-item" key={`cy-${c}`}>
                    <input
                      type="checkbox"
                      checked={newYVars.includes(c)}
                      onChange={() => toggleYVar(c)}
                    />
                    <span>{formatVarLabel(c, mappings, dimensions)}</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="flex flex-col gap-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="field-label">统计聚合方式</label>
                  <select
                    className="lg-select"
                    value={newAgg}
                    disabled={newType === "scatter" || newType === "boxplot"}
                    onChange={(e) => setNewAgg(e.target.value as ChartAggregation)}
                  >
                    <option value="mean">平均值 (Mean)</option>
                    <option value="sum">总和 (Sum)</option>
                    <option value="median">中位数 (Median)</option>
                    <option value="count">频数 (Count)</option>
                  </select>
                </div>
                <div>
                  <label className="field-label">可选次分组颜色变量</label>
                  <select
                    className="lg-select"
                    value={newHueVar}
                    disabled={newType !== "grouped_bar" && newType !== "scatter"}
                    onChange={(e) => setNewHueVar(e.target.value)}
                  >
                    <option value="">不使用</option>
                    {groupCandidates.filter((c) => c !== newXVar).map((c) => (
                      <option key={c} value={c}>{formatVarLabel(c, mappings, dimensions)}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="field-label">图表标题（同步用作 Word 图题）</label>
                <input
                  className="lg-input"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="留空自动生成，如：不同班级在各行为维度上的得分对比"
                />
              </div>

              <div className="flex flex-wrap items-center gap-5">
                <Switch
                  size="sm"
                  label="显示数值标签"
                  checked={newShowValues}
                  onChange={setNewShowValues}
                />
                <Switch
                  size="sm"
                  label="显示 ±SD 误差棒"
                  checked={newShowErr}
                  onChange={setNewShowErr}
                />
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-1">
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100"
              onClick={() => setBuilderOpen(false)}
            >
              取消
            </GlassButton>
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-[#0a6cff] text-white"
              icon={<ChevronRight />}
              iconPosition="end"
              disabled={busy}
              onClick={handleCreateCustom}
            >
              {busy ? "生成中..." : "生成并加入图表清单"}
            </GlassButton>
          </div>
        </div>
      )}

      {/* 当前图表样式微调工具条 */}
      {activeChart && (
        <div className="lg-panel-subtle flex flex-wrap items-center justify-between gap-3 !py-2.5 !px-3.5">
          <div className="flex flex-wrap items-center gap-3.5">
            <Switch
              size="sm"
              label="纳入 Word 报告"
              checked={activeChart.included_in_export}
              disabled={busy}
              onChange={(checked) => void handlePatchActive({ included_in_export: checked })}
            />

            <select
              className="lg-select !w-auto !py-1.5 !px-2.5 !text-[12.5px]"
              value={activeChart.palette}
              disabled={busy}
              onChange={(e) => void handlePatchActive({ palette: e.target.value as ChartPalette })}
            >
              {PALETTE_OPTIONS.map((p) => (
                <option key={p.value} value={p.value}>{p.label}</option>
              ))}
            </select>

            {activeChart.chart_type !== "corr_heatmap" && (
              <>
                <Switch
                  size="sm"
                  label="显示数值"
                  checked={activeChart.show_values}
                  disabled={busy}
                  onChange={(checked) => void handlePatchActive({ show_values: checked })}
                />
                {(activeChart.chart_type === "grouped_bar" ||
                  activeChart.chart_type === "bar" ||
                  activeChart.chart_type === "error_bar") && (
                  <Switch
                    size="sm"
                    label="±SD 误差棒"
                    checked={activeChart.show_error_bars}
                    disabled={busy}
                    onChange={(checked) => void handlePatchActive({ show_error_bars: checked })}
                  />
                )}
              </>
            )}

            <GlassInput
              size="sm"
              clearable={false}
              className="min-w-[260px] flex-1 max-w-[360px]"
              value={titleDraft}
              onValueChange={setTitleDraft}
              onBlur={() => {
                if (titleDraft.trim() !== activeChart.title) {
                  void handlePatchActive({ title: titleDraft.trim() });
                }
              }}
              placeholder="输入图表标题..."
            />
          </div>

          {activeChart.source === "custom" && (
            <GlassButton
              size="sm"
              material="tinted"
              className="bg-white text-[var(--danger)] dark:bg-neutral-800"
              icon={<Trash2 />}
              iconPosition="start"
              disabled={busy}
              onClick={() => handleDeleteChart(activeChart.id)}
            >
              删除图表
            </GlassButton>
          )}
        </div>
      )}

      {/* 高清图像预览舞台 */}
      <div className="lg-panel-subtle lg-fine-grid flex min-h-[280px] items-center justify-center p-5">
        {imgUrl ? (
          <img
            src={imgUrl}
            alt={activeChart?.title || (activeMedIdx !== null ? "中介效应路径图" : "论文统计图表")}
            className={`max-h-[420px] max-w-full rounded-xl border border-[var(--border)] bg-white shadow-sm transition-opacity ${
              imgLoading ? "opacity-60" : "opacity-100"
            }`}
          />
        ) : (
          <div className="py-10 text-center text-[var(--muted-foreground)]">
            {imgLoading
              ? "正在渲染 300 DPI 高清论文图表..."
              : "当前结果暂无自动推荐图表，请点击右上角【新建自定义论文图表】自由绘制"}
          </div>
        )}
      </div>
    </div>
  );
};
