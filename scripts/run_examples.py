"""Прогон открытых запросов (examples/requests.json) через работающий сервис POST /run.
Запуск:  .venv/bin/python scripts/run_examples.py [адрес] [--full]   (по умолчанию http://localhost:8000)
Без --full: приём и каркас, около 0,4-3 ₽ на запрос.
С --full: ещё комплект материалов, лекции и слайды первого модуля с лекциями, отчёт самопроверки и выгрузка
.docx и .pptx в examples/files/<id>/. Все шесть запросов около 50 ₽: проверьте остаток дневного лимита.
Если на сервисе задан API_TOKEN, передайте его в переменной окружения API_TOKEN.
Потом на машине разработчика: .venv/bin/python scripts/build_examples_report.py
"""
import http.cookiejar
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
args = [a for a in sys.argv[1:] if not a.startswith("--")]
full = "--full" in sys.argv
base = (args[0] if args else "http://localhost:8000").rstrip("/")
requests = json.loads((ROOT / "examples" / "requests.json").read_text(encoding="utf-8"))

opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
headers = {"content-type": "application/json"}
if os.environ.get("API_TOKEN"):
    headers["authorization"] = "Bearer " + os.environ["API_TOKEN"]


def fetch(path, body=None, timeout=600):
    req = urllib.request.Request(base + path, body, headers if body is not None else {}, method="POST" if body is not None else "GET")
    with opener.open(req, timeout=timeout) as resp:
        return resp.read()


def save_files(rid, data):
    """Отчёт, .docx и .pptx проекта; сбой одного файла не мешает остальным."""
    pid = data.get("projectId")
    folder = ROOT / "examples" / "files" / rid
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, path in (("report.json", "/report"), ("программа.docx", "/export/docx")):
        try:
            raw = fetch(f"/projects/{pid}{path}")
            (folder / name).write_bytes(raw)
            files[name] = len(raw)
            if name == "report.json":
                data["report"] = json.loads(raw.decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            files[name] = f"не получен: {e}"
    ready = [r["moduleId"] for r in (data.get("lectures") and [data["lectures"]] or []) if r.get("lectures")]
    if ready:
        try:
            raw = fetch(f"/projects/{pid}/export/pptx?module={ready[0]}")
            (folder / f"слайды_{ready[0]}.pptx").write_bytes(raw)
            files[f"слайды_{ready[0]}.pptx"] = len(raw)
        except Exception as e:  # noqa: BLE001
            files["pptx"] = f"не получен: {e}"
    else:
        files["pptx"] = "лекции не созданы"
    data["files"] = files


results = {}
for r in requests:
    payload = {"text": r["text"], "answers": r.get("answers")}
    if full:
        payload.update(assessment=True, lectures=True)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    t0 = time.time()
    try:
        data = json.loads(fetch("/run", body).decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        data = {"error": str(e)}
    data["seconds"] = round(time.time() - t0, 1)
    if full and data.get("projectId") and data.get("skeleton"):
        save_files(r["id"], data)
    results[r["id"]] = data
    sk = data.get("checks", {}) and data["checks"]["totals"]
    print(r["id"], f'{data["seconds"]} с', "ok" if data.get("ok") else "ОШИБКИ/СБОЙ", sk and f'сумма {sk["sum"]:g}/{sk["requested"]:g}', data.get("usage", {}).get("cost_rub"), data.get("error", ""))

out = ROOT / "examples" / "results.json"
out.write_text(json.dumps(results, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print("Записано:", out, out.stat().st_size, "байт")
