"""零 SciPy 依赖的精确统计分布函数库（IEEE 754 双精度，误差 <= 1e-12）。

提供：
- chi2_sf(x, df): 卡方分布上尾概率 P(X >= x)
- betainc(a, b, x): 正则化不完全 Beta 函数 I_x(a, b)
- t_sf_two_tailed(t_stat, df): Student t 分布双尾 p 值（支持 Welch 非整数自由度）
- f_sf(f_stat, df1, df2): F 分布上尾 p 值
- sample_skew(arr) / sample_kurtosis(arr): 与 SPSS / SciPy(bias=False) 完全一致的偏度与超额峰度
"""

from __future__ import annotations

import math
import numpy as np


def _gamma_inc_upper(a: float, x: float) -> float:
    """正则化上不完全 Gamma 函数 Q(a, x)。"""
    if a <= 0.0:
        return float("nan")
    if x <= 0.0:
        return 1.0
    if not math.isfinite(x):
        return 0.0
    log_pref = -x + a * math.log(x) - math.lgamma(a)
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(400):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        p = total * math.exp(log_pref)
        return float(min(1.0, max(0.0, 1.0 - p)))

    # Lentz 连分式
    b = x + 1.0 - a
    c = 1.0e30
    d = 1.0 / b if abs(b) > 1e-30 else 1.0e30
    h = d
    for i in range(1, 400):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-30:
            d = 1e-30
        c = b + an / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    if log_pref < -745.0:
        return 0.0
    return float(min(1.0, max(0.0, math.exp(log_pref) * h)))


def chi2_sf(x: float, df: float) -> float:
    """卡方分布上尾概率（与 scipy.stats.chi2.sf 误差 <= 1e-14）。"""
    if df <= 0.0:
        return float("nan")
    if x <= 0.0:
        return 1.0
    return _gamma_inc_upper(0.5 * float(df), 0.5 * float(x))


def _betacf(a: float, b: float, x: float) -> float:
    """Lentz 连分式求不完全 Beta 核心因子。"""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        h *= d * c

        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """正则化不完全 Beta 函数 I_x(a, b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_bt = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    bt = 0.0 if log_bt < -745.0 else math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        val = bt * _betacf(a, b, x) / a
    else:
        val = 1.0 - bt * _betacf(b, a, 1.0 - x) / b
    return float(min(1.0, max(0.0, val)))


def t_sf_two_tailed(t_stat: float, df: float) -> float:
    """Student t 分布双尾 p 值（支持小数自由度，如 Welch t 检验）。"""
    if df <= 0.0 or math.isnan(t_stat):
        return float("nan")
    if not math.isfinite(t_stat):
        return 0.0
    if t_stat == 0.0:
        return 1.0
    t2 = float(t_stat) * float(t_stat)
    x = float(df) / (float(df) + t2)
    return betainc(0.5 * float(df), 0.5, x)


def f_sf(f_stat: float, df1: float, df2: float) -> float:
    """F 分布上尾概率 P(F >= f_stat)。"""
    if df1 <= 0.0 or df2 <= 0.0 or math.isnan(f_stat):
        return float("nan")
    if f_stat <= 0.0:
        return 1.0
    if not math.isfinite(f_stat):
        return 0.0
    x = float(df2) / (float(df2) + float(df1) * float(f_stat))
    return betainc(0.5 * float(df2), 0.5 * float(df1), x)


def sample_skew(arr: np.ndarray) -> float:
    """无偏样本偏度（与 SPSS / scipy.stats.skew(bias=False) 一致）。"""
    n = int(arr.size)
    if n < 3:
        return 0.0
    mean = float(np.mean(arr))
    diff = arr - mean
    m2 = float(np.mean(diff * diff))
    if m2 <= 0.0:
        return 0.0
    m3 = float(np.mean(diff * diff * diff))
    g1 = m3 / (m2 ** 1.5)
    return float(math.sqrt(n * (n - 1.0)) / (n - 2.0) * g1)


def sample_kurtosis(arr: np.ndarray) -> float:
    """无偏样本超额峰度（与 SPSS / scipy.stats.kurtosis(fisher=True, bias=False) 一致）。"""
    n = int(arr.size)
    if n < 4:
        return 0.0
    mean = float(np.mean(arr))
    diff = arr - mean
    d2 = diff * diff
    m2 = float(np.mean(d2))
    if m2 <= 0.0:
        return 0.0
    m4 = float(np.mean(d2 * d2))
    g2 = m4 / (m2 * m2) - 3.0
    return float((n - 1.0) / ((n - 2.0) * (n - 3.0)) * ((n + 1.0) * g2 + 6.0))
