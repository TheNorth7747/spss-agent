"""问卷数据加载器：支持 .xlsx / .csv / .sav，自动映射合法 SPSS 变量名与李克特中文编码。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional, Union

import pandas as pd

from src.schemas.cleaning import VariableMapping

try:
    import pyreadstat  # type: ignore
except ImportError:  # pragma: no cover
    pyreadstat = None

SPSS_RESERVED_KEYWORDS: frozenset[str] = frozenset(
    {
        "ALL",
        "AND",
        "BY",
        "EQ",
        "GE",
        "GT",
        "LE",
        "LT",
        "NE",
        "NOT",
        "OR",
        "TO",
        "WITH",
    }
)

VALID_SPSS_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")

# 常见中文李克特量表选项字典（按 7 点优先匹配，再 5 点）
LIKERT_SCALES: list[dict[str, int]] = [
    # 7 点同意度
    {
        "非常不同意": 1,
        "不同意": 2,
        "比较不同意": 3,
        "不确定": 4,
        "一般": 4,
        "中立": 4,
        "比较同意": 5,
        "同意": 6,
        "非常同意": 7,
    },
    # 5 点同意度
    {
        "非常不同意": 1,
        "完全不同意": 1,
        "很不赞同": 1,
        "不同意": 2,
        "比较不同意": 2,
        "不太同意": 2,
        "不确定": 3,
        "一般": 3,
        "中立": 3,
        "说不清": 3,
        "同意": 4,
        "比较同意": 4,
        "非常同意": 5,
        "完全同意": 5,
        "很赞同": 5,
    },
    # 5 点符合度
    {
        "完全不符合": 1,
        "非常不符合": 1,
        "不太符合": 2,
        "比较不符合": 2,
        "不符合": 2,
        "一般": 3,
        "不确定": 3,
        "基本符合": 4,
        "比较符合": 4,
        "符合": 4,
        "完全符合": 5,
        "非常符合": 5,
    },
    # 5 点频率
    {
        "从不": 1,
        "从来没有": 1,
        "极少": 2,
        "很少": 2,
        "偶尔": 2,
        "有时": 3,
        "经常": 4,
        "总是": 5,
        "一直如此": 5,
    },
]

_LEADING_NUM_RE = re.compile(r"^\s*(\d+)\s*[.、:：\-\s]\s*(.+?)\s*$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _looks_like_gbk_mojibake(texts: list[str]) -> bool:
    """检测字符串列表是否呈现出 Windows-1252/Latin1 误解码导致的 GBK 中文乱码。"""
    for s in texts:
        if not s or _CJK_RE.search(s):
            continue
        if not any(0x80 <= ord(ch) <= 0xFF for ch in s):
            continue
        raw: Optional[bytes] = None
        for src_enc in ("cp1252", "latin1"):
            try:
                raw = s.encode(src_enc)
                break
            except UnicodeEncodeError:
                continue
        if raw is None:
            continue
        try:
            fixed = raw.decode("gb18030")
        except UnicodeDecodeError:
            continue
        if _CJK_RE.search(fixed):
            return True
    return False


def _normalize_val_label_key(key: Any) -> Union[int, str]:
    """将 pyreadstat 等读取到的整型浮点键（如 1.0）规范化为 int（保留非整数/文本键）。"""
    if isinstance(key, bool):
        return int(key)
    if isinstance(key, int):
        return key
    if isinstance(key, float) and key.is_integer():
        return int(key)
    return str(key)


@dataclass
class LoadedDataset:
    """加载并完成变量名标准化与可选李克特转码后的数据容器。"""

    df: pd.DataFrame
    variable_labels: dict[str, str] = field(default_factory=dict)
    value_labels: dict[str, dict[Union[int, str], str]] = field(default_factory=dict)
    mappings: list[VariableMapping] = field(default_factory=list)
    source_path: Optional[Path] = None


def is_valid_spss_var_name(name: str) -> bool:
    """判断字符串是否为合法且非保留字的短英文 SPSS 变量名。"""
    if not isinstance(name, str):
        return False
    stripped = name.strip()
    if not VALID_SPSS_NAME_RE.match(stripped):
        return False
    return stripped.upper() not in SPSS_RESERVED_KEYWORDS


def _normalize_text_option(val: Any) -> Optional[str]:
    if pd.isna(val):
        return None
    text = str(val).strip()
    if not text:
        return None
    m = _LEADING_NUM_RE.match(text)
    if m:
        return m.group(2).strip()
    return text


def _detect_and_convert_likert_series(
    series: pd.Series,
) -> tuple[pd.Series, Optional[dict[Union[int, str], str]]]:
    """若列内非空文本值全部命中某个中文李克特量表，则转换为数值并返回 value_labels。"""
    if pd.api.types.is_numeric_dtype(series):
        return series, None

    non_null = series.dropna()
    if non_null.empty:
        return series, None

    normalized = non_null.map(_normalize_text_option)
    unique_texts = {t for t in normalized if t is not None}
    if not unique_texts:
        return series, None

    # 优先判断是否符合 5 点或 7 点量表
    # 若包含 7 点特有选项（如同时出现"比较不同意"和"不同意"，或"比较同意"和"同意"），使用 7 点表
    has_7pt_distinction = (
        ("比较不同意" in unique_texts and "不同意" in unique_texts)
        or ("比较同意" in unique_texts and "同意" in unique_texts)
    )
    candidate_scales = LIKERT_SCALES if has_7pt_distinction else LIKERT_SCALES[1:]

    for scale in candidate_scales:
        if unique_texts.issubset(scale.keys()):
            mapped_vals = series.map(
                lambda v: scale[_normalize_text_option(v)]
                if _normalize_text_option(v) in scale
                else pd.NA
            )
            numeric_series = pd.to_numeric(mapped_vals, errors="coerce")
            # 构建 value_labels（优先保留数据中实际出现过的文案）
            val_labels: dict[Union[int, str], str] = {}
            for txt in sorted(unique_texts, key=lambda x: scale[x]):
                code = scale[txt]
                if code not in val_labels:
                    val_labels[code] = txt
            return numeric_series, val_labels

    return series, None


def _infer_column_role(orig_name: str) -> Literal["meta", "demographic", "item", "score", "attention"]:
    """根据原始列名/题干语义推断字段角色。"""
    low = orig_name.lower()
    if any(k in orig_name or k in low for k in ("注意", "测谎", "请选", "检验题", "attention")):
        return "attention"
    if any(k in orig_name or k in low for k in ("时长", "用时", "duration", "序号", "提交时间", "答题时间", "来源")) or low in {"id", "ip", "time"}:
        return "meta"
    if any(k in orig_name or k in low for k in ("前测", "后测", "总分", "成绩", "销售额", "得分", "分数", "指标", "pretest", "posttest")):
        return "score"
    if any(
        k in orig_name or k in low
        for k in (
            "性别", "年级", "班级", "组别", "教法", "学校", "专业", "学历", "年龄",
            "地区", "城市", "区域", "形式", "类型", "类别", "分组",
            "group", "gender", "grade", "age",
        )
    ) or orig_name.endswith("组"):
        return "demographic"
    return "item"


def _suggest_semantic_base(
    orig_name: str,
    role: Literal["meta", "demographic", "item", "score", "attention"],
) -> str:
    low = orig_name.lower()
    if role == "meta":
        if "时长" in orig_name or "用时" in orig_name or "duration" in low:
            return "Duration"
        return "Meta"
    if role == "attention":
        return "Attn"
    if role == "score":
        if "前测" in orig_name or "pre" in low:
            return "PreTest"
        if "后测" in orig_name or "post" in low:
            return "PostTest"
        return "Score"
    if role == "demographic":
        if "性别" in orig_name or "gender" in low:
            return "Gender"
        if "组别" in orig_name or "教法" in orig_name or "group" in low or orig_name.endswith("组"):
            return "Group"
        if "年级" in orig_name or "grade" in low:
            return "Grade"
        if "年龄" in orig_name or "age" in low:
            return "Age"
        return "Demo"
    return "Q"


def _next_unique_name(
    base: str,
    used_upper: set[str],
    assigned_upper: set[str],
    always_number: bool = False,
) -> str:
    if not always_number and base.upper() not in used_upper and base.upper() not in assigned_upper:
        return base
    counter = 1
    while True:
        cand = f"{base}{counter}" if base == "Q" else f"{base}_{counter}"
        if cand.upper() not in used_upper and cand.upper() not in assigned_upper:
            return cand
        counter += 1


def _encode_nominal_text_series(
    series: pd.Series,
) -> tuple[pd.Series, Optional[dict[Union[int, str], str]]]:
    """将文本型分类列（如 男/女、实验班/对照班）编码为 1, 2... 并返回 value_labels。"""
    if pd.api.types.is_numeric_dtype(series):
        return series, None
    non_null = series.dropna()
    if non_null.empty:
        return series, None
    texts = [str(v).strip() for v in non_null if str(v).strip()]
    unique_ordered = list(dict.fromkeys(texts))
    if not unique_ordered or len(unique_ordered) > 20:
        return series, None
    mapping = {txt: idx + 1 for idx, txt in enumerate(unique_ordered)}
    mapped = series.map(
        lambda v: mapping[str(v).strip()] if (not pd.isna(v) and str(v).strip() in mapping) else pd.NA
    )
    numeric_series = pd.to_numeric(mapped, errors="coerce")
    val_labels: dict[Union[int, str], str] = {code: txt for txt, code in mapping.items()}
    return numeric_series, val_labels


def map_columns_to_spss(
    df: pd.DataFrame,
    existing_var_labels: Optional[dict[str, str]] = None,
    existing_val_labels: Optional[dict[str, dict[Union[int, str], str]]] = None,
    existing_measures: Optional[dict[str, str]] = None,
    convert_likert: bool = True,
    prefix: str = "Q",
) -> LoadedDataset:
    """将 DataFrame 列名规范化为合法 SPSS 变量名，自动识别字段角色并生成变量/值标签。"""
    existing_var_labels = dict(existing_var_labels or {})
    existing_val_labels = {
        k: {_normalize_val_label_key(vk): str(vv) for vk, vv in v.items()}
        for k, v in (existing_val_labels or {}).items()
    }
    existing_measures_norm = {
        k: str(v).lower()
        for k, v in (existing_measures or {}).items()
        if str(v).lower() in {"nominal", "ordinal", "scale"}
    }

    used_upper: set[str] = set()
    for col in df.columns:
        col_str = str(col).strip()
        if is_valid_spss_var_name(col_str):
            used_upper.add(col_str.upper())

    assigned_upper: set[str] = set()
    new_data: dict[str, pd.Series] = {}
    variable_labels: dict[str, str] = {}
    value_labels: dict[str, dict[Union[int, str], str]] = {}
    mappings: list[VariableMapping] = []

    for idx, raw_col in enumerate(df.columns):
        orig_name = str(raw_col).strip()
        label = existing_var_labels.get(orig_name) or orig_name
        role = _infer_column_role(orig_name)
        if role == "item" and label != orig_name:
            role = _infer_column_role(label)

        if is_valid_spss_var_name(orig_name) and orig_name.upper() not in assigned_upper:
            spss_name = orig_name
        elif role == "item":
            spss_name = _next_unique_name(prefix, used_upper, assigned_upper, always_number=True)
        else:
            base = _suggest_semantic_base(orig_name, role)
            always_num = base in {"Meta", "Attn", "Score", "Demo"}
            spss_name = _next_unique_name(base, used_upper, assigned_upper, always_number=always_num)

        assigned_upper.add(spss_name.upper())

        variable_labels[spss_name] = label

        col_val_labels: dict[Union[int, str], str] = {}
        if orig_name in existing_val_labels:
            col_val_labels.update(existing_val_labels[orig_name])

        col_series = df.iloc[:, idx].copy()
        if convert_likert:
            converted_series, detected_labels = _detect_and_convert_likert_series(col_series)
            if detected_labels is not None:
                col_series = converted_series
                if not col_val_labels:
                    col_val_labels.update(detected_labels)
            elif role == "demographic" and not pd.api.types.is_numeric_dtype(col_series):
                enc_series, enc_labels = _encode_nominal_text_series(col_series)
                if enc_labels is not None:
                    col_series = enc_series
                    if not col_val_labels:
                        col_val_labels.update(enc_labels)

        new_data[spss_name] = col_series

        if col_val_labels:
            value_labels[spss_name] = col_val_labels

        is_num = pd.api.types.is_numeric_dtype(col_series)
        n_unique = int(col_series.dropna().nunique()) if not col_series.empty else 0
        low_name = orig_name.lower()
        native_measure = existing_measures_norm.get(orig_name)

        if role == "attention":
            measure: Literal["nominal", "ordinal", "scale"] = "nominal"
        elif role == "demographic":
            if ("年龄" in orig_name or "age" in low_name or "年龄" in label) and is_num and n_unique > 10:
                measure = "scale"
            elif col_val_labels or not is_num or n_unique <= 10:
                measure = "nominal"
            elif native_measure in {"nominal", "ordinal", "scale"}:
                measure = native_measure  # type: ignore[assignment]
            else:
                measure = "scale"
        elif role in {"meta", "score"}:
            measure = "scale"
        elif native_measure in {"nominal", "ordinal", "scale"}:
            measure = native_measure  # type: ignore[assignment]
        elif col_val_labels:
            measure = "ordinal"
        elif is_num:
            measure = "ordinal" if n_unique <= 7 and role == "item" else "scale"
        else:
            measure = "nominal"

        mappings.append(
            VariableMapping(
                original_name=orig_name,
                spss_name=spss_name,
                label=label,
                value_labels=col_val_labels,
                measure=measure,
                role=role,
            )
        )

    work_df = pd.DataFrame(new_data, index=df.index)
    return LoadedDataset(
        df=work_df,
        variable_labels=variable_labels,
        value_labels=value_labels,
        mappings=mappings,
    )


def load_survey_data(
    file_path: Union[str, Path],
    sheet_name: Union[int, str] = 0,
    convert_likert: bool = True,
    encoding: Optional[str] = None,
) -> LoadedDataset:
    """读取 .xlsx / .csv / .sav 问卷文件并自动映射 SPSS 变量名与李克特编码。"""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在: {path}")

    suffix = path.suffix.lower()
    existing_var_labels: dict[str, str] = {}
    existing_val_labels: dict[str, dict[Union[int, str], str]] = {}
    existing_measures: dict[str, str] = {}

    if suffix == ".csv":
        if encoding is not None:
            df = pd.read_csv(path, encoding=encoding)
        else:
            try:
                df = pd.read_csv(path, encoding="utf-8-sig")
            except UnicodeDecodeError:
                df = pd.read_csv(path, encoding="gb18030")
    elif suffix in {".xlsx", ".xls"}:
        df = pd.read_excel(path, sheet_name=sheet_name)
    elif suffix == ".sav":
        if pyreadstat is None:
            raise ImportError(
                "读取 .sav 文件需要安装 pyreadstat，请运行 `pip install pyreadstat`。"
            )
        if encoding is not None:
            df, meta = pyreadstat.read_sav(str(path), encoding=encoding)
        else:
            df, meta = pyreadstat.read_sav(str(path))
            sample_texts: list[str] = [
                str(v) for v in (meta.column_names_to_labels or {}).values() if v
            ]
            for vmap in (meta.variable_value_labels or {}).values():
                if vmap:
                    sample_texts.extend(str(lbl) for lbl in vmap.values() if lbl)
            for col in df.columns:
                if pd.api.types.is_string_dtype(df[col]) or df[col].dtype == object:
                    vals = [str(v) for v in df[col].dropna().head(20).tolist() if str(v).strip()]
                    sample_texts.extend(vals)
            file_enc = (getattr(meta, "file_encoding", "") or "").upper()
            if file_enc in {"", "WINDOWS-1252", "CP1252", "ISO-8859-1", "LATIN1"} and _looks_like_gbk_mojibake(sample_texts):
                df, meta = pyreadstat.read_sav(str(path), encoding="gb18030")

        existing_var_labels = {
            k: v for k, v in (meta.column_names_to_labels or {}).items() if v
        }
        existing_val_labels = {
            k: {_normalize_val_label_key(vk): str(vv) for vk, vv in v.items()}
            for k, v in (meta.variable_value_labels or {}).items()
            if v
        }
        existing_measures = {
            k: str(v).lower()
            for k, v in (getattr(meta, "variable_measure", None) or {}).items()
            if str(v).lower() in {"nominal", "ordinal", "scale"}
        }
    else:
        raise ValueError(f"不支持的数据文件格式: {suffix}（仅支持 .xlsx, .csv, .sav）")

    dataset = map_columns_to_spss(
        df=df,
        existing_var_labels=existing_var_labels,
        existing_val_labels=existing_val_labels,
        existing_measures=existing_measures,
        convert_likert=convert_likert,
    )
    dataset.source_path = path
    return dataset


def save_dataset(
    df: pd.DataFrame,
    output_path: Union[str, Path],
    variable_labels: Optional[dict[str, str]] = None,
    value_labels: Optional[dict[str, dict[Union[int, str], str]]] = None,
) -> Path:
    """将清洗后的数据保存为 .csv / .xlsx / .sav。"""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix.lower()

    if suffix == ".csv":
        df.to_csv(path, index=False, encoding="utf-8-sig")
    elif suffix == ".xlsx":
        df.to_excel(path, index=False)
    elif suffix == ".sav":
        if pyreadstat is None:
            raise ImportError(
                "保存 .sav 文件需要安装 pyreadstat，请运行 `pip install pyreadstat`。"
            )
        sav_df = df.copy()
        for col in sav_df.columns:
            if pd.api.types.is_string_dtype(sav_df[col]) or sav_df[col].dtype == object:
                sav_df[col] = sav_df[col].where(sav_df[col].notna(), "").astype(str)
        pyreadstat.write_sav(
            sav_df,
            str(path),
            column_labels=variable_labels or {},
            variable_value_labels=value_labels or {},
        )
    else:
        raise ValueError(f"不支持的导出文件格式: {suffix}")
    return path
