"""Промпти, пост-перевірка чисел і retry-оркестрація (етап 4 плану, розділ 4.3).

Пост-перевірка: кожне число у тексті LLM має бути присутнім у facts
(з допуском заокруглення); інакше — retry з фідбеком, а після вичерпання
спроб — детермінований шаблонний наратив без жодного числа поза facts.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError, field_validator

from app.core.llm import LLMClient, LLMConnectionError, LLMError

SYSTEM_PROMPT = (
    "Ти — досвідчений бізнес-аналітик. Ти отримуєш детерміновано обчислені факти "
    "про таблицю даних і перетворюєш їх на зв'язну історію українською мовою. "
    "Тобі заборонено використовувати будь-які числа, яких немає у фактах, "
    "і обчислювати нові числа самостійно. Якщо фактів недостатньо для висновку — "
    "пиши це прямо. Відповідай СТРОГО валідним JSON без markdown-обгорток."
)

_SCHEMA_HINT = """{
  "executive_summary": "2-3 речення: що це за дані і головна знахідка",
  "sections": [
    {"title": "коротка назва", "text": "1-4 речення аналізу"}
  ],
  "recommendations": ["конкретна дія на основі фактів"],
  "chart_captions": {}
}"""

_RULES = [
    "1. Використовуй ЛИШЕ числа, що є у фактах. Не рахуй нових середніх, сум, відсотків.",
    "2. Заокруглювати можна (52.63 -> 52.6, 52.6, 53 або 52), змінювати значення — ні.",
    "3. Якщо фактів недостатньо для висновку — напиши це прямо, не вигадуй.",
    "4. Секцій — від 2 до 4. Рекомендацій — від 1 до 5, кожна спирається на конкретний факт.",
    "5. Мова — українська, тон діловий і чіткий.",
    '6. "chart_captions" лиши порожнім об\'єктом {}.',
    "7. Поверни валідний JSON. Заборонені markdown-огорточки на кшталт ```json.",
]

# ---------- схема відповіді ----------


class NarrativeSection(BaseModel):
    title: str
    text: str

    @field_validator("title", "text")
    @classmethod
    def _not_empty(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("занадто короткий текст (мінімум 3 символи)")
        return v


class NarrativeReport(BaseModel):
    executive_summary: str
    sections: list[NarrativeSection]
    recommendations: list[str]
    chart_captions: dict[str, str] = {}

    @field_validator("executive_summary")
    @classmethod
    def _summary_not_empty(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 20:
            raise ValueError("executive_summary занадто короткий (мінімум 20 символів)")
        return v

    @field_validator("sections")
    @classmethod
    def _sections_range(cls, v: list[NarrativeSection]) -> list[NarrativeSection]:
        if not (1 <= len(v) <= 6):
            raise ValueError("секцій має бути від 1 до 6")
        return v

    @field_validator("recommendations")
    @classmethod
    def _recommendations_clean(cls, v: list[str]) -> list[str]:
        cleaned = [r.strip() for r in v if r and r.strip()]
        if len(cleaned) != len(v):
            raise ValueError("у рекомендаціях є порожні рядки")
        return cleaned


# ---------- промпт ----------


def build_storyteller_prompt(facts: dict, feedback: str | None = None) -> str:
    facts_json = json.dumps(facts, ensure_ascii=False)
    parts = [
        "ФАКТИ ПРО ДАНІ (обчислені кодом, детерміновано):",
        facts_json,
        "",
        "ЗАВДАННЯ: напиши історію даних за схемою:",
        _SCHEMA_HINT,
        "",
        "ПРАВИЛА:",
        *["- " + r for r in _RULES],
    ]
    if feedback:
        parts += [
            "",
            f"УВАГА, ПОПЕРЕДНЯ СПРОБА НЕ ПРОЙШЛА ПЕРЕВІРКУ: {feedback}",
            "Виправ ці проблеми та спробуй ще раз.",
        ]
    return "\n".join(parts)


# ---------- пост-перевірка чисел ----------

# мінус — частина числа лише якщо перед ним не стоїть цифра (щоб "2024-06" не давало -6)
_NUM_RE = re.compile(r"(?<!\d)-?\d+(?:[.,]\d+)?")
# числа з пробілами-тисячами: "170 500"
_SPACED_NUM_RE = re.compile(r"(?<!\d)\d{1,3}(?: \d{3})+(?!\d)")


def _representations(value: float) -> set[float]:
    """Допустимі текстові форми числа: точне, заокруглене до 3/2/1/0 знаків, цілочисельне, та жадні |x|."""
    reps: set[float] = set()
    for base in (value, abs(value)):
        reps.add(base)
        reps.add(float(int(base)))  # 52.63 -> 52 (усічення, розмовна форма)
        for digits in (1, 2, 3):
            reps.add(round(base, digits))
        reps.add(round(base))  # 52.63 -> 53.0
    return reps


def _iter_numbers(text: str):
    """Числа з тексту: спершу '170 500' як одне, потім звичайні (кома = десяткова)."""
    consumed: list[str] = []

    def _spaced(match: re.Match) -> str:
        consumed.append(match.group())
        return "\x00"

    masked = _SPACED_NUM_RE.sub(_spaced, text)
    for raw in consumed:
        yield raw, float(raw.replace(" ", "").replace(",", "."))
    for match in _NUM_RE.finditer(masked):
        raw = match.group()
        yield raw, float(raw.replace(",", "."))


def collect_fact_numbers(facts: dict) -> set[float]:
    """Усі допустимі числа: з числових значень facts і з чисел у рядкових значеннях (дати, періоди)."""
    allowed: set[float] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                walk(value)
        elif isinstance(node, bool):
            return  # bool — підклас int, пропускаємо
        elif isinstance(node, (int, float)):
            allowed.update(_representations(float(node)))
        elif isinstance(node, str):
            normalized = node.replace(",", ".")
            for _, number in _iter_numbers(normalized):
                allowed.update(_representations(number))

    walk(facts)
    return allowed


def verify_numbers(text: str, facts: dict) -> list[str]:
    """Числа з text, яких немає у facts (з допуском заокруглення). Повертає сирі фрагменти."""
    allowed = collect_fact_numbers(facts)
    unknown: list[str] = []
    for raw, number in _iter_numbers(text):
        if not any(abs(number - rep) < 1e-9 for rep in allowed):
            unknown.append(raw)
    return unknown


def verify_report_numbers(report: NarrativeReport, facts: dict) -> dict[str, list[str]]:
    """Пост-перевірка всіх текстових полів звіту. Ключ — поле, значення — невідомі числа."""
    fields: dict[str, str] = {"executive_summary": report.executive_summary}
    fields.update({f"sections[{i}].text": s.text for i, s in enumerate(report.sections)})
    fields.update({f"recommendations[{i}]": r for i, r in enumerate(report.recommendations)})
    fields.update({f"chart_captions[{k}]": v for k, v in report.chart_captions.items()})

    violations: dict[str, list[str]] = {}
    for field, text in fields.items():
        unknown = verify_numbers(text, facts)
        if unknown:
            violations[field] = unknown
    return violations


# ---------- retry-оркестрація ----------


def generate_narrative(
    facts: dict,
    client: LLMClient,
    max_retries: int = 3,
) -> tuple[NarrativeReport, dict]:
    """Retry-цикл: LLM -> валідація схеми -> пост-перевірка чисел -> fallback.

    Повертає (звіт, мета) де мета:
      provider: "llm" | "fallback"
      attempts: список описів невдалих спроб
      violations: порушення чисел у фінальному тексті (для fallback — {})
    """
    attempts: list[dict] = []
    feedback: str | None = None

    for attempt in range(1, max_retries + 1):
        try:
            prompt = build_storyteller_prompt(facts, feedback=feedback)
            raw = client.generate_raw(system=SYSTEM_PROMPT, prompt=prompt)
            report = NarrativeReport.model_validate(raw)
        except LLMConnectionError as exc:
            # сервер недоступний — ретраї безглузді
            attempts.append({"attempt": attempt, "stage": "connection", "error": str(exc)})
            break
        except LLMError as exc:
            feedback = f"відповідь непридатна: {exc}"
            attempts.append({"attempt": attempt, "stage": "llm_response", "error": str(exc)})
            continue
        except ValidationError as exc:
            feedback = f"JSON не пройшов валідацію схеми: {str(exc)[:300]}"
            attempts.append({"attempt": attempt, "stage": "schema", "error": str(exc)[:300]})
            continue

        violations = verify_report_numbers(report, facts)
        if not violations:
            return report, {"provider": "llm", "attempts": attempts, "violations": {}}
        details = "; ".join(f"{field}: {nums}" for field, nums in list(violations.items())[:3])
        feedback = f"ці числа не містяться у фактах — {details}"
        attempts.append({"attempt": attempt, "stage": "numbers", "error": feedback})

    return fallback_narrative(facts), {
        "provider": "fallback",
        "attempts": attempts,
        "violations": {},
    }


# ---------- детермінований fallback ----------


def _plural(n: int, one: str, few: str, many: str) -> str:
    """Українська множина: 1 дублікат, 2 дублікати, 5 дублікатів, 11 дублікатів."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def fallback_narrative(facts: dict) -> NarrativeReport:
    """Шаблонний звіт суто з фактів — видається завжди, навіть якщо LLM недоступний."""
    schema = facts.get("schema", {})
    n_rows, n_cols = schema.get("n_rows", 0), schema.get("n_columns", 0)
    duplicate_rows = schema.get("duplicate_rows", 0)

    num_cols = schema.get("numeric_columns", [])
    cat_cols = schema.get("categorical_columns", [])
    dt_cols = schema.get("datetime_columns", [])

    summary = (
        f"Таблиця містить {n_rows} {_plural(n_rows, 'рядок', 'рядки', 'рядків')} "
        f"і {n_cols} {_plural(n_cols, 'колонку', 'колонки', 'колонок')}."
    )
    if dt_cols:
        summary += f" Дані охоплюють період за колонкою «{dt_cols[0]}»."

    sections = [
        NarrativeSection(
            title="Огляд даних",
            text=(
                f"Серед колонок: {len(num_cols)} "
                f"{_plural(len(num_cols), 'числова', 'числові', 'числових')}, "
                f"{len(cat_cols)} {_plural(len(cat_cols), 'категоріальна', 'категоріальні', 'категоріальних')} "
                f"і {len(dt_cols)} {_plural(len(dt_cols), 'колонка', 'колонки', 'колонок')} з датами."
                + (
                    f" Виявлено {duplicate_rows} "
                    f"{_plural(duplicate_rows, 'дублікат', 'дублікати', 'дублікатів')} рядків."
                    if duplicate_rows
                    else ""
                )
            ),
        )
    ]

    timeseries = facts.get("timeseries")
    if timeseries and timeseries.get("metrics"):
        metric = timeseries["metrics"][0]
        growth = metric.get("growth_last_pct")
        if growth is not None:
            direction = "зростання" if growth > 0 else "спад"
            text = (
                f"За метрикою «{metric['column']}» останній період ({metric['last_period']}) — "
                f"{direction} на {abs(growth)}% до попереднього "
                f"({metric['last_period_total']} проти {metric['prev_period_total']})."
            )
        else:
            text = (
                f"За метрикою «{metric['column']}» останній період ({metric['last_period']}): "
                f"{metric['last_period_total']} проти {metric['prev_period_total']} у попередньому."
            )
        sections.append(NarrativeSection(title="Динаміка", text=text))

    outliers = facts.get("outliers", [])
    if outliers:
        worst = outliers[0]
        sections.append(
            NarrativeSection(
                title="Аномалії",
                text=(
                    f"Виявлено {len(outliers)} "
                    f"{_plural(len(outliers), 'аномальне значення', 'аномальні значення', 'аномальних значень')} "
                    f"(метод IQR). Найбільше відхилення — {worst['value']} у колонці "
                    f"«{worst['column']}» (рядок {worst['row']})."
                ),
            )
        )

    recommendations: list[str] = []
    if duplicate_rows:
        recommendations.append(
            f"Виявлено {duplicate_rows} "
            f"{_plural(duplicate_rows, 'дублікат', 'дублікати', 'дублікатів')} рядків — "
            "перевірте експорт даних."
        )
    if outliers:
        worst = outliers[0]
        recommendations.append(
            f"Перевірити джерело значення {worst['value']} у колонці «{worst['column']}»."
        )
    high_missing = [c for c in facts.get("columns", []) if c.get("missing_pct", 0) >= 30]
    if high_missing:
        worst = high_missing[0]
        recommendations.append(
            f"Колонка «{worst['name']}» має {worst['missing_pct']}% пропусків — перевірити дані."
        )

    return NarrativeReport(
        executive_summary=summary,
        sections=sections,
        recommendations=recommendations,
        chart_captions={},
    )
