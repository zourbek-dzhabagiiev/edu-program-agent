"""Пробный запуск шага «Оценочные материалы» через работающий сервис: POST /run, затем POST /projects/{id}/assessment.
Запуск:  .venv/bin/python scripts/try_assessment.py [номер запроса из examples/requests.json, по умолчанию 01] [адрес]
Стоимость: каркас около 0,4 ₽ плюс по одному вызову на модуль (оценка 0,3-0,6 ₽ за модуль; проверьте остаток лимита).
Результат: печать сводки и файлы в data/try/assessment/ (в git не попадают): assessment.json, program.docx, gift.txt, moodle.xml, tests.csv.
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
want = sys.argv[1] if len(sys.argv) > 1 else "01"
base = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8000"
requests = json.loads((ROOT / "examples" / "requests.json").read_text(encoding="utf-8"))
case = next((r for r in requests if str(r["id"]) == want), None)
if case is None:
    sys.exit(f"Нет запроса {want}. Есть: {', '.join(str(r['id']) for r in requests)}")
out = ROOT / "data" / "try" / "assessment"
out.mkdir(parents=True, exist_ok=True)


def call(method, path, body=None, timeout=900):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data, {"content-type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path}: HTTP {e.code}\n{e.read().decode('utf-8', 'replace')}")


t0 = time.time()
run = json.loads(call("POST", "/run", {"text": case["text"], "answers": case.get("answers")}))
pid = run["projectId"]
t1 = time.time()
print(f"Каркас: {t1 - t0:.0f} с, {run['usage']['cost_rub']} ₽, ok={run['ok']}, проект {pid}")
if not run.get("skeleton"):
    sys.exit("Каркас не построен: " + json.dumps(run.get("errors"), ensure_ascii=False))

kit = json.loads(call("POST", f"/projects/{pid}/assessment"))
t2 = time.time()
(out / "assessment.json").write_text(json.dumps(kit, ensure_ascii=False, indent=2), encoding="utf-8")
total = kit["usage"]["cost_rub"]
print(f"Оценочные материалы: {t2 - t1:.0f} с, всего с каркасом {total} ₽, ok={kit['ok']}")
for m in kit["modules"]:
    print(f"  {m['moduleId']}: вопросов {len(m['questions'])}, заданий {len(m['tasks'])}, попыток {m.get('attempts', '-')}, ошибок {len(m['errors'])}, замечаний рецензента {m.get('flagged', 0)}{', исправлено повтором' if m.get('repaired') else ''}{'' if m.get('reviewed', True) else (', рецензент не запускался из-за ошибок проверки' if m['errors'] else ', РЕЦЕНЗЕНТ НЕ ОТРАБОТАЛ')}")
    for item in m["questions"] + m["tasks"]:
        if item.get("review"):
            print("    ?", item["id"], item["review"])
    for e in m["errors"]:
        print("    !", e)
print("Проверяется меньше двух средствами:", kit["uncovered"] or "нет")
print("Распределение ключей A/B/C/D:", [sum(1 for m in kit["modules"] for q in m["questions"] if q["answer"] == i) for i in range(4)])

import os  # noqa: E402

usage_file = Path(os.environ.get("DATA_DIR", ROOT / "data")) / "projects" / pid / "usage.json"
if usage_file.is_file():
    groups = {}
    for step, v in json.loads(usage_file.read_text(encoding="utf-8"))["by_step"].items():
        g = groups.setdefault(step.split(":")[0], {"calls": 0, "completion_tokens": 0, "cost_rub": 0.0})
        g["calls"] += v["calls"]
        g["completion_tokens"] += v["completion_tokens"]
        g["cost_rub"] += v["cost_rub"]
    print("Расход по шагам:")
    for name, g in sorted(groups.items(), key=lambda x: -x[1]["cost_rub"]):
        print(f"  {name}: {g['calls']} вызовов, {g['completion_tokens']} токенов вывода, {g['cost_rub']:.2f} ₽")

for fmt, name in (("docx", "program.docx"), ("gift", "gift.txt"), ("moodle-xml", "moodle.xml"), ("csv", "tests.csv")):
    (out / name).write_bytes(call("GET", f"/projects/{pid}/export/{fmt}"))
print("Файлы:", out)
first = next((q for m in kit["modules"] for q in m["questions"]), None)
if first:
    print("\nПример вопроса:", json.dumps(first, ensure_ascii=False, indent=2))
