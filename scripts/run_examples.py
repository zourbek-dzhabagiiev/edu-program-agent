"""Прогон открытых запросов (examples/requests.json) через работающий сервис POST /run.
На ВМ:  .venv/bin/python scripts/run_examples.py [адрес]   (по умолчанию http://localhost:8000)
Результат: examples/results.json. Каждый запрос стоит около 0,4-3 ₽ (проверьте остаток дневного лимита).
Потом на машине разработчика: .venv/bin/python scripts/build_examples_report.py
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
requests = json.loads((ROOT / "examples" / "requests.json").read_text(encoding="utf-8"))

results = {}
for r in requests:
    body = json.dumps({"text": r["text"], "answers": r.get("answers")}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + "/run", body, {"content-type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        data = {"error": str(e)}
    data["seconds"] = round(time.time() - t0, 1)
    results[r["id"]] = data
    sk = data.get("checks", {}) and data["checks"]["totals"]
    print(r["id"], f'{data["seconds"]} с', "ok" if data.get("ok") else "ОШИБКИ/СБОЙ", sk and f'сумма {sk["sum"]:g}/{sk["requested"]:g}', data.get("usage", {}).get("cost_rub"), data.get("error", ""))

out = ROOT / "examples" / "results.json"
out.write_text(json.dumps(results, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print("Записано:", out, out.stat().st_size, "байт")
