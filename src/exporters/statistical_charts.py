"""论文级 300 DPI 统计图表引擎（复刻中文实证论文柱状图/误差线/折线/箱线/散点/热力图）。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Union

import numpy as np
import pandas as pd

from src.schemas.charts import AggregationType, ChartPalette, ChartSpec
from src.schemas.cleaning import ScaleDimensionConfig, VariableMapping
from src.schemas.results import DifferenceTestResult, ParsedAnalysisBundle

if TYPE_CHECKING:
    import matplotlib.pyplot as plt

PALETTES: dict[ChartPalette, list[str]] = {
    # 对标中文教育心理学论文经典深浅蓝柱状图风格
    "academic_blue": ["#355C8C", "#8FB0D9", "#5C85B8", "#B7CCE4", "#243F63", "#7AA2CC"],
    "grayscale": ["#2F3542", "#747D8C", "#A4B0BE", "#57606F", "#CED6E0", "#1E272E"],
    "warm_academic": ["#2B5B84", "#D97757", "#4D908E", "#E9C46A", "#6D597A", "#90BE6D"],
    "soft_morandi": ["#5B7C99", "#C5897E", "#839E8C", "#D4B483", "#8E7C99", "#7FA6B5"],
}

_AGG_LABEL_ZH: dict[AggregationType, str] = {
    "mean": "平均值",
    "sum": "总计",
    "count": "频数",
    "median": "中位数",
}


def _var_label(
    var: str,
    var_labels: Optional[dict[str, str]] = None,
) -> str:
    if var_labels and var in var_labels and var_labels[var]:
        return str(var_labels[var])
    return var


def _map_value_label(
    raw: Any,
    col: Optional[str],
    value_labels: Optional[dict[str, dict[Union[int, str], str]]],
) -> str:
    if pd.isna(raw):
        return "缺失"
    if col and value_labels and col in value_labels:
        vmap = value_labels[col]
        if raw in vmap:
            return str(vmap[raw])
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            if float(raw).is_integer() and int(raw) in vmap:
                return str(vmap[int(raw)])
            if str(int(raw)) in vmap and float(raw).is_integer():
                return str(vmap[str(int(raw))])
        s = str(raw).strip()
        if s in vmap:
            return str(vmap[s])
    if isinstance(raw, float) and raw.is_integer():
        return str(int(raw))
    return str(raw)


def _ordered_categories(
    series: pd.Series,
    col: str,
    value_labels: Optional[dict[str, dict[Union[int, str], str]]],
) -> list[tuple[Any, str]]:
    uniq = [v for v in series.dropna().unique().tolist()]
    try:
        uniq = sorted(uniq)
    except TypeError:
        uniq = sorted(uniq, key=lambda x: str(x))
    return [(v, _map_value_label(v, col, value_labels)) for v in uniq]


def _style_thesis_axes(ax: plt.Axes, legend_position: str = "bottom", has_legend: bool = False) -> None:
    ax.set_facecolor("white")
    ax.grid(axis="y", color="#D9E1EC", linewidth=0.8, linestyle="-", zorder=0)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["left"].set_linewidth(0.9)
    ax.spines["bottom"].set_color("#94A3B8")
    ax.spines["bottom"].set_linewidth(1.0)
    ax.tick_params(colors="#334155", labelsize=10)

    if has_legend and legend_position != "none":
        if legend_position == "bottom":
            ax.legend(
                loc="upper center",
                bbox_to_anchor=(0.5, -0.14),
                ncol=min(6, max(1, len(ax.get_legend_handles_labels()[0]))),
                frameon=False,
                fontsize=10,
                handlelength=1.1,
                handletextpad=0.5,
                columnspacing=1.4,
            )
        elif legend_position == "top_right":
            ax.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=9.5)


def _annotate_bars(ax: plt.Axes, bars: Any, fmt: str = "{:.2f}") -> None:
    for b in bars:
        h = b.get_height()
        if np.isnan(h):
            continue
        ax.text(
            b.get_x() + b.get_width() / 2.0,
            h,
            fmt.format(h),
            ha="center",
            va="bottom",
            fontsize=8.5,
            color="#334155",
        )


def _compute_agg(values: pd.Series, agg: AggregationType) -> tuple[float, float]:
    clean = pd.to_numeric(values, errors="coerce").dropna()
    if clean.empty:
        return 0.0, 0.0
    if agg == "sum":
        return float(clean.sum()), 0.0
    if agg == "count":
        return float(len(clean)), 0.0
    if agg == "median":
        return float(clean.median()), 0.0
    sd = float(clean.std(ddof=1)) if len(clean) > 1 else 0.0
    return float(clean.mean()), sd


def build_auto_chart_specs(
    bundle: Optional[ParsedAnalysisBundle],
    df: Optional[pd.DataFrame] = None,
    mappings: Optional[list[VariableMapping]] = None,
    dimensions: Optional[list[ScaleDimensionConfig]] = None,
) -> list[ChartSpec]:
    """根据已解析统计结果与清洗数据集自动生成推荐论文图表清单。"""
    specs: list[ChartSpec] = []
    mappings = mappings or []
    dimensions = dimensions or []
    var_labels = {m.spss_name: (m.label or m.spss_name) for m in mappings}
    for d in dimensions:
        var_labels[d.name] = d.label or d.name

    has_multi_diff_bar = False
    if bundle is not None:
        # 1. 差异检验组图：若多个差异检验共享组别，合成一张多指标分组柱状图（论文示例同款）
        with_groups = [(i, d) for i, d in enumerate(bundle.differences) if len(d.group_stats) >= 2]
        if len(with_groups) >= 2:
            group_sets = [tuple(g.group for g in d.group_stats) for _, d in with_groups]
            if len(set(group_sets)) == 1:
                has_multi_diff_bar = True
                specs.append(
                    ChartSpec(
                        id="auto_diff_multi",
                        source="auto",
                        chart_type="grouped_bar",
                        title="不同组别在各分析指标上的均值对比",
                        y_vars=[d.dependent_var for _, d in with_groups],
                        palette="academic_blue",
                        show_values=False,
                        show_error_bars=False,
                        legend_position="bottom",
                        auto_bundle_ref="diff_multi",
                    )
                )

        for idx, d in enumerate(bundle.differences):
            if len(d.group_stats) >= 2:
                dep_zh = _var_label(d.dependent_var, var_labels)
                specs.append(
                    ChartSpec(
                        id=f"auto_diff_{idx}",
                        source="auto",
                        chart_type="error_bar",
                        title=f"不同组别在「{dep_zh}」上的差异比较 (M ± SD)",
                        y_vars=[d.dependent_var],
                        palette="academic_blue",
                        show_values=True,
                        show_error_bars=True,
                        legend_position="none",
                        y_label=dep_zh,
                        auto_bundle_ref=f"diff:{idx}",
                    )
                )

        # 2. 频数分布柱状图（过滤类别过多的项）
        if bundle.descriptives:
            for idx, ft in enumerate(bundle.descriptives.frequencies):
                if 1 <= len(ft.rows) <= 12:
                    lbl = _var_label(ft.variable, var_labels)
                    specs.append(
                        ChartSpec(
                            id=f"auto_freq_{idx}",
                            source="auto",
                            chart_type="bar",
                            title=f"{lbl}分布情况",
                            x_var=ft.variable,
                            aggregation="count",
                            palette="academic_blue",
                            show_values=True,
                            legend_position="none",
                            x_label=lbl,
                            y_label="人数 (N)",
                            auto_bundle_ref=f"freq:{idx}",
                        )
                    )

        # 3. 相关矩阵热力图
        for idx, cm in enumerate(bundle.correlations):
            if len(cm.variables) >= 2:
                specs.append(
                    ChartSpec(
                        id=f"auto_corr_{idx}",
                        source="auto",
                        chart_type="corr_heatmap",
                        title="核心变量相关系数矩阵热力图",
                        y_vars=list(cm.variables),
                        palette="academic_blue",
                        show_values=True,
                        legend_position="none",
                        auto_bundle_ref=f"corr:{idx}",
                    )
                )

    # 4. 若尚未生成多指标分组柱状图且数据中含分组变量 + 2个以上维度/分数列，自动补一张论文示例同款图
    if df is not None and not df.empty and not has_multi_diff_bar:
        group_col: Optional[str] = None
        for m in mappings:
            if m.spss_name not in df.columns:
                continue
            if m.role == "demographic" or m.measure == "nominal":
                nunique = int(df[m.spss_name].dropna().nunique())
                if 2 <= nunique <= 6:
                    group_col = m.spss_name
                    break
        metric_cols = [d.name for d in dimensions if d.name in df.columns]
        if len(metric_cols) < 2:
            for m in mappings:
                if (
                    m.spss_name != group_col
                    and m.spss_name in df.columns
                    and (m.role == "score" or m.measure == "scale")
                    and m.role != "meta"
                    and pd.api.types.is_numeric_dtype(df[m.spss_name])
                    and m.spss_name not in metric_cols
                ):
                    metric_cols.append(m.spss_name)
        if group_col and len(metric_cols) >= 2:
            g_lbl = _var_label(group_col, var_labels)
            specs.insert(
                0,
                ChartSpec(
                    id="auto_dim_group",
                    source="auto",
                    chart_type="grouped_bar",
                    title=f"不同{g_lbl}在各维度上的均值对比",
                    x_var=group_col,
                    y_vars=metric_cols[:8],
                    aggregation="mean",
                    palette="academic_blue",
                    show_values=False,
                    show_error_bars=False,
                    legend_position="bottom",
                    y_label="均值",
                ),
            )

    return specs


def _render_bundle_diff_multi(
    ax: plt.Axes,
    spec: ChartSpec,
    diffs: list[DifferenceTestResult],
    var_labels: Optional[dict[str, str]],
) -> None:
    colors = PALETTES[spec.palette]
    groups = [g.group for g in diffs[0].group_stats]
    n_metrics = len(diffs)
    n_groups = len(groups)
    x = np.arange(n_metrics)
    total_w = min(0.76, 0.24 * n_groups + 0.14)
    bar_w = total_w / max(1, n_groups)

    for gi, grp_name in enumerate(groups):
        means = [d.group_stats[gi].mean for d in diffs]
        sds = [d.group_stats[gi].sd for d in diffs]
        offsets = x - total_w / 2 + (gi + 0.5) * bar_w
        yerr = sds if spec.show_error_bars else None
        bars = ax.bar(
            offsets,
            means,
            width=bar_w * 0.92,
            yerr=yerr,
            capsize=3 if spec.show_error_bars else 0,
            color=colors[gi % len(colors)],
            label=grp_name,
            zorder=3,
            error_kw={"elinewidth": 1.0, "ecolor": "#475569"},
        )
        if spec.show_values:
            _annotate_bars(ax, bars)

    x_ticks = [_var_label(d.dependent_var, var_labels) for d in diffs]
    ax.set_xticks(x)
    ax.set_xticklabels(x_ticks)
    ax.set_ylabel(spec.y_label or "平均值", fontsize=10.5, color="#1E293B")
    if spec.x_label:
        ax.set_xlabel(spec.x_label, fontsize=10.5, color="#1E293B")
    _style_thesis_axes(ax, spec.legend_position, has_legend=True)


def _render_bundle_diff_single(
    ax: plt.Axes,
    spec: ChartSpec,
    diff: DifferenceTestResult,
    var_labels: Optional[dict[str, str]],
) -> None:
    colors = PALETTES[spec.palette]
    groups = [g.group for g in diff.group_stats]
    means = [g.mean for g in diff.group_stats]
    sds = [g.sd for g in diff.group_stats]
    x = np.arange(len(groups))

    bar_colors = [colors[i % len(colors)] for i in range(len(groups))]
    yerr = sds if (spec.chart_type == "error_bar" or spec.show_error_bars) else None
    bars = ax.bar(
        x,
        means,
        width=0.48,
        yerr=yerr,
        capsize=4 if yerr is not None else 0,
        color=bar_colors,
        zorder=3,
        error_kw={"elinewidth": 1.2, "ecolor": "#334155"},
    )
    if spec.show_values:
        for b, m, sd in zip(bars, means, sds):
            y_pos = m + (sd if yerr is not None else 0.0)
            ax.text(
                b.get_x() + b.get_width() / 2.0,
                y_pos,
                f"{m:.2f}",
                ha="center",
                va="bottom",
                fontsize=9,
                color="#1E293B",
            )

    ax.set_xticks(x)
    ax.set_xticklabels(groups)
    dep_zh = _var_label(diff.dependent_var, var_labels)
    ax.set_ylabel(spec.y_label or dep_zh, fontsize=10.5, color="#1E293B")
    if spec.x_label:
        ax.set_xlabel(spec.x_label, fontsize=10.5, color="#1E293B")
    from src.exporters.docx_tables import format_sig_stars

    stars = format_sig_stars(diff.p_value)
    stat_note = f"{diff.statistic_name} = {diff.statistic:.3f}, p = {diff.p_value:.4f} {stars}".strip()
    ax.text(0.99, 0.97, stat_note, transform=ax.transAxes, ha="right", va="top", fontsize=9, color="#475569")
    _style_thesis_axes(ax, "none", has_legend=False)


def _render_bundle_freq(ax: plt.Axes, spec: ChartSpec, ft: Any) -> None:
    colors = PALETTES[spec.palette]
    cats = [r.category for r in ft.rows]
    counts = [r.count for r in ft.rows]
    pcts = [r.percent for r in ft.rows]
    x = np.arange(len(cats))
    bars = ax.bar(x, counts, width=0.5, color=colors[0], zorder=3)
    if spec.show_values:
        for b, c, p in zip(bars, counts, pcts):
            ax.text(
                b.get_x() + b.get_width() / 2.0,
                c,
                f"{c} ({p:.1f}%)",
                ha="center",
                va="bottom",
                fontsize=8.5,
                color="#334155",
            )
    ax.set_xticks(x)
    ax.set_xticklabels(cats, rotation=15 if len(cats) > 6 else 0)
    ax.set_ylabel(spec.y_label or "人数 (N)", fontsize=10.5, color="#1E293B")
    if spec.x_label:
        ax.set_xlabel(spec.x_label, fontsize=10.5, color="#1E293B")
    _style_thesis_axes(ax, "none", has_legend=False)


def _render_corr_heatmap(
    ax: "plt.Axes",
    cm: Any,
    var_labels: Optional[dict[str, str]],
) -> None:
    import matplotlib.pyplot as plt
    from src.exporters.docx_tables import format_sig_stars

    vars_list: list[str] = list(cm.variables)
    n = len(vars_list)
    mat = np.eye(n)
    pmat = np.full((n, n), np.nan)
    for i, vx in enumerate(vars_list):
        for j, vy in enumerate(vars_list):
            if i == j:
                mat[i, j] = 1.0
                continue
            r_val = cm.matrix.get(vx, {}).get(vy)
            if r_val is None:
                r_val = cm.matrix.get(vy, {}).get(vx)
            if r_val is not None:
                mat[i, j] = float(r_val)
            pv = cm.p_matrix.get(vx, {}).get(vy)
            if pv is None:
                pv = cm.p_matrix.get(vy, {}).get(vx)
            if pv is not None:
                pmat[i, j] = float(pv)

    # 下三角显示，上三角留白
    mask = np.triu(np.ones((n, n), dtype=bool), k=1)
    masked = np.ma.masked_where(mask, mat)
    cmap = plt.cm.Blues.with_extremes(bad="white")
    im = ax.imshow(masked, cmap=cmap, vmin=-0.2, vmax=1.0)
    plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

    disp = [f"{i + 1}. {_var_label(v, var_labels)}" for i, v in enumerate(vars_list)]
    ax.set_xticks(np.arange(n))
    ax.set_xticklabels([str(i + 1) for i in range(n)], fontsize=10)
    ax.set_yticks(np.arange(n))
    ax.set_yticklabels(disp, fontsize=10)

    for i in range(n):
        for j in range(i + 1):
            val = mat[i, j]
            if i == j:
                txt = "1.00"
            else:
                stars = "" if np.isnan(pmat[i, j]) else format_sig_stars(pmat[i, j])
                txt = f"{val:.3f}{stars}"
            color = "white" if val > 0.6 else "#0F172A"
            ax.text(j, i, txt, ha="center", va="center", fontsize=9.5, color=color)

    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)


def _render_df_chart(
    ax: plt.Axes,
    spec: ChartSpec,
    df: pd.DataFrame,
    var_labels: Optional[dict[str, str]],
    value_labels: Optional[dict[str, dict[Union[int, str], str]]],
) -> None:
    colors = PALETTES[spec.palette]
    ctype = spec.chart_type

    if ctype == "scatter":
        if not spec.x_var or not spec.y_vars:
            raise ValueError("散点图需要同时指定 X 轴变量与至少 1 个 Y 轴变量")
        xcol, ycol = spec.x_var, spec.y_vars[0]
        if xcol not in df.columns or ycol not in df.columns:
            raise ValueError(f"找不到变量：{xcol} 或 {ycol}")
        sub = df[[xcol, ycol] + ([spec.hue_var] if spec.hue_var and spec.hue_var in df.columns else [])].dropna()
        if sub.empty:
            raise ValueError("所选变量有效数据为空")

        has_hue = bool(spec.hue_var and spec.hue_var in df.columns)
        if has_hue:
            cats = _ordered_categories(sub[spec.hue_var], spec.hue_var, value_labels)
            for idx, (raw_v, lbl) in enumerate(cats):
                part = sub[sub[spec.hue_var] == raw_v]
                xv = pd.to_numeric(part[xcol], errors="coerce")
                yv = pd.to_numeric(part[ycol], errors="coerce")
                ax.scatter(xv, yv, alpha=0.72, s=34, color=colors[idx % len(colors)], label=lbl, zorder=3)
        else:
            xv = pd.to_numeric(sub[xcol], errors="coerce")
            yv = pd.to_numeric(sub[ycol], errors="coerce")
            ax.scatter(xv, yv, alpha=0.72, s=34, color=colors[0], zorder=3)
            if len(xv.dropna()) >= 3 and xv.nunique() > 1:
                m, b = np.polyfit(xv.dropna(), yv.loc[xv.dropna().index], 1)
                xs = np.linspace(float(xv.min()), float(xv.max()), 50)
                ax.plot(xs, m * xs + b, color="#DC2626", linewidth=1.8, linestyle="--", label="线性拟合线", zorder=4)
                has_hue = True

        ax.set_xlabel(spec.x_label or _var_label(xcol, var_labels), fontsize=10.5, color="#1E293B")
        ax.set_ylabel(spec.y_label or _var_label(ycol, var_labels), fontsize=10.5, color="#1E293B")
        _style_thesis_axes(ax, spec.legend_position, has_legend=has_hue)
        return

    if not spec.x_var or spec.x_var not in df.columns:
        raise ValueError("请选择有效的 X 轴 / 分组变量")

    xcol = spec.x_var
    x_cats = _ordered_categories(df[xcol], xcol, value_labels)
    if not x_cats:
        raise ValueError(f"分组变量 {xcol} 无有效取值")

    if ctype == "boxplot":
        if not spec.y_vars:
            raise ValueError("箱线图请至少选择 1 个数值变量")
        ycol = spec.y_vars[0]
        if ycol not in df.columns:
            raise ValueError(f"找不到变量：{ycol}")
        data_list = [
            pd.to_numeric(df.loc[df[xcol] == rv, ycol], errors="coerce").dropna().values
            for rv, _ in x_cats
        ]
        bp = ax.boxplot(data_list, patch_artist=True)
        ax.set_xticks(range(1, len(x_cats) + 1))
        ax.set_xticklabels([lbl for _, lbl in x_cats])
        for idx, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(colors[idx % len(colors)])
            patch.set_alpha(0.85)
            patch.set_edgecolor("#1E293B")
        for med_line in bp["medians"]:
            med_line.set_color("#0F172A")
            med_line.set_linewidth(1.6)
        ax.set_xlabel(spec.x_label or _var_label(xcol, var_labels), fontsize=10.5, color="#1E293B")
        ax.set_ylabel(spec.y_label or _var_label(ycol, var_labels), fontsize=10.5, color="#1E293B")
        _style_thesis_axes(ax, "none", has_legend=False)
        return

    # 1) 分组簇状柱状图（多指标按分组变量对比 —— 示例论文同款！）
    if ctype == "grouped_bar" and len(spec.y_vars) >= 2:
        valid_y = [c for c in spec.y_vars if c in df.columns]
        if not valid_y:
            raise ValueError("未找到有效的数值指标变量")
        n_metrics = len(valid_y)
        n_groups = len(x_cats)
        x = np.arange(n_metrics)
        total_w = min(0.76, 0.24 * n_groups + 0.14)
        bar_w = total_w / max(1, n_groups)

        for gi, (raw_g, g_lbl) in enumerate(x_cats):
            sub = df[df[xcol] == raw_g]
            vals, errs = [], []
            for yc in valid_y:
                v, sd = _compute_agg(sub[yc], spec.aggregation)
                vals.append(v)
                errs.append(sd)
            offsets = x - total_w / 2 + (gi + 0.5) * bar_w
            yerr = errs if spec.show_error_bars else None
            bars = ax.bar(
                offsets,
                vals,
                width=bar_w * 0.92,
                yerr=yerr,
                capsize=3 if spec.show_error_bars else 0,
                color=colors[gi % len(colors)],
                label=g_lbl,
                zorder=3,
                error_kw={"elinewidth": 1.0, "ecolor": "#475569"},
            )
            if spec.show_values:
                _annotate_bars(ax, bars, fmt="{:.0f}" if spec.aggregation == "count" else "{:.2f}")

        ax.set_xticks(x)
        ax.set_xticklabels([_var_label(yc, var_labels) for yc in valid_y], rotation=15 if n_metrics > 6 else 0)
        ax.set_ylabel(spec.y_label or _AGG_LABEL_ZH[spec.aggregation], fontsize=10.5, color="#1E293B")
        if spec.x_label:
            ax.set_xlabel(spec.x_label, fontsize=10.5, color="#1E293B")
        _style_thesis_axes(ax, spec.legend_position, has_legend=True)
        return

    # 2) 分组簇状柱状图（两分类变量交叉频数：x_var + hue_var，无连续 y_vars 或仅 1 个 y_var）
    if ctype == "grouped_bar" and spec.hue_var and spec.hue_var in df.columns:
        hcol = spec.hue_var
        h_cats = _ordered_categories(df[hcol], hcol, value_labels)
        n_x = len(x_cats)
        n_h = len(h_cats)
        x = np.arange(n_x)
        total_w = min(0.76, 0.24 * n_h + 0.14)
        bar_w = total_w / max(1, n_h)
        ycol = spec.y_vars[0] if spec.y_vars and spec.y_vars[0] in df.columns else None

        for hi, (raw_h, h_lbl) in enumerate(h_cats):
            vals, errs = [], []
            for raw_x, _ in x_cats:
                part = df[(df[xcol] == raw_x) & (df[hcol] == raw_h)]
                if ycol:
                    v, sd = _compute_agg(part[ycol], spec.aggregation)
                else:
                    v, sd = float(len(part)), 0.0
                vals.append(v)
                errs.append(sd)
            offsets = x - total_w / 2 + (hi + 0.5) * bar_w
            yerr = errs if (ycol and spec.show_error_bars) else None
            bars = ax.bar(
                offsets,
                vals,
                width=bar_w * 0.92,
                yerr=yerr,
                capsize=3 if yerr else 0,
                color=colors[hi % len(colors)],
                label=h_lbl,
                zorder=3,
            )
            if spec.show_values:
                _annotate_bars(ax, bars, fmt="{:.0f}" if (not ycol or spec.aggregation == "count") else "{:.2f}")

        ax.set_xticks(x)
        ax.set_xticklabels([xl for _, xl in x_cats])
        ax.set_xlabel(spec.x_label or _var_label(xcol, var_labels), fontsize=10.5, color="#1E293B")
        ax.set_ylabel(
            spec.y_label or (_var_label(ycol, var_labels) if ycol else "频数 (N)"),
            fontsize=10.5,
            color="#1E293B",
        )
        _style_thesis_axes(ax, spec.legend_position, has_legend=True)
        return

    # 3) 折线剖面图 / 趋势对比图
    if ctype == "line":
        valid_y = [c for c in spec.y_vars if c in df.columns]
        if not valid_y:
            raise ValueError("折线图请至少选择 1 个指标变量")
        if len(valid_y) >= 2:
            x = np.arange(len(valid_y))
            for gi, (raw_g, g_lbl) in enumerate(x_cats):
                sub = df[df[xcol] == raw_g]
                vals = [_compute_agg(sub[yc], spec.aggregation)[0] for yc in valid_y]
                c = colors[gi % len(colors)]
                ax.plot(x, vals, marker="o", linewidth=2.2, markersize=6, color=c, label=g_lbl, zorder=4)
                if spec.show_values:
                    for xi, yv in zip(x, vals):
                        ax.text(xi, yv, f"{yv:.2f}", ha="center", va="bottom", fontsize=8.5, color="#334155")
            ax.set_xticks(x)
            ax.set_xticklabels([_var_label(yc, var_labels) for yc in valid_y])
            ax.set_ylabel(spec.y_label or _AGG_LABEL_ZH[spec.aggregation], fontsize=10.5, color="#1E293B")
            _style_thesis_axes(ax, spec.legend_position, has_legend=True)
            return

        ycol = valid_y[0]
        x = np.arange(len(x_cats))
        vals = [_compute_agg(df.loc[df[xcol] == rv, ycol], spec.aggregation)[0] for rv, _ in x_cats]
        ax.plot(x, vals, marker="o", linewidth=2.2, markersize=6, color=colors[0], zorder=4)
        if spec.show_values:
            for xi, yv in zip(x, vals):
                ax.text(xi, yv, f"{yv:.2f}", ha="center", va="bottom", fontsize=8.5, color="#334155")
        ax.set_xticks(x)
        ax.set_xticklabels([xl for _, xl in x_cats])
        ax.set_xlabel(spec.x_label or _var_label(xcol, var_labels), fontsize=10.5, color="#1E293B")
        ax.set_ylabel(spec.y_label or _var_label(ycol, var_labels), fontsize=10.5, color="#1E293B")
        _style_thesis_axes(ax, "none", has_legend=False)
        return

    # 4) 单变量柱状图 / 误差线图（bar / error_bar，含兜底）
    ycol = spec.y_vars[0] if spec.y_vars and spec.y_vars[0] in df.columns else None
    x = np.arange(len(x_cats))
    vals, errs = [], []
    for rv, _ in x_cats:
        if ycol:
            v, sd = _compute_agg(df.loc[df[xcol] == rv, ycol], spec.aggregation)
        else:
            v, sd = float((df[xcol] == rv).sum()), 0.0
        vals.append(v)
        errs.append(sd)

    use_err = bool(ycol and (ctype == "error_bar" or spec.show_error_bars))
    bar_colors = [colors[i % len(colors)] for i in range(len(x_cats))] if use_err else colors[0]
    bars = ax.bar(
        x,
        vals,
        width=0.5,
        yerr=errs if use_err else None,
        capsize=4 if use_err else 0,
        color=bar_colors,
        zorder=3,
        error_kw={"elinewidth": 1.1, "ecolor": "#334155"},
    )
    if spec.show_values:
        for b, v, sd in zip(bars, vals, errs):
            y_pos = v + (sd if use_err else 0.0)
            fmt = "{:.0f}" if (not ycol or spec.aggregation == "count") else "{:.2f}"
            ax.text(b.get_x() + b.get_width() / 2.0, y_pos, fmt.format(v), ha="center", va="bottom", fontsize=8.8, color="#334155")

    ax.set_xticks(x)
    ax.set_xticklabels([xl for _, xl in x_cats], rotation=15 if len(x_cats) > 6 else 0)
    ax.set_xlabel(spec.x_label or _var_label(xcol, var_labels), fontsize=10.5, color="#1E293B")
    ax.set_ylabel(
        spec.y_label or (_var_label(ycol, var_labels) if ycol else "频数 (N)"),
        fontsize=10.5,
        color="#1E293B",
    )
    _style_thesis_axes(ax, "none", has_legend=False)


def render_statistical_chart(
    spec: ChartSpec,
    output_path: Union[str, Path],
    df: Optional[pd.DataFrame] = None,
    bundle: Optional[ParsedAnalysisBundle] = None,
    var_labels: Optional[dict[str, str]] = None,
    value_labels: Optional[dict[str, dict[Union[int, str], str]]] = None,
    dpi: int = 300,
    save_svg: bool = False,
) -> Path:
    """将 ChartSpec 渲染为 300 DPI 高清论文统计图表（可选同步导出 SVG）。"""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from src.exporters.mediation_plot import _configure_chinese_font

    _configure_chinese_font()

    is_heatmap = spec.chart_type == "corr_heatmap"
    figsize = (7.2, 5.6) if is_heatmap else (8.4, 4.4)
    fig, ax = plt.subplots(figsize=figsize, dpi=dpi)
    fig.patch.set_facecolor("white")

    try:
        ref = spec.auto_bundle_ref or ""
        if ref == "diff_multi":
            if bundle is None:
                raise ValueError("缺少统计结果包")
            diffs = [d for d in bundle.differences if len(d.group_stats) >= 2]
            if not diffs:
                raise ValueError("无可用分组差异统计结果")
            _render_bundle_diff_multi(ax, spec, diffs, var_labels)
        elif ref.startswith("diff:"):
            if bundle is None:
                raise ValueError("缺少统计结果包")
            idx = int(ref.split(":", 1)[1])
            _render_bundle_diff_single(ax, spec, bundle.differences[idx], var_labels)
        elif ref.startswith("freq:"):
            if bundle is None or bundle.descriptives is None:
                raise ValueError("缺少频数统计结果")
            idx = int(ref.split(":", 1)[1])
            _render_bundle_freq(ax, spec, bundle.descriptives.frequencies[idx])
        elif ref.startswith("corr:"):
            if bundle is None:
                raise ValueError("缺少相关分析结果")
            idx = int(ref.split(":", 1)[1])
            _render_corr_heatmap(ax, bundle.correlations[idx], var_labels)
        else:
            if df is None:
                raise ValueError("自定义图表需要原始/清洗后数据集支持")
            _render_df_chart(ax, spec, df, var_labels, value_labels)

        if spec.title:
            ax.set_title(spec.title, fontsize=12.5, fontweight="bold", color="#1E293B", pad=12)

        fig.tight_layout()
        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(out_path), dpi=dpi, bbox_inches="tight", facecolor="white")
        if save_svg:
            fig.savefig(str(out_path.with_suffix(".svg")), bbox_inches="tight", facecolor="white")
        return out_path
    finally:
        plt.close(fig)
