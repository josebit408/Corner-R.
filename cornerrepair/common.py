"""Shared settings for the schematic experiment."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LIMITS = json.loads((ROOT / "cornerrepair" / "limits.json").read_text())


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def once(text, original, replacement):
    need(text.count(original) == 1, f"Unexpected template for {original!r}")
    return text.replace(original, replacement)
