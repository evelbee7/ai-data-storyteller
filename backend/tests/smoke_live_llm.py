"""Живий smoke-тест етапу 4: реальний Ollama + реальна модель qwen.

Запуск (поза pytest, за наявності Ollama):
    python tests/smoke_live_llm.py [назва_fixture] [модель]

Демонструє повний конвеєр: parser -> facts -> LLM (JSON-режим) ->
валідація схеми -> пост-перевірка чисел -> (за потреби) retry/fallback.
"""

import json
import sys
import time
from pathlib import Path

from app.core.facts import compute_facts
from app.core.llm import LLMClient
from app.core.narrative import build_storyteller_prompt, generate_narrative
from app.core.parser import parse_table

FIXTURES = Path(__file__).parent / "fixtures"


def main() -> int:
    fixture = sys.argv[1] if len(sys.argv) > 1 else "sales_cp1251.csv"
    model = sys.argv[2] if len(sys.argv) > 2 else "qwen2.5:7b"
    timeout_s = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    max_retries = int(sys.argv[4]) if len(sys.argv) > 4 else 3

    data = (FIXTURES / fixture).read_bytes()
    table = parse_table(fixture, data)
    facts = compute_facts(table).to_dict()

    prompt = build_storyteller_prompt(facts)
    print(f"[1] {fixture}: {table.n_rows_source} рядків, {len(table.columns)} колонок")
    print(f"[2] facts: кореляцій={len(facts['correlations'])}, "
          f"груп={len(facts['groups'])}, викидів={len(facts['outliers'])}, "
          f"timeseries={'так' if facts['timeseries'] else 'ні'}")
    print(f"[3] промпт: {len(prompt)} символів (~{len(prompt) // 4} токенів)")

    # 1200 токенів: український наратив із секціями не вміщується в менше
    # (700 обрізало JSON — бачили у живому тесті 2026-08-22)
    client = LLMClient("http://localhost:11434", model, timeout_s=timeout_s, num_predict=1200)
    started = time.monotonic()
    report, meta = generate_narrative(facts, client, max_retries=max_retries)
    elapsed = time.monotonic() - started

    print(f"[4] провайдер: {meta['provider']}, час: {elapsed:.1f}с, "
          f"невдалих спроб: {len(meta['attempts'])}")
    for attempt in meta["attempts"]:
        print(f"    спроба {attempt['attempt']} ({attempt['stage']}): {attempt['error'][:120]}")

    print("\n===== EXECUTIVE SUMMARY =====")
    print(report.executive_summary)
    for section in report.sections:
        print(f"\n## {section.title}")
        print(section.text)
    print("\n===== РЕКОМЕНДАЦІЇ =====")
    for i, rec in enumerate(report.recommendations, 1):
        print(f"{i}. {rec}")

    print("\n===== ПЕРЕВІРКА =====")
    final_violations = meta.get("violations", {})
    if meta["provider"] == "llm" and not final_violations:
        print("усі числа у тексті підтверджені фактами — ОК")
    print(json.dumps({"provider": meta["provider"], "violations": final_violations},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
