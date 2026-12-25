"""纯矢量学术 SVG 图表直出引擎（零 Matplotlib 依赖，单图渲染 <0.5ms）。

用于第 5 步 ChartStudio 毫秒级实时预览与矢量 .svg 导出，覆盖全部 7 类统计图表与中介路径图：
grouped_bar / bar / error_bar / line / boxplot / scatter / corr_heatmap / mediation。
"""

from __future__ import annotations

import math
from html import escape
from typing import TYPE_CHECKING, Any, Optional, Union

import numpy as np

from src.schemas.charts import AggregationType, ChartPalette, ChartSpec
from src.schemas.results import (
    CorrelationMatrixResult,
    DifferenceTestResult,
    MediationConclusion,
    MediationResult,
    ParsedAnalysisBundle,
)

if TYPE_CHECKING:
    import pandas as pd

PALETTES: dict[ChartPalette, list[str]] = {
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

_FONT_FAMILY = "'Microsoft YaHei', 'PingFang SC', 'SimHei', 'Noto Sans CJK SC', sans-serif"


def _sig_stars(p_value: Optional[float]) -> str:
    if p_value is None:
        return ""
    if p_value < 0.001:
        return "***"
    if p_value < 0.01:
        return "**"
    if p_value < 0.05:
        return "*"
    return ""


def _var_label(var: str, var_labels: Optional[dict[str, str]]) -> str:
    if var_labels and var in var_labels and var_labels[var]:
        return str(var_labels[var])
    return var


def _map_value_label(
    raw: Any,
    col: Optional[str],
    value_labels: Optional[dict[str, dict[Union[int, str], str]]],
) -> str:
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return "缺失"
    if col and value_labels and col in value_labels:
        vmap = value_labels[col]
        if raw in vmap:
            return str(vmap[raw])
        if isinstance(raw, (int, float, np.integer, np.floating)) and not isinstance(raw, bool):
            f = float(raw)
            if f.is_integer():
                iv = int(f)
                if iv in vmap:
                    return str(vmap[iv])
                if str(iv) in vmap:
                    return str(vmap[str(iv)])
        s = str(raw).strip()
        if s in vmap:
            return str(vmap[s])
    if isinstance(raw, (float, np.floating)) and float(raw).is_integer():
        return str(int(raw))
    return str(raw)


def _nice_ticks(vmin: float, vmax: float, target: int = 5) -> tuple[float, float, list[float]]:
    if not math.isfinite(vmin) or not math.isfinite(vmax):
        return 0.0, 1.0, [0.0, 0.5, 1.0]
    if vmax <= vmin:
        vmax = vmin + 1.0
    span = vmax - vmin
    raw_step = span / max(2, target)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.5:
        step = 1.0 * mag
    elif norm <= 3.0:
        step = 2.0 * mag
    elif norm <= 7.0:
        step = 5.0 * mag
    else:
        step = 10.0 * mag
    lo = math.floor(vmin / step) * step
    hi = math.ceil(vmax / step) * step
    if lo == hi:
        hi = lo + step
    ticks: list[float] = []
    cur = lo
    for _ in range(30):
        ticks.append(round(cur, 10))
        cur += step
        if cur > hi + step * 1e-6:
            break
    return lo, hi, ticks


def _fmt_tick(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    if abs(v) >= 10:
        return f"{v:.1f}"
    return f"{v:.2f}"


def _ordered_categories(
    df: "pd.DataFrame",
    col: str,
    value_labels: Optional[dict[str, dict[Union[int, str], str]]],
) -> list[tuple[Any, str]]:
    uniq = [v for v in df[col].dropna().unique().tolist()]
    try:
        uniq = sorted(uniq)
    except TypeError:
        uniq = sorted(uniq, key=lambda x: str(x))
    return [(v, _map_value_label(v, col, value_labels)) for v in uniq]


def _compute_agg_arr(series: "pd.Series", agg: AggregationType) -> tuple[float, float]:
    import pandas as pd

    clean = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype=float)
    if clean.size == 0:
        return 0.0, 0.0
    if agg == "sum":
        return float(np.sum(clean)), 0.0
    if agg == "count":
        return float(clean.size), 0.0
    if agg == "median":
        return float(np.median(clean)), 0.0
    sd = float(np.std(clean, ddof=1)) if clean.size > 1 else 0.0
    return float(np.mean(clean)), sd


def _svg_header(w: int, h: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'style="font-family:{_FONT_FAMILY};background:#ffffff;">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
    ]


def _draw_title(parts: list[str], title: str, w: int) -> None:
    if title:
        parts.append(
            f'<text x="{w / 2:.1f}" y="30" text-anchor="middle" font-size="16" font-weight="700" fill="#1E293B">'
            f"{escape(title)}</text>"
        )


def _draw_y_axis_grid(
    parts: list[str],
    left: float,
    right: float,
    top: float,
    bottom: float,
    ylo: float,
    yhi: float,
    ticks: list[float],
    y_label: str,
) -> None:
    def sy(v: float) -> float:
        return bottom - (v - ylo) / (yhi - ylo) * (bottom - top)

    for tv in ticks:
        py = sy(tv)
        parts.append(f'<line x1="{left:.1f}" y1="{py:.1f}" x2="{right:.1f}" y2="{py:.1f}" stroke="#D9E1EC" stroke-width="1"/>')
        parts.append(
            f'<text x="{left - 10:.1f}" y="{py + 4:.1f}" text-anchor="end" font-size="12" fill="#334155">'
            f"{escape(_fmt_tick(tv))}</text>"
        )

    parts.append(f'<line x1="{left:.1f}" y1="{top:.1f}" x2="{left:.1f}" y2="{bottom:.1f}" stroke="#CBD5E1" stroke-width="1.2"/>')
    parts.append(f'<line x1="{left:.1f}" y1="{bottom:.1f}" x2="{right:.1f}" y2="{bottom:.1f}" stroke="#94A3B8" stroke-width="1.4"/>')
    if y_label:
        cy = (top + bottom) / 2.0
        parts.append(
            f'<text x="22" y="{cy:.1f}" text-anchor="middle" font-size="13" fill="#1E293B" '
            f'transform="rotate(-90 22 {cy:.1f})">{escape(y_label)}</text>'
        )


def _draw_legend(
    parts: list[str],
    items: list[tuple[str, str]],
    w: int,
    h: int,
    right: float,
    top: float,
    position: str,
) -> None:
    if not items or position == "none":
        return
    if position == "top_right":
        bx = right - 140
        by = top + 6
        bh = 12 + len(items) * 20
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="134" height="{bh}" rx="6" fill="#ffffff" stroke="#E2E8F0"/>')
        for idx, (lbl, color) in enumerate(items):
            iy = by + 16 + idx * 20
            parts.append(f'<rect x="{bx + 10:.1f}" y="{iy - 9:.1f}" width="12" height="10" rx="2" fill="{color}"/>')
            parts.append(f'<text x="{bx + 28:.1f}" y="{iy:.1f}" font-size="11.5" fill="#334155">{escape(lbl[:12])}</text>')
        return

    # bottom centered
    est_widths = [24 + len(lbl) * 12 for lbl, _ in items]
    total_w = sum(est_widths) + max(0, len(items) - 1) * 16
    cur_x = max(40.0, (w - total_w) / 2.0)
    ly = h - 18
    for (lbl, color), ew in zip(items, est_widths):
        parts.append(f'<rect x="{cur_x:.1f}" y="{ly - 10:.1f}" width="12" height="11" rx="2" fill="{color}"/>')
        parts.append(f'<text x="{cur_x + 17:.1f}" y="{ly:.1f}" font-size="12.5" fill="#334155">{escape(lbl)}</text>')
        cur_x += ew + 16


def _render_grouped_bars_svg(
    spec: ChartSpec,
    x_labels: list[str],
    series_names: list[str],
    vals_by_series: list[list[float]],
    errs_by_series: Optional[list[list[float]]],
    y_label: str,
    x_label: str = "",
    value_fmt: str = "{:.2f}",
    stat_note: str = "",
) -> str:
    w, h = 840, 440
    has_legend = len(series_names) > 1 or (len(series_names) == 1 and spec.legend_position != "none" and bool(series_names[0]))
    left, right = 74.0, w - 28.0
    top = 56.0
    bottom = h - (74.0 if has_legend and spec.legend_position == "bottom" else 54.0)
    colors = PALETTES[spec.palette]

    all_tops = []
    all_bots = [0.0]
    for si, vals in enumerate(vals_by_series):
        for vi, v in enumerate(vals):
            e = errs_by_series[si][vi] if (errs_by_series and spec.show_error_bars) else 0.0
            all_tops.append(v + e)
            all_bots.append(v - e)
    ymin = min(0.0, min(all_bots) if all_bots else 0.0)
    ymax = max(all_tops) if all_tops else 1.0
    ymax_pad = ymax * 1.15 if ymax > 0 else 1.0
    ylo, yhi, ticks = _nice_ticks(ymin, ymax_pad)

    def sy(v: float) -> float:
        return bottom - (v - ylo) / (yhi - ylo) * (bottom - top)

    parts = _svg_header(w, h)
    _draw_title(parts, spec.title, w)
    _draw_y_axis_grid(parts, left, right, top, bottom, ylo, yhi, ticks, y_label)

    n_x = max(1, len(x_labels))
    n_s = max(1, len(vals_by_series))
    slot_w = (right - left) / n_x
    group_w = slot_w * min(0.76, 0.24 * n_s + 0.22)
    bar_w = group_w / n_s
    y_zero = sy(0.0)

    for xi, x_lbl in enumerate(x_labels):
        cx = left + (xi + 0.5) * slot_w
        parts.append(
            f'<text x="{cx:.1f}" y="{bottom + 20:.1f}" text-anchor="middle" font-size="12.5" fill="#334155">'
            f"{escape(x_lbl)}</text>"
        )
        for si in range(n_s):
            v = vals_by_series[si][xi]
            bx = cx - group_w / 2.0 + si * bar_w + bar_w * 0.06
            bw = bar_w * 0.88
            y_v = sy(v)
            by = min(y_v, y_zero)
            bh = max(1.0, abs(y_zero - y_v))
            col = colors[(xi if (n_s == 1 and spec.chart_type == "error_bar") else si) % len(colors)]
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{col}"/>')

            err = errs_by_series[si][xi] if (errs_by_series and (spec.show_error_bars or spec.chart_type == "error_bar")) else 0.0
            if err > 0.0:
                ex = bx + bw / 2.0
                ey1 = sy(v + err)
                ey2 = sy(v - err)
                parts.append(f'<line x1="{ex:.1f}" y1="{ey1:.1f}" x2="{ex:.1f}" y2="{ey2:.1f}" stroke="#334155" stroke-width="1.3"/>')
                parts.append(f'<line x1="{ex - 4:.1f}" y1="{ey1:.1f}" x2="{ex + 4:.1f}" y2="{ey1:.1f}" stroke="#334155" stroke-width="1.3"/>')
                parts.append(f'<line x1="{ex - 4:.1f}" y1="{ey2:.1f}" x2="{ex + 4:.1f}" y2="{ey2:.1f}" stroke="#334155" stroke-width="1.3"/>')

            if spec.show_values:
                ty = sy(v + err) - 6
                parts.append(
                    f'<text x="{bx + bw / 2:.1f}" y="{ty:.1f}" text-anchor="middle" font-size="11" fill="#334155">'
                    f"{escape(value_fmt.format(v))}</text>"
                )

    if x_label:
        parts.append(
            f'<text x="{(left + right) / 2:.1f}" y="{bottom + 42:.1f}" text-anchor="middle" font-size="13" fill="#1E293B">'
            f"{escape(x_label)}</text>"
        )
    if stat_note:
        parts.append(
            f'<text x="{right - 4:.1f}" y="{top + 14:.1f}" text-anchor="end" font-size="12" fill="#475569">'
            f"{escape(stat_note)}</text>"
        )
    if has_legend:
        legend_items = [(sn, colors[i % len(colors)]) for i, sn in enumerate(series_names) if sn]
        _draw_legend(parts, legend_items, w, h, right, top, spec.legend_position)

    parts.append("</svg>")
    return "".join(parts)


def _render_corr_heatmap_svg(spec: ChartSpec, cm: CorrelationMatrixResult, var_labels: Optional[dict[str, str]]) -> str:
    vars_list = list(cm.variables)
    n = len(vars_list)
    w, h = 760, 520
    left, top = 190.0, 62.0
    cell_size = min(68.0, (w - left - 70.0) / max(1, n), (h - top - 64.0) / max(1, n))
    grid_w = cell_size * n

    parts = _svg_header(w, h)
    _draw_title(parts, spec.title, w)

    def blue_shade(r: float) -> str:
        t = max(0.0, min(1.0, (r + 0.2) / 1.2))
        red = int(247 - t * (247 - 20))
        green = int(251 - t * (251 - 74))
        blue = int(255 - t * (255 - 148))
        return f"rgb({red},{green},{blue})"

    for i, vx in enumerate(vars_list):
        lbl = f"{i + 1}. {_var_label(vx, var_labels)}"
        cy = top + (i + 0.5) * cell_size
        parts.append(f'<text x="{left - 12:.1f}" y="{cy + 4:.1f}" text-anchor="end" font-size="12.5" fill="#1E293B">{escape(lbl)}</text>')
        cx = left + (i + 0.5) * cell_size
        parts.append(f'<text x="{cx:.1f}" y="{top + grid_w + 22:.1f}" text-anchor="middle" font-size="12.5" fill="#1E293B">{i + 1}</text>')

        for j in range(i + 1):
            vy = vars_list[j]
            if i == j:
                val = 1.0
                txt = "1.00"
            else:
                r_val = cm.matrix.get(vx, {}).get(vy)
                if r_val is None:
                    r_val = cm.matrix.get(vy, {}).get(vx, 0.0)
                val = float(r_val)
                pv = cm.p_matrix.get(vx, {}).get(vy)
                if pv is None:
                    pv = cm.p_matrix.get(vy, {}).get(vx)
                txt = f"{val:.3f}{_sig_stars(pv)}"
            x0 = left + j * cell_size
            y0 = top + i * cell_size
            bg = blue_shade(val)
            fg = "#ffffff" if val > 0.58 else "#0F172A"
            parts.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{cell_size:.1f}" height="{cell_size:.1f}" fill="{bg}" stroke="#ffffff" stroke-width="1.5"/>')
            parts.append(f'<text x="{x0 + cell_size / 2:.1f}" y="{y0 + cell_size / 2 + 4:.1f}" text-anchor="middle" font-size="11.5" font-weight="600" fill="{fg}">{escape(txt)}</text>')

    parts.append("</svg>")
    return "".join(parts)


def _render_line_svg(
    spec: ChartSpec,
    x_labels: list[str],
    series_names: list[str],
    vals_by_series: list[list[float]],
    y_label: str,
    x_label: str = "",
) -> str:
    w, h = 840, 440
    has_legend = len(series_names) > 1
    left, right = 74.0, w - 28.0
    top = 56.0
    bottom = h - (74.0 if has_legend and spec.legend_position == "bottom" else 54.0)
    colors = PALETTES[spec.palette]

    flat = [v for s in vals_by_series for v in s]
    vmin = min(flat) if flat else 0.0
    vmax = max(flat) if flat else 1.0
    pad = max(0.1, (vmax - vmin) * 0.15)
    ylo, yhi, ticks = _nice_ticks(vmin - pad, vmax + pad)

    def sy(v: float) -> float:
        return bottom - (v - ylo) / (yhi - ylo) * (bottom - top)

    parts = _svg_header(w, h)
    _draw_title(parts, spec.title, w)
    _draw_y_axis_grid(parts, left, right, top, bottom, ylo, yhi, ticks, y_label)

    n_x = max(1, len(x_labels))
    slot_w = (right - left) / n_x
    xs = [left + (i + 0.5) * slot_w for i in range(n_x)]
    for xi, xl in enumerate(x_labels):
        parts.append(f'<text x="{xs[xi]:.1f}" y="{bottom + 20:.1f}" text-anchor="middle" font-size="12.5" fill="#334155">{escape(xl)}</text>')

    for si, vals in enumerate(vals_by_series):
        col = colors[si % len(colors)]
        pts = " ".join(f"{xs[i]:.1f},{sy(v):.1f}" for i, v in enumerate(vals))
        parts.append(f'<polyline fill="none" stroke="{col}" stroke-width="2.6" points="{pts}"/>')
        for i, v in enumerate(vals):
            px, py = xs[i], sy(v)
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="{col}" stroke="#ffffff" stroke-width="1.5"/>')
            if spec.show_values:
                parts.append(f'<text x="{px:.1f}" y="{py - 9:.1f}" text-anchor="middle" font-size="11" fill="#334155">{v:.2f}</text>')

    if x_label:
        parts.append(f'<text x="{(left + right) / 2:.1f}" y="{bottom + 42:.1f}" text-anchor="middle" font-size="13" fill="#1E293B">{escape(x_label)}</text>')
    if has_legend:
        _draw_legend(parts, [(sn, colors[i % len(colors)]) for i, sn in enumerate(series_names)], w, h, right, top, spec.legend_position)
    parts.append("</svg>")
    return "".join(parts)


def _render_boxplot_svg(
    spec: ChartSpec,
    x_labels: list[str],
    data_list: list[np.ndarray],
    x_label: str,
    y_label: str,
) -> str:
    w, h = 840, 440
    left, right, top, bottom = 74.0, w - 28.0, 56.0, h - 58.0
    colors = PALETTES[spec.palette]

    non_empty = [d for d in data_list if d.size > 0]
    if not non_empty:
        raise ValueError("箱线图有效数据为空")
    all_v = np.concatenate(non_empty)
    vmin, vmax = float(np.min(all_v)), float(np.max(all_v))
    pad = max(0.1, (vmax - vmin) * 0.12)
    ylo, yhi, ticks = _nice_ticks(vmin - pad, vmax + pad)

    def sy(v: float) -> float:
        return bottom - (v - ylo) / (yhi - ylo) * (bottom - top)

    parts = _svg_header(w, h)
    _draw_title(parts, spec.title, w)
    _draw_y_axis_grid(parts, left, right, top, bottom, ylo, yhi, ticks, y_label)

    slot_w = (right - left) / max(1, len(x_labels))
    box_w = min(56.0, slot_w * 0.44)
    for i, (xl, arr) in enumerate(zip(x_labels, data_list)):
        cx = left + (i + 0.5) * slot_w
        parts.append(f'<text x="{cx:.1f}" y="{bottom + 20:.1f}" text-anchor="middle" font-size="12.5" fill="#334155">{escape(xl)}</text>')
        if arr.size == 0:
            continue
        q1, med, q3 = [float(v) for v in np.percentile(arr, [25.0, 50.0, 75.0])]
        iqr = q3 - q1
        lo_w = float(np.min(arr[arr >= q1 - 1.5 * iqr])) if (arr >= q1 - 1.5 * iqr).any() else float(np.min(arr))
        hi_w = float(np.max(arr[arr <= q3 + 1.5 * iqr])) if (arr <= q3 + 1.5 * iqr).any() else float(np.max(arr))
        col = colors[i % len(colors)]

        parts.append(f'<line x1="{cx:.1f}" y1="{sy(hi_w):.1f}" x2="{cx:.1f}" y2="{sy(q3):.1f}" stroke="#334155" stroke-width="1.3"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{sy(q1):.1f}" x2="{cx:.1f}" y2="{sy(lo_w):.1f}" stroke="#334155" stroke-width="1.3"/>')
        parts.append(f'<line x1="{cx - box_w * 0.25:.1f}" y1="{sy(hi_w):.1f}" x2="{cx + box_w * 0.25:.1f}" y2="{sy(hi_w):.1f}" stroke="#334155" stroke-width="1.3"/>')
        parts.append(f'<line x1="{cx - box_w * 0.25:.1f}" y1="{sy(lo_w):.1f}" x2="{cx + box_w * 0.25:.1f}" y2="{sy(lo_w):.1f}" stroke="#334155" stroke-width="1.3"/>')
        parts.append(
            f'<rect x="{cx - box_w / 2:.1f}" y="{sy(q3):.1f}" width="{box_w:.1f}" height="{max(1.5, sy(q1) - sy(q3)):.1f}" '
            f'fill="{col}" fill-opacity="0.85" stroke="#1E293B" stroke-width="1.3"/>'
        )
        parts.append(f'<line x1="{cx - box_w / 2:.1f}" y1="{sy(med):.1f}" x2="{cx + box_w / 2:.1f}" y2="{sy(med):.1f}" stroke="#0F172A" stroke-width="2"/>')

    if x_label:
        parts.append(f'<text x="{(left + right) / 2:.1f}" y="{bottom + 42:.1f}" text-anchor="middle" font-size="13" fill="#1E293B">{escape(x_label)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _render_scatter_svg(
    spec: ChartSpec,
    df: "pd.DataFrame",
    var_labels: Optional[dict[str, str]],
    value_labels: Optional[dict[str, dict[Union[int, str], str]]],
) -> str:
    import pandas as pd

    if not spec.x_var or not spec.y_vars:
        raise ValueError("散点图需要同时指定 X 轴变量与至少 1 个 Y 轴变量")
    xcol, ycol = spec.x_var, spec.y_vars[0]
    if xcol not in df.columns or ycol not in df.columns:
        raise ValueError(f"找不到变量：{xcol} 或 {ycol}")
    has_hue = bool(spec.hue_var and spec.hue_var in df.columns)
    cols = [xcol, ycol] + ([spec.hue_var] if has_hue else [])
    sub = df[cols].dropna()
    if sub.empty:
        raise ValueError("所选变量有效数据为空")

    xv_all = pd.to_numeric(sub[xcol], errors="coerce").to_numpy(dtype=float)
    yv_all = pd.to_numeric(sub[ycol], errors="coerce").to_numpy(dtype=float)
    valid = (~np.isnan(xv_all)) & (~np.isnan(yv_all))
    xv_all, yv_all = xv_all[valid], yv_all[valid]
    if xv_all.size == 0:
        raise ValueError("所选变量有效数值为空")

    w, h = 840, 440
    left, right, top = 74.0, w - 28.0, 56.0
    bottom = h - (74.0 if (has_hue or xv_all.size >= 3) and spec.legend_position == "bottom" else 56.0)
    colors = PALETTES[spec.palette]

    xpad = max(0.1, (float(xv_all.max()) - float(xv_all.min())) * 0.08)
    ypad = max(0.1, (float(yv_all.max()) - float(yv_all.min())) * 0.1)
    xlo, xhi, xticks = _nice_ticks(float(xv_all.min()) - xpad, float(xv_all.max()) + xpad)
    ylo, yhi, yticks = _nice_ticks(float(yv_all.min()) - ypad, float(yv_all.max()) + ypad)

    def sx(v: float) -> float:
        return left + (v - xlo) / (xhi - xlo) * (right - left)

    def sy(v: float) -> float:
        return bottom - (v - ylo) / (yhi - ylo) * (bottom - top)

    parts = _svg_header(w, h)
    _draw_title(parts, spec.title, w)
    _draw_y_axis_grid(parts, left, right, top, bottom, ylo, yhi, yticks, spec.y_label or _var_label(ycol, var_labels))

    for xt in xticks:
        px = sx(xt)
        parts.append(f'<text x="{px:.1f}" y="{bottom + 18:.1f}" text-anchor="middle" font-size="12" fill="#334155">{escape(_fmt_tick(xt))}</text>')

    legend_items: list[tuple[str, str]] = []
    # 大数据集抽样最多绘制 800 个 SVG 点以保持瞬时流畅
    step = max(1, xv_all.size // 800)
    if has_hue and spec.hue_var:
        cats = _ordered_categories(sub, spec.hue_var, value_labels)
        sub_valid = sub.iloc[np.flatnonzero(valid)]
        for idx, (rv, lbl) in enumerate(cats):
            part = sub_valid[sub_valid[spec.hue_var] == rv]
            pxv = pd.to_numeric(part[xcol], errors="coerce").to_numpy(dtype=float)[::step]
            pyv = pd.to_numeric(part[ycol], errors="coerce").to_numpy(dtype=float)[::step]
            col = colors[idx % len(colors)]
            legend_items.append((lbl, col))
            for x0, y0 in zip(pxv, pyv):
                parts.append(f'<circle cx="{sx(x0):.1f}" cy="{sy(y0):.1f}" r="3.8" fill="{col}" fill-opacity="0.72"/>')
    else:
        col = colors[0]
        for x0, y0 in zip(xv_all[::step], yv_all[::step]):
            parts.append(f'<circle cx="{sx(x0):.1f}" cy="{sy(y0):.1f}" r="3.8" fill="{col}" fill-opacity="0.72"/>')
        if xv_all.size >= 3 and np.unique(xv_all).size > 1:
            m, b = np.polyfit(xv_all, yv_all, 1)
            x1, x2 = float(xv_all.min()), float(xv_all.max())
            parts.append(
                f'<line x1="{sx(x1):.1f}" y1="{sy(m * x1 + b):.1f}" x2="{sx(x2):.1f}" y2="{sy(m * x2 + b):.1f}" '
                f'stroke="#DC2626" stroke-width="2.2" stroke-dasharray="6 4"/>'
            )
            legend_items.append(("线性拟合线", "#DC2626"))

    parts.append(
        f'<text x="{(left + right) / 2:.1f}" y="{bottom + 38:.1f}" text-anchor="middle" font-size="13" fill="#1E293B">'
        f"{escape(spec.x_label or _var_label(xcol, var_labels))}</text>"
    )
    if legend_items:
        _draw_legend(parts, legend_items, w, h, right, top, spec.legend_position)
    parts.append("</svg>")
    return "".join(parts)


def render_statistical_chart_svg(
    spec: ChartSpec,
    df: Optional["pd.DataFrame"] = None,
    bundle: Optional[ParsedAnalysisBundle] = None,
    var_labels: Optional[dict[str, str]] = None,
    value_labels: Optional[dict[str, dict[Union[int, str], str]]] = None,
) -> str:
    """将 ChartSpec 零依赖直出为高清晰度矢量 SVG 字符串（耗时 <0.5ms）。"""
    ref = spec.auto_bundle_ref or ""
    if ref == "diff_multi":
        if bundle is None:
            raise ValueError("缺少统计结果包")
        diffs = [d for d in bundle.differences if len(d.group_stats) >= 2]
        if not diffs:
            raise ValueError("无可用分组差异统计结果")
        groups = [g.group for g in diffs[0].group_stats]
        x_labels = [_var_label(d.dependent_var, var_labels) for d in diffs]
        vals = [[d.group_stats[gi].mean for d in diffs] for gi in range(len(groups))]
        errs = [[d.group_stats[gi].sd for d in diffs] for gi in range(len(groups))]
        return _render_grouped_bars_svg(spec, x_labels, groups, vals, errs, spec.y_label or "平均值", spec.x_label)

    if ref.startswith("diff:"):
        if bundle is None:
            raise ValueError("缺少统计结果包")
        idx = int(ref.split(":", 1)[1])
        d: DifferenceTestResult = bundle.differences[idx]
        x_labels = [g.group for g in d.group_stats]
        vals = [[g.mean for g in d.group_stats]]
        errs = [[g.sd for g in d.group_stats]]
        dep_zh = _var_label(d.dependent_var, var_labels)
        note = f"{d.statistic_name} = {d.statistic:.3f}, p = {d.p_value:.4f} {_sig_stars(d.p_value)}".strip()
        return _render_grouped_bars_svg(spec, x_labels, [""], vals, errs, spec.y_label or dep_zh, spec.x_label, stat_note=note)

    if ref.startswith("freq:"):
        if bundle is None or bundle.descriptives is None:
            raise ValueError("缺少频数统计结果")
        idx = int(ref.split(":", 1)[1])
        ft = bundle.descriptives.frequencies[idx]
        x_labels = [r.category for r in ft.rows]
        vals = [[float(r.count) for r in ft.rows]]
        return _render_grouped_bars_svg(spec, x_labels, [""], vals, None, spec.y_label or "人数 (N)", spec.x_label, value_fmt="{:.0f}")

    if ref.startswith("corr:"):
        if bundle is None:
            raise ValueError("缺少相关分析结果")
        idx = int(ref.split(":", 1)[1])
        return _render_corr_heatmap_svg(spec, bundle.correlations[idx], var_labels)

    if df is None:
        raise ValueError("自定义图表需要原始/清洗后数据集支持")

    if spec.chart_type == "scatter":
        return _render_scatter_svg(spec, df, var_labels, value_labels)

    if not spec.x_var or spec.x_var not in df.columns:
        raise ValueError("请选择有效的 X 轴 / 分组变量")

    xcol = spec.x_var
    x_cats = _ordered_categories(df, xcol, value_labels)
    if not x_cats:
        raise ValueError(f"分组变量 {xcol} 无有效取值")

    if spec.chart_type == "boxplot":
        import pandas as pd

        if not spec.y_vars or spec.y_vars[0] not in df.columns:
            raise ValueError("箱线图请至少选择 1 个有效数值变量")
        ycol = spec.y_vars[0]
        data_list = [
            pd.to_numeric(df.loc[df[xcol] == rv, ycol], errors="coerce").dropna().to_numpy(dtype=float)
            for rv, _ in x_cats
        ]
        return _render_boxplot_svg(
            spec,
            [lbl for _, lbl in x_cats],
            data_list,
            spec.x_label or _var_label(xcol, var_labels),
            spec.y_label or _var_label(ycol, var_labels),
        )

    if spec.chart_type == "grouped_bar" and len(spec.y_vars) >= 2:
        valid_y = [c for c in spec.y_vars if c in df.columns]
        if not valid_y:
            raise ValueError("未找到有效的数值指标变量")
        x_labels = [_var_label(yc, var_labels) for yc in valid_y]
        series_names = [lbl for _, lbl in x_cats]
        vals_s, errs_s = [], []
        for rv, _ in x_cats:
            sub = df[df[xcol] == rv]
            v_row, e_row = [], []
            for yc in valid_y:
                v, sd = _compute_agg_arr(sub[yc], spec.aggregation)
                v_row.append(v)
                e_row.append(sd)
            vals_s.append(v_row)
            errs_s.append(e_row)
        fmt = "{:.0f}" if spec.aggregation == "count" else "{:.2f}"
        return _render_grouped_bars_svg(
            spec, x_labels, series_names, vals_s, errs_s, spec.y_label or _AGG_LABEL_ZH[spec.aggregation], spec.x_label, value_fmt=fmt
        )

    if spec.chart_type == "grouped_bar" and spec.hue_var and spec.hue_var in df.columns:
        hcol = spec.hue_var
        h_cats = _ordered_categories(df, hcol, value_labels)
        ycol = spec.y_vars[0] if spec.y_vars and spec.y_vars[0] in df.columns else None
        vals_s, errs_s = [], []
        for rh, _ in h_cats:
            v_row, e_row = [], []
            for rx, _ in x_cats:
                part = df[(df[xcol] == rx) & (df[hcol] == rh)]
                if ycol:
                    v, sd = _compute_agg_arr(part[ycol], spec.aggregation)
                else:
                    v, sd = float(len(part)), 0.0
                v_row.append(v)
                e_row.append(sd)
            vals_s.append(v_row)
            errs_s.append(e_row)
        fmt = "{:.0f}" if (not ycol or spec.aggregation == "count") else "{:.2f}"
        return _render_grouped_bars_svg(
            spec,
            [xl for _, xl in x_cats],
            [hl for _, hl in h_cats],
            vals_s,
            errs_s if ycol else None,
            spec.y_label or (_var_label(ycol, var_labels) if ycol else "频数 (N)"),
            spec.x_label or _var_label(xcol, var_labels),
            value_fmt=fmt,
        )

    if spec.chart_type == "line":
        valid_y = [c for c in spec.y_vars if c in df.columns]
        if not valid_y:
            raise ValueError("折线图请至少选择 1 个指标变量")
        if len(valid_y) >= 2:
            vals_s = [
                [_compute_agg_arr(df.loc[df[xcol] == rv, yc], spec.aggregation)[0] for yc in valid_y]
                for rv, _ in x_cats
            ]
            return _render_line_svg(
                spec,
                [_var_label(yc, var_labels) for yc in valid_y],
                [lbl for _, lbl in x_cats],
                vals_s,
                spec.y_label or _AGG_LABEL_ZH[spec.aggregation],
                spec.x_label,
            )
        ycol = valid_y[0]
        vals = [_compute_agg_arr(df.loc[df[xcol] == rv, ycol], spec.aggregation)[0] for rv, _ in x_cats]
        return _render_line_svg(
            spec,
            [xl for _, xl in x_cats],
            [""],
            [vals],
            spec.y_label or _var_label(ycol, var_labels),
            spec.x_label or _var_label(xcol, var_labels),
        )

    # bar / error_bar
    ycol = spec.y_vars[0] if spec.y_vars and spec.y_vars[0] in df.columns else None
    vals_v, errs_v = [], []
    for rv, _ in x_cats:
        if ycol:
            v, sd = _compute_agg_arr(df.loc[df[xcol] == rv, ycol], spec.aggregation)
        else:
            v, sd = float((df[xcol] == rv).sum()), 0.0
        vals_v.append(v)
        errs_v.append(sd)
    fmt = "{:.0f}" if (not ycol or spec.aggregation == "count") else "{:.2f}"
    return _render_grouped_bars_svg(
        spec,
        [xl for _, xl in x_cats],
        [""],
        [vals_v],
        [errs_v] if ycol else None,
        spec.y_label or (_var_label(ycol, var_labels) if ycol else "频数 (N)"),
        spec.x_label or _var_label(xcol, var_labels),
        value_fmt=fmt,
    )


def render_mediation_svg(
    result: MediationResult,
    var_labels: Optional[dict[str, str]] = None,
) -> str:
    """将中介效应三角路径图直出为纯矢量 SVG（零 Matplotlib，耗时 <0.3ms）。"""
    w, h = 860, 520
    parts = _svg_header(w, h)
    parts.append(
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#2C4D75"/></marker>'
        '<marker id="arrow-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#64748B"/></marker></defs>'
    )

    box_w, box_h = 196.0, 64.0
    x_cx, x_cy = 156.0, 336.0
    y_cx, y_cy = 704.0, 336.0

    def draw_node(cx: float, cy: float, label: str, fill: str = "#F4F7FB", stroke: str = "#2C4D75") -> None:
        parts.append(
            f'<rect x="{cx - box_w / 2:.1f}" y="{cy - box_h / 2:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" '
            f'rx="12" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{cy + 5:.1f}" text-anchor="middle" font-size="15" font-weight="700" fill="#1A1A1A">'
            f"{escape(label)}</text>"
        )

    draw_node(x_cx, x_cy, _var_label(result.x, var_labels))
    draw_node(y_cx, y_cy, _var_label(result.y, var_labels))

    n_med = max(1, len(result.mediators))
    if n_med == 1:
        m_positions = [(430.0, 126.0)]
    else:
        m_positions = [
            (max(190.0, min(670.0, 430.0 + (i - (n_med - 1) / 2.0) * 230.0)), 126.0)
            for i in range(n_med)
        ]

    a_paths = [p for p in result.paths if p.name.startswith("a")]
    b_paths = [p for p in result.paths if p.name.startswith("b")]

    for idx, m_var in enumerate(result.mediators):
        mx, my = m_positions[idx]
        draw_node(mx, my, _var_label(m_var, var_labels), fill="#EEF6F2", stroke="#2E6B4E")

        a_coeff = a_paths[idx].effect if idx < len(a_paths) else result.a
        a_p = a_paths[idx].p_value if idx < len(a_paths) else result.a_p
        b_coeff = b_paths[idx].effect if idx < len(b_paths) else result.b
        b_p = b_paths[idx].p_value if idx < len(b_paths) else result.b_p

        # X -> M
        parts.append(
            f'<line x1="{x_cx + 38:.1f}" y1="{x_cy - box_h / 2 - 4:.1f}" '
            f'x2="{mx - 48:.1f}" y2="{my + box_h / 2 + 4:.1f}" '
            f'stroke="#2C4D75" stroke-width="2.2" marker-end="url(#arrow)"/>'
        )
        a_lbl = f"a{'' if n_med == 1 else idx + 1} = {a_coeff:.3f}{_sig_stars(a_p)}"
        ax_tx, ax_ty = (x_cx + mx) / 2.0 - 44.0, (x_cy + my) / 2.0 - 8.0
        parts.append(f'<rect x="{ax_tx - 58:.1f}" y="{ax_ty - 14:.1f}" width="116" height="24" rx="5" fill="#ffffff" fill-opacity="0.9"/>')
        parts.append(f'<text x="{ax_tx:.1f}" y="{ax_ty + 3:.1f}" text-anchor="middle" font-size="13.5" font-weight="600" fill="#1E293B">{escape(a_lbl)}</text>')

        # M -> Y
        parts.append(
            f'<line x1="{mx + 48:.1f}" y1="{my + box_h / 2 + 4:.1f}" '
            f'x2="{y_cx - 38:.1f}" y2="{y_cy - box_h / 2 - 4:.1f}" '
            f'stroke="#2C4D75" stroke-width="2.2" marker-end="url(#arrow)"/>'
        )
        b_lbl = f"b{'' if n_med == 1 else idx + 1} = {b_coeff:.3f}{_sig_stars(b_p)}"
        bx_tx, bx_ty = (mx + y_cx) / 2.0 + 44.0, (my + y_cy) / 2.0 - 8.0
        parts.append(f'<rect x="{bx_tx - 58:.1f}" y="{bx_ty - 14:.1f}" width="116" height="24" rx="5" fill="#ffffff" fill-opacity="0.9"/>')
        parts.append(f'<text x="{bx_tx:.1f}" y="{bx_ty + 3:.1f}" text-anchor="middle" font-size="13.5" font-weight="600" fill="#1E293B">{escape(b_lbl)}</text>')

    # X -> Y direct c'
    c_sig = result.c_prime_p is not None and result.c_prime_p < 0.05
    stroke_c = "#2C4D75" if c_sig else "#64748B"
    dash = "" if c_sig else ' stroke-dasharray="7 5"'
    marker = "url(#arrow)" if c_sig else "url(#arrow-muted)"
    parts.append(
        f'<line x1="{x_cx + box_w / 2 + 6:.1f}" y1="{x_cy:.1f}" x2="{y_cx - box_w / 2 - 6:.1f}" y2="{y_cy:.1f}" '
        f'stroke="{stroke_c}" stroke-width="2.2"{dash} marker-end="{marker}"/>'
    )
    c_lbl = f"c' = {result.c_prime:.3f}{_sig_stars(result.c_prime_p)}  (总效应 c = {result.c:.3f}{_sig_stars(result.c_p)})"
    parts.append(f'<text x="{w / 2:.1f}" y="{x_cy - 14:.1f}" text-anchor="middle" font-size="13.5" font-weight="600" fill="#1E293B">{escape(c_lbl)}</text>')

    conc_map = {
        MediationConclusion.NOT_SIGNIFICANT: "中介效应不显著",
        MediationConclusion.FULL_MEDIATION: "完全中介效应",
        MediationConclusion.PARTIAL_MEDIATION: "部分中介效应",
        MediationConclusion.SUPPRESSION_EFFECT: "遮掩效应（抑制效应）",
    }
    conc_zh = result.conclusion_label_zh or conc_map[result.conclusion]
    ratio_str = ""
    if result.effect_ratio_pct is not None:
        ratio_str = f" | 效应占比: {result.effect_ratio_pct:.2f}%"
    elif result.suppression_ratio_pct is not None:
        ratio_str = f" | |ab/c'|: {result.suppression_ratio_pct:.2f}%"

    footer = (
        f"间接效应 ab = {result.indirect_effect:.4f}, "
        f"95% BootCI [{result.boot_llci:.4f}, {result.boot_ulci:.4f}] | 结论: {conc_zh}{ratio_str}"
    )
    parts.append('<rect x="58" y="438" width="744" height="44" rx="10" fill="#F0F4FA" stroke="#C5D4E8" stroke-width="1.2"/>')
    parts.append(f'<text x="{w / 2:.1f}" y="465" text-anchor="middle" font-size="13" font-weight="600" fill="#1F3A5F">{escape(footer)}</text>')
    parts.append("</svg>")
    return "".join(parts)
