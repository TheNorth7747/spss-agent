"""生成 200 样本模拟教育心理学教学干预问卷数据（CSV 与 XLSX），含明确植入的 10 份废卷。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

FIXTURES_DIR = Path(__file__).resolve().parent


def _clip_likert(arr: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(arr), 1, 5).astype(int)


def _longest_run(vals: list[int]) -> int:
    best = 1
    cur = 1
    for i in range(1, len(vals)):
        if vals[i] == vals[i - 1]:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    return best


def build_edpsych_survey_dataframe(seed: int = 20261203) -> pd.DataFrame:
    """
    构造 200 样本教育心理学教学干预问卷：
    - 索引 0..189 (190 份): 全部有效样本
    - 索引 190..192 (3 份): 作答时长过短 (< 60 秒)
    - 索引 193..195 (3 份): 直线作答 / 零方差 (10 道量表题全选 3)
    - 索引 196..198 (3 份): 注意力检测题（测谎题）作答错误 (!= 4)
    - 索引 199 (1 份): 高缺失比例 (6/10 题缺失 > 20%)
    """
    rng = np.random.default_rng(seed)
    n_valid = 190

    group = np.array([1] * 95 + [2] * 95, dtype=int)  # 1=实验班, 2=对照班
    gender = rng.integers(1, 3, size=n_valid)
    duration_sec = rng.integers(120, 480, size=n_valid).astype(float)

    # 潜在因子：学习动机与心理健康（实验班动机略高）
    latent_m = rng.normal(loc=np.where(group == 1, 3.6, 3.1), scale=0.85, size=n_valid)
    latent_h = 0.55 * (latent_m - latent_m.mean()) + rng.normal(loc=3.4, scale=0.75, size=n_valid)

    # 前测与后测成绩
    pre_score = np.round(rng.normal(loc=72.0, scale=7.5, size=n_valid), 1)
    post_score = np.round(
        0.55 * pre_score
        + np.where(group == 1, 6.5, 1.0)
        + 4.2 * (latent_m - latent_m.mean())
        + 2.0 * (latent_h - latent_h.mean())
        + rng.normal(loc=32.0, scale=4.0, size=n_valid),
        1,
    )

    # 学习动机量表（5 题，M4_rev 为反向计分题：原始分 = 6 - 正向分）
    m1 = _clip_likert(latent_m + rng.normal(0, 0.42, n_valid))
    m2 = _clip_likert(latent_m + rng.normal(0, 0.45, n_valid))
    m3 = _clip_likert(latent_m + rng.normal(0, 0.40, n_valid))
    m4_pos = _clip_likert(latent_m + rng.normal(0, 0.44, n_valid))
    m4_rev = 6 - m4_pos
    m5 = _clip_likert(latent_m + rng.normal(0, 0.43, n_valid))

    # 心理健康量表（5 题，H4_rev 为反向计分题；H5_bad 为刻意植入的低信度噪点题）
    h1 = _clip_likert(latent_h + rng.normal(0, 0.40, n_valid))
    h2 = _clip_likert(latent_h + rng.normal(0, 0.42, n_valid))
    h3 = _clip_likert(latent_h + rng.normal(0, 0.38, n_valid))
    h4_pos = _clip_likert(latent_h + rng.normal(0, 0.41, n_valid))
    h4_rev = 6 - h4_pos
    # H5_bad 与潜在因子微弱负相关且大噪声，用于验证删题建议可精准识别 H5_bad
    h5_bad = _clip_likert(3.0 - 0.35 * (latent_h - latent_h.mean()) + rng.normal(0, 1.35, n_valid))

    # 确保前 190 份有效样本不意外触发零方差或最长连续 8 题相同
    scale_matrix = np.column_stack([m1, m2, m3, m4_rev, m5, h1, h2, h3, h4_rev, h5_bad])
    for i in range(n_valid):
        row_vals = scale_matrix[i].tolist()
        if np.std(row_vals) == 0 or _longest_run(row_vals) >= 8:
            scale_matrix[i, 0] = 1 if scale_matrix[i, 0] != 1 else 5
            scale_matrix[i, 5] = 5 if scale_matrix[i, 5] != 5 else 1

    valid_df = pd.DataFrame(
        {
            "respondent_id": np.arange(1, n_valid + 1),
            "group": group,
            "gender": gender,
            "duration_sec": duration_sec,
            "pre_score": pre_score,
            "post_score": post_score,
            "M1": scale_matrix[:, 0].astype(float),
            "M2": scale_matrix[:, 1].astype(float),
            "M3": scale_matrix[:, 2].astype(float),
            "M4_rev": scale_matrix[:, 3].astype(float),
            "M5": scale_matrix[:, 4].astype(float),
            "H1": scale_matrix[:, 5].astype(float),
            "H2": scale_matrix[:, 6].astype(float),
            "H3": scale_matrix[:, 7].astype(float),
            "H4_rev": scale_matrix[:, 8].astype(float),
            "H5_bad": scale_matrix[:, 9].astype(float),
            "attn_check": np.full(n_valid, 4, dtype=float),
        }
    )

    # 明确植入 10 份废卷（索引 190..199）
    invalid_rows = [
        # 190..192: 短作答时长 (< 60s)
        {
            "respondent_id": 191, "group": 1, "gender": 1, "duration_sec": 25.0,
            "pre_score": 70.0, "post_score": 78.0,
            "M1": 4.0, "M2": 3.0, "M3": 4.0, "M4_rev": 2.0, "M5": 5.0,
            "H1": 3.0, "H2": 4.0, "H3": 2.0, "H4_rev": 3.0, "H5_bad": 4.0,
            "attn_check": 4.0,
        },
        {
            "respondent_id": 192, "group": 2, "gender": 2, "duration_sec": 35.0,
            "pre_score": 71.0, "post_score": 74.0,
            "M1": 3.0, "M2": 4.0, "M3": 2.0, "M4_rev": 3.0, "M5": 4.0,
            "H1": 4.0, "H2": 3.0, "H3": 4.0, "H4_rev": 2.0, "H5_bad": 3.0,
            "attn_check": 4.0,
        },
        {
            "respondent_id": 193, "group": 1, "gender": 2, "duration_sec": 48.0,
            "pre_score": 68.0, "post_score": 75.0,
            "M1": 5.0, "M2": 4.0, "M3": 3.0, "M4_rev": 2.0, "M5": 4.0,
            "H1": 3.0, "H2": 5.0, "H3": 4.0, "H4_rev": 2.0, "H5_bad": 1.0,
            "attn_check": 4.0,
        },
        # 193..195: 直线作答 / 零方差
        {
            "respondent_id": 194, "group": 1, "gender": 1, "duration_sec": 180.0,
            "pre_score": 72.0, "post_score": 80.0,
            "M1": 3.0, "M2": 3.0, "M3": 3.0, "M4_rev": 3.0, "M5": 3.0,
            "H1": 3.0, "H2": 3.0, "H3": 3.0, "H4_rev": 3.0, "H5_bad": 3.0,
            "attn_check": 4.0,
        },
        {
            "respondent_id": 195, "group": 2, "gender": 1, "duration_sec": 210.0,
            "pre_score": 75.0, "post_score": 77.0,
            "M1": 5.0, "M2": 5.0, "M3": 5.0, "M4_rev": 5.0, "M5": 5.0,
            "H1": 5.0, "H2": 5.0, "H3": 5.0, "H4_rev": 5.0, "H5_bad": 5.0,
            "attn_check": 4.0,
        },
        {
            "respondent_id": 196, "group": 2, "gender": 2, "duration_sec": 195.0,
            "pre_score": 69.0, "post_score": 73.0,
            "M1": 2.0, "M2": 2.0, "M3": 2.0, "M4_rev": 2.0, "M5": 2.0,
            "H1": 2.0, "H2": 2.0, "H3": 2.0, "H4_rev": 2.0, "H5_bad": 2.0,
            "attn_check": 4.0,
        },
        # 196..198: 注意力检测题（测谎题）失败
        {
            "respondent_id": 197, "group": 1, "gender": 2, "duration_sec": 200.0,
            "pre_score": 74.0, "post_score": 83.0,
            "M1": 4.0, "M2": 5.0, "M3": 4.0, "M4_rev": 2.0, "M5": 3.0,
            "H1": 4.0, "H2": 3.0, "H3": 4.0, "H4_rev": 2.0, "H5_bad": 5.0,
            "attn_check": 1.0,
        },
        {
            "respondent_id": 198, "group": 2, "gender": 1, "duration_sec": 240.0,
            "pre_score": 70.0, "post_score": 72.0,
            "M1": 3.0, "M2": 2.0, "M3": 3.0, "M4_rev": 4.0, "M5": 2.0,
            "H1": 3.0, "H2": 4.0, "H3": 2.0, "H4_rev": 3.0, "H5_bad": 4.0,
            "attn_check": 2.0,
        },
        {
            "respondent_id": 199, "group": 1, "gender": 1, "duration_sec": 260.0,
            "pre_score": 76.0, "post_score": 85.0,
            "M1": 5.0, "M2": 4.0, "M3": 5.0, "M4_rev": 1.0, "M5": 4.0,
            "H1": 4.0, "H2": 5.0, "H3": 4.0, "H4_rev": 2.0, "H5_bad": 2.0,
            "attn_check": 5.0,
        },
        # 199: 高缺失比例（6/10 量表题缺失 = 60% > 20%）
        {
            "respondent_id": 200, "group": 2, "gender": 2, "duration_sec": 220.0,
            "pre_score": 71.0, "post_score": 75.0,
            "M1": 4.0, "M2": np.nan, "M3": np.nan, "M4_rev": np.nan, "M5": 3.0,
            "H1": np.nan, "H2": 4.0, "H3": np.nan, "H4_rev": np.nan, "H5_bad": 2.0,
            "attn_check": 4.0,
        },
    ]

    full_df = pd.concat([valid_df, pd.DataFrame(invalid_rows)], ignore_index=True)
    return full_df


def main() -> None:
    df = build_edpsych_survey_dataframe()
    csv_path = FIXTURES_DIR / "edpsych_survey_200.csv"
    xlsx_path = FIXTURES_DIR / "edpsych_survey_200.xlsx"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    df.to_excel(xlsx_path, index=False)
    print(f"Generated {len(df)} rows -> {csv_path.name}, {xlsx_path.name}")


if __name__ == "__main__":
    main()
