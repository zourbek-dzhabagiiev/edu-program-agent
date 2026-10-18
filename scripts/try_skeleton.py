"""Пробный запуск «Приём» и «Каркас» на настоящей модели. Нужны адрес и ключ шлюза (LLM_* или OPENAI_*, заданы на ВМ).

Запуск из корня репозитория:
  .venv/bin/python scripts/try_skeleton.py              # запрос 1 (16 ч)
  .venv/bin/python scripts/try_skeleton.py "свой запрос"
Результат: печать в консоль и data/try/skeleton.json (в git не попадает).
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.llm import LLMClient, CloudRuGatewayBackend, UsageTracker  # noqa: E402
from app.pipeline.intake import build_questions, parse_request  # noqa: E402
from app.pipeline.skeleton import build_skeleton, final_checks  # noqa: E402

DEFAULT = (
    "Подготовьте общеразвивающую программу «Первые шаги в Python» для школьников из 8 и 9 классов, "
    "которые раньше не программировали. Всего 16 часов, заниматься очно два раза в неделю по 2 часа. "
    "На практику отведите минимум половину времени. Финал курса: защита мини-проекта "
    "(подойдёт несложная игра или чат-бот)."
)

text = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
out = ROOT / "data" / "try"
out.mkdir(parents=True, exist_ok=True)

usage = UsageTracker(out / "usage.json")
client = LLMClient(CloudRuGatewayBackend(), usage)

t0 = time.time()
req = parse_request(client, text)
print("== Приём ==", f"({time.time() - t0:.1f} с)")
print(json.dumps(req.to_dict(), ensure_ascii=False, indent=2))
questions = build_questions(req)
if questions:
    print("Вопросов осталось:", [q["id"] for q in questions])
if not req.volume:
    sys.exit("Объём неизвестен, каркас не строим.")

t1 = time.time()
res = build_skeleton(client, req)
print(f"\n== Каркас == {time.time() - t1:.1f} с, попыток {res.attempts}, {'сошёлся' if res.ok else 'С ОШИБКАМИ'}")
for n in res.notes:
    print("  пометка:", n)
for e in res.errors:
    print("  ошибка:", e)
if res.value is not None:
    sk = res.value
    for m in sk.modules:
        print(f"{m.title} ({m.planned_hours:g} ч)")
        for t in m.topics:
            h = t.hours
            print(f"   {t.id} {t.title}: лек {h.lec:g} / пр {h.pr:g} / лаб {h.lab:g} / срс {h.srs:g}  -> {','.join(t.outcome_ids)}")
    print("Аттестация:", sk.attestation.form, f"{sk.attestation.hours:g} ч")
    c = final_checks(sk, req)
    print(f"Сумма {c.sum:g} из {c.requested:g} ч, практика {c.practice:g} ч, покрыто {c.covered}/{c.total_outcomes}")
    (out / "skeleton.json").write_text(json.dumps(sk.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

total = usage.summary()["total"]
print("\nРасход:", json.dumps(total, ensure_ascii=False))
for r in usage.records:
    print(f"  {r.step}: вход {r.prompt_tokens}, выход {r.completion_tokens}, {r.cost_rub:.4f} ₽")
