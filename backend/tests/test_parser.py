from pathlib import Path

import pytest

from app.core.parser import ParseLimits, ParsingError, parse_table

FIXTURES = Path(__file__).parent / "fixtures"


def parse(name: str, **kwargs):
    return parse_table(name, (FIXTURES / name).read_bytes(), **kwargs)


def column(table, name_prefix: str):
    return next(c for c in table.columns if c.name.startswith(name_prefix))


class TestSalesCp1251:
    def test_encoding_detected(self):
        table = parse("sales_cp1251.csv")
        assert "1251" in (table.encoding or "").lower()

    def test_ukrainian_header_intact(self):
        table = parse("sales_cp1251.csv")
        names = [c.name for c in table.columns]
        assert names[:2] == ["Місяць", "Регіон"]

    def test_decimal_comma_numeric(self):
        table = parse("sales_cp1251.csv")
        income = column(table, "Дохід")
        assert income.role == "numeric"
        # дублікати НЕ видаляємо — тому 170500 (серпень, Київ) входить двічі
        assert table.df["Дохід, грн"].sum() == pytest.approx(2158501.50)

    def test_missing_value_reported_not_dropped_silently(self):
        table = parse("sales_cp1251.csv")
        income = column(table, "Дохід")
        # один рядок без доходу + дублікат рядка з доходом
        assert table.df["Дохід, грн"].isna().sum() == 1
        assert income.missing_pct > 0

    def test_duplicate_counted_not_removed(self):
        table = parse("sales_cp1251.csv")
        assert table.n_rows_source == 25  # 24 + дублікат
        assert table.duplicate_rows == 1

    def test_categorical_roles(self):
        table = parse("sales_cp1251.csv")
        assert column(table, "Регіон").role == "categorical"
        assert column(table, "Конверсія").role == "numeric"


class TestHrDirtyXlsx:
    def test_title_rows_skipped(self):
        table = parse("hr_dirty.xlsx")
        names = [c.name for c in table.columns]
        assert names == ["ПІБ", "Дата найму", "Відділ", "Зарплата, грн"]

    def test_string_dates_typed_as_datetime(self):
        table = parse("hr_dirty.xlsx")
        assert column(table, "Дата найму").role == "datetime"
        assert str(table.df["Дата найму"].dtype).startswith("datetime64")

    def test_salary_with_spaces_numeric_and_missing(self):
        table = parse("hr_dirty.xlsx")
        salary = column(table, "Зарплата")
        assert salary.role == "numeric"
        assert table.df["Зарплата, грн"].isna().sum() == 2  # два пропуски з 10 рядків

    def test_duplicate_counted(self):
        table = parse("hr_dirty.xlsx")
        assert table.n_rows_source == 10
        assert table.duplicate_rows == 1


class TestFinanceUtf8Bom:
    def test_bom_handling(self):
        table = parse("finance_utf8bom.csv")
        assert table.encoding == "utf-8-sig"
        assert table.columns[0].name == "Дата"  # без \ufeff

    def test_iso_dates(self):
        table = parse("finance_utf8bom.csv")
        assert column(table, "Дата").role == "datetime"

    def test_negative_numbers(self):
        table = parse("finance_utf8bom.csv")
        profit = table.df["Прибуток"]
        assert profit.min() < 0
        assert column(table, "Прибуток").role == "numeric"

    def test_high_cardinality_is_text(self):
        table = parse("finance_utf8bom.csv")
        assert column(table, "Нотатки").role == "text"

    def test_missing_notes_allowed(self):
        table = parse("finance_utf8bom.csv")
        assert table.df["Нотатки"].isna().sum() == 2


class TestEdges:
    def test_row_limit_warning_and_truncation(self):
        table = parse("finance_utf8bom.csv", limits=ParseLimits(max_rows=5))
        assert table.n_rows_source == 5
        assert any ("рядків" in w for w in table.warnings)

    def test_column_limit(self):
        table = parse("sales_cp1251.csv", limits=ParseLimits(max_columns=2))
        assert len(table.columns) == 2
        assert any ("колонок" in w for w in table.warnings)

    def test_unsupported_extension(self):
        with pytest.raises(ParsingError, match="Непідтримуваний формат"):
            parse_table("notes.txt", b"some data")

    def test_empty_file(self):
        with pytest.raises(ParsingError, match="порожній"):
            parse_table("empty.csv", b"")

    def test_header_only_csv(self):
        with pytest.raises(ParsingError, match="рядка даних"):
            parse_table("header.csv", b"alpha,beta\n")

    def test_preview_capped(self):
        table = parse("sales_cp1251.csv")
        assert len(table.preview(n=5)) == 5
        first = table.preview(n=1)[0]
        assert first["Регіон"] == "Київ"
