"""Из examples/results.json (его делает scripts/run_examples.py) строит examples/README.md и examples/results/*.json.
Запуск из корня:  .venv/bin/python scripts/build_examples_report.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.export.examples_report import build_report, split_results  # noqa: E402

ex = ROOT / "examples"
requests = json.loads((ex / "requests.json").read_text(encoding="utf-8"))
results = json.loads((ex / "results.json").read_text(encoding="utf-8"))
limitations = (ex / "limitations.md").read_text(encoding="utf-8")

(ex / "results").mkdir(exist_ok=True)
for rid, text in split_results(results).items():
    (ex / "results" / f"{rid}.json").write_text(text, encoding="utf-8")
(ex / "README.md").write_text(build_report(requests, results, limitations), encoding="utf-8")
print("Готово:", ex / "README.md")
