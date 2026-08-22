"""Парсинг XLSX/CSV у типізований DataFrame (етап 2 плану).

Правила (розділ 4.1 PLAN.md):
- CSV: автодетекція кодування (charset-normalizer), BOM, сніфінг роздільника;
- заголовок: перший рядок із >=60% заповнених клітинок (пропускає «шапки»-титульники);
- типізація: datetime за пріоритетними форматами (dayfirst для «dd.mm.yyyy»),
  числові з комою як десятковим розділювачем, решта — категоріальні/текстові;
- чистка: дублікати й пропуски НЕ видаляємо мовчки — лише фіксуємо;
- ліміти: max_rows / max_columns з попередженням у warnings.
"""

from __future__ import annotations

import codecs
import io
import json
import re
from dataclasses import dataclass, field
from statistics import median

import pandas as pd
from charset_normalizer import from_bytes

SUPPORTED_EXTENSIONS = (".csv", ".tsv", ".xlsx")

_DATETIME_FORMATS = (
    "%d.%m.%Y",
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%Y/%m/%d",
    "%d.%m.%y",
)

_NUM_CLEAN_RE = re.compile(r"[\s\u00a0]")

ROLE_NUMERIC = "numeric"
ROLE_DATETIME = "datetime"
ROLE_CATEGORICAL = "categorical"
ROLE_TEXT = "text"
ROLE_EMPTY = "empty"

# Поріг частки успішно сконвертованих значень, нижче якого колонку не вважаємо числовою
_CONVERSION_THRESHOLD = 0.8
# Поріг для визнання формату дати робочим
_DATETIME_THRESHOLD = 0.9
# Мінімальна заповненість рядка, щоб вважати його заголовком
_HEADER_FILL_THRESHOLD = 0.6
_HEADER_SCAN_ROWS = 10


class ParsingError(ValueError):
    """Помилка читання/розпізнавання файлу — показується користувачу як 422."""


@dataclass
class ParseLimits:
    max_rows: int = 500_000
    max_columns: int = 200


@dataclass
class ColumnInfo:
    name: str
    role: str
    dtype: str
    missing_pct: float
    unique_count: int


@dataclass
class ParsedTable:
    df: pd.DataFrame
    filename: str
    encoding: str | None
    columns: list[ColumnInfo]
    n_rows_source: int
    duplicate_rows: int
    warnings: list[str] = field(default_factory=list)

    def preview(self, n: int = 100) -> list[dict]:
        return json_records(self.df.head(n))


def json_records(df: pd.DataFrame) -> list[dict]:
    raw = df.to_json(orient="records", force_ascii=False, date_format="iso")
    return json.loads(raw) if raw else []


def parse_table(filename: str, data: bytes, limits: ParseLimits | None = None) -> ParsedTable:
    limits = limits or ParseLimits()
    ext = _extension(filename)
    if not data or not data.strip():
        raise ParsingError("Файл порожній.")

    if ext in (".csv", ".tsv"):
        df, encoding = _load_csv(data)
    elif ext == ".xlsx":
        df, encoding = _load_excel(data), None
    else:
        raise ParsingError(
            f"Непідтримуваний формат «{ext or filename}». "
            f"Підтримуються: {', '.join(SUPPORTED_EXTENSIONS)}."
        )

    df, warnings = _apply_limits(df, limits)
    if df.empty:
        raise ParsingError("У файлі не знайдено жодного рядка даних.")

    n_rows_source = len(df)
    duplicate_rows = int(df.duplicated().sum())
    df, roles = _convert_types(df)

    columns = [
        ColumnInfo(
            name=name,
            role=role,
            dtype=str(df[name].dtype),
            missing_pct=round(float(df[name].isna().mean()) * 100, 1),
            unique_count=int(df[name].nunique(dropna=True)),
        )
        for name, role in roles
    ]

    return ParsedTable(
        df=df,
        filename=filename,
        encoding=encoding,
        columns=columns,
        n_rows_source=n_rows_source,
        duplicate_rows=duplicate_rows,
        warnings=warnings,
    )


# ---------- завантаження ----------

def _extension(filename: str) -> str:
    name = filename.lower()
    for ext in SUPPORTED_EXTENSIONS:
        if name.endswith(ext):
            return ext
    return ""


def extension_of(filename: str) -> str:
    """Публічний доступ до розширення файлу (для перевірки до запуску задачі)."""
    return _extension(filename)


def detect_encoding(data: bytes) -> str:
    if data.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    match = from_bytes(data[:256_000]).best()
    if match is not None:
        return match.encoding
    return "utf-8"


def _load_csv(data: bytes) -> tuple[pd.DataFrame, str]:
    encoding = detect_encoding(data)
    text = data.decode(encoding, errors="replace")
    # пропускаємо порожні рядки на початку файлу
    lines = text.splitlines(keepends=True)
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        raise ParsingError("Файл не містить даних.")

    sep = _sniff_separator("".join(lines))
    raw = pd.read_csv(
        io.StringIO("".join(lines)), sep=sep, engine="python", dtype=object, header=None
    )
    if raw.empty:
        raise ParsingError("Файл не містить даних.")
    return _extract_table(raw), encoding


def _sniff_separator(text: str) -> str:
    """Власний сніфінг: роздільник, що дає консистентну й найбільшу кількість колонок.

    csv.Sniffer тут не підходить: у файлі «Місяць;...;Дохід, грн;...» коми в заголовку
    теж дають стабільний поділ, і він помилково обирає кому.
    """
    lines = [ln for ln in text.splitlines()[:20] if ln.strip()]
    best_sep, best_score = ",", 0.0
    for sep in (",", ";", "\t", "|"):
        counts = [ln.count(sep) for ln in lines]
        median_count = median(counts)
        if median_count == 0:
            continue
        consistency = sum(1 for c in counts if c == median_count) / len(counts)
        score = median_count * consistency
        if score > best_score:
            best_sep, best_score = sep, score
    return best_sep


def _load_excel(data: bytes) -> pd.DataFrame:
    raw = pd.read_excel(io.BytesIO(data), header=None, dtype=object, engine="openpyxl")
    raw = raw.dropna(how="all")
    if raw.empty:
        raise ParsingError("У файлі не знайдено жодного рядка даних.")
    return _extract_table(raw)


def _extract_table(raw: pd.DataFrame) -> pd.DataFrame:
    """Відкидає титульні/порожні рядки до заголовка, нарізає дані, нормалізує імена."""
    header_idx = 0
    for i in range(min(len(raw), _HEADER_SCAN_ROWS)):
        if float(raw.iloc[i].notna().mean()) >= _HEADER_FILL_THRESHOLD:
            header_idx = i
            break

    df = raw.iloc[header_idx + 1 :].dropna(how="all").reset_index(drop=True)
    df = _normalize_header(df, header_values=raw.iloc[header_idx])
    # колонки без жодного значення не несуть інформації
    return df.dropna(axis=1, how="all")


def _normalize_header(df: pd.DataFrame, header_values: pd.Series) -> pd.DataFrame:
    df = df.copy()
    seen: dict[str, int] = {}
    names = []
    for i, value in enumerate(header_values):
        name = str(value).strip() if value is not None and str(value) != "nan" else ""
        if not name or name.lower().startswith("unnamed"):
            name = f"column_{i + 1}"
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            name = f"{name}_{seen[name]}"
        names.append(name)
    df.columns = names
    return df.loc[:, ~pd.Index(names).duplicated()]


def _apply_limits(df: pd.DataFrame, limits: ParseLimits) -> tuple[pd.DataFrame, list[str]]:
    warnings = []
    if df.shape[1] > limits.max_columns:
        df = df.iloc[:, : limits.max_columns]
        warnings.append(
            f"Файл містить більше {limits.max_columns} колонок — проаналізовано перші {limits.max_columns}."
        )
    if len(df) > limits.max_rows:
        df = df.iloc[: limits.max_rows]
        warnings.append(
            f"Файл містить більше {limits.max_rows} рядків — проаналізовано перші {limits.max_rows}."
        )
    return df, warnings


# ---------- типізація ----------

def _convert_types(df: pd.DataFrame) -> tuple[pd.DataFrame, list[tuple[str, str]]]:
    converted = {}
    roles = []
    for name in df.columns:
        series, role = _convert_column(df[name])
        converted[name] = series
        roles.append((str(name), role))
    return pd.DataFrame(converted, index=df.index), roles


def _convert_column(series: pd.Series) -> tuple[pd.Series, str]:
    non_null = series.dropna()
    if non_null.empty:
        return series, ROLE_EMPTY

    if pd.api.types.is_bool_dtype(series):
        return series.astype(str), ROLE_CATEGORICAL
    if pd.api.types.is_numeric_dtype(series):
        return series, ROLE_NUMERIC
    if pd.api.types.is_datetime64_any_dtype(series):
        return series, ROLE_DATETIME

    datetime_format = _match_datetime_format(non_null)
    if datetime_format is not None:
        return pd.to_datetime(series, errors="coerce", format=datetime_format), ROLE_DATETIME

    if _is_numeric(non_null):
        return pd.to_numeric(series.map(_clean_number), errors="coerce"), ROLE_NUMERIC

    unique_ratio = non_null.nunique() / len(non_null)
    stripped = series.map(lambda v: v.strip() if isinstance(v, str) else v)
    return stripped, (ROLE_CATEGORICAL if unique_ratio <= 0.5 else ROLE_TEXT)


def _match_datetime_format(non_null: pd.Series) -> str | None:
    """Формат, за яким >=90% значень парсяться як дати, або None."""
    for fmt in _DATETIME_FORMATS:
        parsed = pd.to_datetime(non_null, format=fmt, errors="coerce")
        if float(parsed.notna().mean()) >= _DATETIME_THRESHOLD:
            return fmt
    return None


def _is_numeric(non_null: pd.Series) -> bool:
    direct = pd.to_numeric(non_null, errors="coerce")
    if float(direct.notna().mean()) >= _CONVERSION_THRESHOLD:
        return True
    cleaned = non_null.map(_clean_number)
    indirect = pd.to_numeric(cleaned, errors="coerce")
    return float(indirect.notna().mean()) >= _CONVERSION_THRESHOLD


def _clean_number(value):
    """'1 234,56' -> '1234.56'; прибирає пробіли/NBSP, кому замінює на крапку."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = _NUM_CLEAN_RE.sub("", str(value))
    if not text:
        return None
    return text.replace(",", ".")
