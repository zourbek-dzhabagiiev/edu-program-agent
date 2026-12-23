"""Проверка на настоящем шлюзе Cloud.ru: запускает tests/live и пишет examples/live_check.json (~3 ₽).

Запуск:  .venv/bin/python scripts/live_check.py && cat examples/live_check.json
Ключ в файл не попадает. Нужны адрес и ключ шлюза в окружении (LLM_BASE_URL и LLM_API_KEY).
"""
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples" / "live_check.json"


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        junit, facts_path = Path(tmp) / "junit.xml", Path(tmp) / "facts.json"
        env = dict(__import__("os").environ, LIVE_FACTS_PATH=str(facts_path))
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-m", "live", "-q", f"--junitxml={junit}"], cwd=ROOT, env=env
        )
        tests = []
        if junit.exists():
            for case in ET.parse(junit).getroot().iter("testcase"):
                bad = case.find("failure") is not None or case.find("error") is not None
                skipped = case.find("skipped") is not None
                tests.append({
                    "name": case.get("name"),
                    "passed": not bad and not skipped,
                    "skipped": skipped,
                    "seconds": round(float(case.get("time", 0)), 2),
                })
        facts = json.loads(facts_path.read_text(encoding="utf-8")) if facts_path.exists() else {}
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    msk = timezone(timedelta(hours=3))
    result = {
        "date": datetime.now(msk).strftime("%Y-%m-%d %H:%M МСК"),
        "commit": commit,
        "python": sys.version.split()[0],
        "tests": tests,
        "cost_rub": round(facts.get("cost_rub", 0.0), 4),
        "models": facts.get("models", []),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
