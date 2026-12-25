"""300 DPI 中介效应三角路径图绘制器（支持 Windows 中文字体自动回退）。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

import matplotlib

matplotlib.use("Agg")

import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

from src.exporters.docx_tables import format_sig_stars
from src.schemas.results import MediationConclusion, MediationResult

_CHINESE_FONT_CANDIDATES = (
    "Microsoft YaHei",
    "SimHei",
    "SimSun",
    "KaiTi",
    "FangSong",
    "Noto Sans CJK SC",
    "WenQuanYi Micro Hei",
    "PingFang SC",
)


_CHINESE_FONT_CACHE: Optional[str] = None


def _configure_chinese_font() -> str:
    """自动检测系统可用中文字体（仅首调扫描一次并缓存），避免乱码与负号方块警告。"""
    global _CHINESE_FONT_CACHE
    if _CHINESE_FONT_CACHE is None:
        available = {f.name for f in fm.fontManager.ttflist}
        chosen = "DejaVu Sans"
        for cand in _CHINESE_FONT_CANDIDATES:
            if cand in available:
                chosen = cand
                break
        _CHINESE_FONT_CACHE = chosen
    plt.rcParams["font.sans-serif"] = [_CHINESE_FONT_CACHE, "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    return _CHINESE_FONT_CACHE


def _display_name(var: str, var_labels: Optional[dict[str, str]]) -> str:
    if var_labels and var in var_labels and var_labels[var]:
        return var_labels[var]
    return var


def _draw_node_box(
    ax: plt.Axes,
    cx: float,
    cy: float,
    width: float,
    height: float,
    label: str,
    facecolor: str = "#F4F7FB",
    edgecolor: str = "#2C4D75",
) -> None:
    box = FancyBboxPatch(
        (cx - width / 2.0, cy - height / 2.0),
        width,
        height,
        boxstyle="round,pad=0.02,rounding_size=0.03",
        linewidth=1.8,
        edgecolor=edgecolor,
        facecolor=facecolor,
        zorder=3,
    )
    ax.add_patch(box)
    ax.text(
        cx,
        cy,
        label,
        ha="center",
        va="center",
        fontsize=11.5,
        fontweight="bold",
        color="#1A1A1A",
        zorder=4,
    )


def plot_mediation_diagram(
    result: MediationResult,
    output_path: Union[str, Path],
    var_labels: Optional[dict[str, str]] = None,
    dpi: int = 300,
    save_svg: bool = False,
) -> Path:
    """绘制 300 DPI 标准三角中介路径图（X 左下、M 顶部、Y 右下）。"""
    _configure_chinese_font()

    fig, ax = plt.subplots(figsize=(8.6, 5.4), dpi=dpi)
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)
    ax.axis("off")

    box_w, box_h = 0.24, 0.13
    x_pos = (0.18, 0.30)
    y_pos = (0.82, 0.30)

    x_lbl = _display_name(result.x, var_labels)
    y_lbl = _display_name(result.y, var_labels)
    _draw_node_box(ax, x_pos[0], x_pos[1], box_w, box_h, x_lbl)
    _draw_node_box(ax, y_pos[0], y_pos[1], box_w, box_h, y_lbl)

    n_med = max(1, len(result.mediators))
    if n_med == 1:
        m_positions = [(0.50, 0.76)]
    else:
        xs = [0.50 + (i - (n_med - 1) / 2.0) * 0.28 for i in range(n_med)]
        m_positions = [(max(0.24, min(0.76, mx)), 0.76) for mx in xs]

    # 按顺序获取每个中介的 a/b 路径
    a_paths = [p for p in result.paths if p.name.startswith("a")]
    b_paths = [p for p in result.paths if p.name.startswith("b")]

    for idx, m_var in enumerate(result.mediators):
        mx, my = m_positions[idx]
        m_lbl = _display_name(m_var, var_labels)
        _draw_node_box(ax, mx, my, box_w, box_h, m_lbl, facecolor="#EEF6F2", edgecolor="#2E6B4E")

        a_coeff = a_paths[idx].effect if idx < len(a_paths) else result.a
        a_p = a_paths[idx].p_value if idx < len(a_paths) else result.a_p
        b_coeff = b_paths[idx].effect if idx < len(b_paths) else result.b
        b_p = b_paths[idx].p_value if idx < len(b_paths) else result.b_p

        # X -> M 箭头
        ax.annotate(
            "",
            xy=(mx - box_w * 0.28, my - box_h * 0.55),
            xytext=(x_pos[0] + box_w * 0.20, x_pos[1] + box_h * 0.55),
            arrowprops=dict(
                arrowstyle="-|>,head_width=0.35,head_length=0.6",
                lw=1.8,
                color="#2C4D75",
            ),
            zorder=2,
        )
        a_label = f"a{'' if n_med == 1 else idx + 1} = {a_coeff:.3f}{format_sig_stars(a_p)}"
        ax.text(
            (x_pos[0] + mx) / 2.0 - 0.06,
            (x_pos[1] + my) / 2.0 + 0.03,
            a_label,
            ha="center",
            va="center",
            fontsize=10.5,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="none", alpha=0.85),
        )

        # M -> Y 箭头
        ax.annotate(
            "",
            xy=(y_pos[0] - box_w * 0.20, y_pos[1] + box_h * 0.55),
            xytext=(mx + box_w * 0.28, my - box_h * 0.55),
            arrowprops=dict(
                arrowstyle="-|>,head_width=0.35,head_length=0.6",
                lw=1.8,
                color="#2C4D75",
            ),
            zorder=2,
        )
        b_label = f"b{'' if n_med == 1 else idx + 1} = {b_coeff:.3f}{format_sig_stars(b_p)}"
        ax.text(
            (mx + y_pos[0]) / 2.0 + 0.06,
            (my + y_pos[1]) / 2.0 + 0.03,
            b_label,
            ha="center",
            va="center",
            fontsize=10.5,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="none", alpha=0.85),
        )

    # X -> Y 直接效应 c'（不显著时使用虚线）
    c_prime_sig = result.c_prime_p is not None and result.c_prime_p < 0.05
    ax.annotate(
        "",
        xy=(y_pos[0] - box_w * 0.53, y_pos[1]),
        xytext=(x_pos[0] + box_w * 0.53, x_pos[1]),
        arrowprops=dict(
            arrowstyle="-|>,head_width=0.35,head_length=0.6",
            lw=1.8,
            linestyle="-" if c_prime_sig else "--",
            color="#333333" if c_prime_sig else "#777777",
        ),
        zorder=2,
    )
    c_prime_txt = f"c' = {result.c_prime:.3f}{format_sig_stars(result.c_prime_p)}"
    c_txt = f"(总效应 c = {result.c:.3f}{format_sig_stars(result.c_p)})"
    ax.text(
        0.50,
        x_pos[1] + 0.05,
        f"{c_prime_txt}  {c_txt}",
        ha="center",
        va="center",
        fontsize=10.5,
        color="#222222",
    )

    # 底部统计结论汇总条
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
        f"95% BootCI [{result.boot_llci:.4f}, {result.boot_ulci:.4f}] | "
        f"结论: {conc_zh}{ratio_str}"
    )
    ax.text(
        0.50,
        0.09,
        footer,
        ha="center",
        va="center",
        fontsize=9.8,
        color="#1F3A5F",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F0F4FA", edgecolor="#C5D4E8"),
    )

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_path), dpi=dpi, bbox_inches="tight", facecolor="white")
    if save_svg:
        svg_path = out_path.with_suffix(".svg")
        fig.savefig(str(svg_path), bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_path
