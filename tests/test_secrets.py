import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ASSIGNMENT = re.compile(r"""(?i)(api[_-]?key|secret|password|token)["']?\s*[:=]\s*["']?[A-Za-z0-9_\-.]{20,}""")
BEARER = re.compile(r"Bearer\s+[A-Za-z0-9._\-]{30,}")
SKIP_PREFIXES = ("frontend/dist/",)
SKIP_FILES = {"frontend/package-lock.json"}


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git недоступен")
    return [n for n in out.splitlines() if n not in SKIP_FILES and not n.startswith(SKIP_PREFIXES)]


def test_patterns_catch_typical_leaks():
    key = "sk-abcdefghijklmnopqrstuvwxyz123"
    for line in ("LLM_API_KEY=" + key, "API_" + "TOKEN=" + key, 'export LLM_API_KEY="' + key + '"', '"apiKey": "' + key + '"',
                 "Authorization: Bearer " + key + "0123"):
        assert ASSIGNMENT.search(line) or BEARER.search(line), line
    assert not ASSIGNMENT.search("LLM_API_KEY=") and not ASSIGNMENT.search("# API_TOKEN=")


def test_no_secrets_in_tracked_files():
    found = []
    for name in tracked_files():
        path = ROOT / name
        if not path.is_file() or path.stat().st_size > 1_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in (ASSIGNMENT, BEARER):
            if pattern.search(text):
                found.append(f"{name}: {pattern.search(text).group(0)[:40]}")
    assert not found, found
