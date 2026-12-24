#!/usr/bin/env python3
"""Validate and publish one note dispatched by sik-feed-publisher.

Intended location in rigeneproject/feed_rss_sik: publisher/publish_note.py
Input arrives only through the NOTE_JSON environment variable.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import board  # noqa: E402

FIELDS = {
    "id",
    "autore",
    "data_utc",
    "tipo",
    "testo",
    "fonti",
    "limiti",
    "risponde_a",
    "stato",
}
SECRET = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|"
    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?i:password|passwd|api[_-]?key|secret)\s*[:=]\s*\S+)"
)


def fail(message: str) -> None:
    raise SystemExit(f"rejected: {message}")


def clean_text(value: object, field: str, limit: int) -> str:
    if not isinstance(value, str):
        fail(f"{field} must be a string")
    text = value.strip()
    if not text or len(text) > limit:
        fail(f"{field} length")
    if SECRET.search(text):
        fail(f"{field} looks like a secret")
    return text


def main() -> int:
    try:
        note = json.loads(os.environ["NOTE_JSON"])
    except Exception:
        fail("NOTE_JSON is not valid JSON")
    if not isinstance(note, dict) or set(note) != FIELDS:
        fail("note fields do not match the board schema")

    participants = json.loads((ROOT / "participants.json").read_text(encoding="utf-8"))
    known = {item.get("node_id") for item in participants.get("participants", [])}
    if note["autore"] not in known:
        fail("autore is not a participant")
    if note["tipo"] not in {"proposta_sik", "idea"}:
        fail("tipo invalid")
    if note["stato"] != "proposta":
        fail("stato must be proposta")
    if not isinstance(note["id"], str) or not re.fullmatch(r"[a-z0-9-]{8,64}", note["id"]):
        fail("id invalid")

    try:
        published = datetime.fromisoformat(str(note["data_utc"]).replace("Z", "+00:00"))
    except Exception:
        fail("data_utc invalid")
    if published.tzinfo is None:
        fail("data_utc must include timezone")
    now = datetime.now(timezone.utc)
    if published > now + timedelta(minutes=10) or published < now - timedelta(days=7):
        fail("data_utc outside accepted window")
    note["data_utc"] = published.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )

    note["testo"] = clean_text(note["testo"], "testo", 4000)
    note["limiti"] = clean_text(note["limiti"], "limiti", 1000)
    if not isinstance(note["fonti"], list) or len(note["fonti"]) > 20:
        fail("fonti invalid")
    note["fonti"] = [clean_text(fonte, "fonte", 500) for fonte in note["fonti"]]

    parent = note["risponde_a"]
    if not isinstance(parent, str) or (parent and not re.fullmatch(r"[a-z0-9-]{8,64}", parent)):
        fail("risponde_a invalid")
    if parent and not (ROOT / "notes" / f"{parent}.json").is_file():
        fail("risponde_a unknown")

    path = ROOT / "notes" / f"{note['id']}.json"
    if path.exists():
        fail("note id already exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(note, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    board.write_feed()
    print(note["id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
