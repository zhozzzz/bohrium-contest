#!/usr/bin/env python3
"""cleanlib.py — 清洗规则默认值与单元格级解析工具（pure stdlib）。

规则（rules.json）字段:
  missing_tokens       -> 视为录入缺失（v3 默认收窄：空/NA/NaN/null/missing；其余靠字典/workorder）
  not_detected_tokens  -> 未检测/ND（与真值 0 区分）
  sentinels            -> 数值哨兵（v3 默认空；由字典/workorder 显式给出）
  lod_policy           -> "keep"（v3 默认，原样保留 <LOD）| "missing" | "half"（必须显式）
  date_convert         -> "auto"（默认：仅同列混格式才转 ISO）| "always" | "never"
  units                -> {"列": {"target": "mg/L", "factors": {"μg/mL": 1.0, "mg/L": 1.0, "g/L": 1000.0}}}
  limits               -> {"列": [lo, hi]}（null 表示不限）
  lowercase            -> ["列"]
  categorical_map      -> {"列": {"规范值": ["male", "m", "男"]}}
  dedup_key            -> ["列"]（v3 默认空；只有显式规则才去重）
  dedup_keep           -> "most_complete"（默认）| "first"
  dedup_enabled        -> false（v3 默认；显式要求去重才 true）
  outlier_iqr_k        -> null（v3 默认；显式要求 IQR 才启用）
  round                -> {"列": 小数位}
  impute_policy        -> "none"（v3 默认；不做均值/中位数/众数填补）
  rule_sources         -> 每条规则的来源（workorder/字典/默认值），写进报告
"""
import datetime
import re

DEFAULT_RULES = {
    "missing_tokens": ["", "na", "n/a", "nan", "null", "missing"],
    "not_detected_tokens": [],
    "missing_tokens_by_field": {},
    "not_detected_tokens_by_field": {},
    "sentinels_by_field": {},
    "sentinels": [],
    "lod_policy": "keep",
    "date_convert": "auto",
    "date_convert_by_field": {},
    "units": {},
    "limits": {},
    "lowercase": [],
    "categorical_map": {},
    "dedup_key": [],
    "dedup_keep": "most_complete",
    "dedup_enabled": False,
    "outlier_iqr_k": None,
    "round": {},
    "impute_policy": "none",
    "rule_sources": {},
}

ZERO_WIDTH = {"\ufeff": "", "\u200b": "", "\u200c": "", "\u200d": "", "\u00a0": " "}
NUM_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
NUM_UNIT_RE = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\d\s].*)$")
DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y/%m/%d %H:%M", "%Y年%m月%d日"]
DATE_HINT = re.compile(r"^\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}|^\d{8}$|^\d{1,2}[-/]\d{1,2}[-/]\d{4}")


def norm_text(v):
    """去零宽、去首尾空白、压缩内部空白。"""
    if v is None:
        return None
    s = str(v)
    for k, r in ZERO_WIDTH.items():
        s = s.replace(k, r)
    s = " ".join(s.split())
    return s


def is_lod(s):
    """'<0.5' / '＜0.5' / '<=0.5' → (True, 0.5)"""
    t = str(s).strip().replace("＜", "<").replace("≤", "<=")
    m = re.match(r"^<?=?\s*([+-]?[\d.]+(?:[eE][+-]?\d+)?)\s*$", t)
    if t.startswith("<") and m:
        try:
            return True, float(m.group(1))
        except ValueError:
            return False, None
    return False, None


def parse_date(s, colname=""):
    """多种日期格式 → ISO（含时间则保留 T 分隔）；失败返回 None。

    8 位纯数字（YYYYMMDD）只在列名像日期/时间时才当日期（避免把 8 位编号误读成日期）。
    """
    import re as _re
    t = str(s).strip()
    if not DATE_HINT.match(t):
        return None
    if _re.match(r"^\d{8}$", t) and not _re.search(r"日期|时间|date|time|day", str(colname).lower()):
        return None
    t2 = t.replace("Z", "")
    for f in DATE_FORMATS:
        try:
            dt = datetime.datetime.strptime(t2, f)
            return dt.date().isoformat() if ("%" not in f or "%H" not in f) else dt.strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
    return None


def parse_number(s):
    """返回 (value, unit)。无法解析返回 (None, None)。"""
    t = str(s).strip()
    if NUM_RE.match(t):
        return float(t), None
    # 存储故障：千分位逗号（1,000 / 1,000 μg/L）按数字文本处理；只去掉数字间逗号
    if "," in t and re.match(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:\s*[^\d\s].*)?$", t):
        t2 = t.replace(",", "")
        if NUM_RE.match(t2):
            return float(t2), None
        m = NUM_UNIT_RE.match(t2)
        if m:
            try:
                return float(m.group(1)), m.group(2).strip()
            except ValueError:
                return None, None
    m = NUM_UNIT_RE.match(t)
    if m:
        try:
            return float(m.group(1)), m.group(2).strip()
        except ValueError:
            return None, None
    return None, None


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        return repr(v)
    return str(v)


def quantile(v, q):
    s = sorted(v)
    n = len(s)
    if n == 1:
        return s[0]
    h = (n - 1) * q
    lo = int(h // 1)
    hi = min(lo + 1, n - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])
