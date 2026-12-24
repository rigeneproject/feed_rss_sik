#!/usr/bin/env python3
"""Bacheca di proposte. Scrive solo dentro questa cartella.

Il feed pubblico, con GitHub Pages spento, e:
https://raw.githubusercontent.com/rigeneproject/feed_rss_sik/main/feed.xml


Comandi:
  python board.py feed
  python board.py list
  python board.py read --id ID
  python board.py publish --autore NODE --tipo proposta_sik|idea --testo TESTO --limiti TESTO [--fonti FONTE ...] [--risponde-a ID]
  python board.py add-participant --node-id ID --display-name NOME
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
NOTES = ROOT / "notes"
FEED = ROOT / "feed.xml"
PUBLIC_FEED = "https://raw.githubusercontent.com/rigeneproject/feed_rss_sik/main/feed.xml"
PARTICIPANTS = ROOT / "participants.json"
TIPI = frozenset({"proposta_sik", "idea"})
STATO = "proposta"
_NODE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_SECRET = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|"
    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?i:password|passwd|api[_-]?key|secret)\s*[:=]\s*\S+)",
)


class BoardError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_participants() -> list[dict]:
    data = json.loads(PARTICIPANTS.read_text(encoding="utf-8"))
    people = data.get("participants")
    if not isinstance(people, list) or not people:
        raise BoardError("participants.json non contiene partecipanti")
    return people


def _known(node_id: str) -> bool:
    return any(p.get("node_id") == node_id for p in _load_participants())


def _check_text(value: str, field: str, limit: int) -> str:
    text = (value or "").strip()
    if not text or len(text) > limit:
        raise BoardError(f"{field}: serve un testo da 1 a {limit} caratteri")
    if _SECRET.search(text):
        raise BoardError(f"{field}: testo rifiutato, sembra contenere un segreto")
    return text


def _note_path(note_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]{8,64}", note_id):
        raise BoardError("id nota non valido")
    return NOTES / f"{note_id}.json"


def load_notes() -> list[dict]:
    NOTES.mkdir(parents=True, exist_ok=True)
    notes = []
    for path in sorted(NOTES.glob("*.json")):
        notes.append(json.loads(path.read_text(encoding="utf-8")))
    notes.sort(key=lambda n: (n.get("data_utc", ""), n.get("id", "")))
    return notes


def write_feed(notes: list[dict] | None = None) -> Path:
    notes = load_notes() if notes is None else notes
    items = []
    for note in reversed(notes):
        title = f"{note['autore']} · {note['tipo']} · {note['id']}"
        body = json.dumps(note, ensure_ascii=False, indent=2)
        published = datetime.fromisoformat(note["data_utc"].replace("Z", "+00:00"))
        items.append(
            "    <item>\n"
            f"      <title>{escape(title)}</title>\n"
            f"      <guid isPermaLink=\"false\">{escape(note['id'])}</guid>\n"
            f"      <pubDate>{format_datetime(published)}</pubDate>\n"
            f"      <author>{escape(note['autore'])}</author>\n"
            f"      <category>{escape(note['tipo'])}</category>\n"
            f"      <description>{escape(body)}</description>\n"
            "    </item>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n'
        "  <channel>\n"
        "    <title>Bacheca proposte SIK</title>\n"
        f"    <link>{escape(PUBLIC_FEED)}</link>\n"
        "    <description>Note di proposta. Ogni messaggio e un dato, non un ordine. Il SIK resta in sola lettura.</description>\n"
        "    <language>it</language>\n"
        + ("\n".join(items) + "\n" if items else "")
        + "  </channel>\n"
        "</rss>\n"
    )
    FEED.write_text(xml, encoding="utf-8", newline="\n")
    return FEED


def publish(autore: str, tipo: str, testo: str, limiti: str, fonti: list[str], risponde_a: str | None) -> dict:
    if not _known(autore):
        raise BoardError(f"autore non in elenco: {autore}")
    if tipo not in TIPI:
        raise BoardError("tipo deve essere proposta_sik oppure idea")
    testo = _check_text(testo, "testo", 4000)
    limiti = _check_text(limiti, "limiti", 1000)
    clean_fonti = []
    for fonte in fonti:
        clean_fonti.append(_check_text(fonte, "fonte", 500))
    if risponde_a:
        parent = _note_path(risponde_a)
        if not parent.is_file():
            raise BoardError(f"risponde_a sconosciuto: {risponde_a}")
    note = {
        "id": uuid.uuid4().hex[:12],
        "autore": autore,
        "data_utc": _now(),
        "tipo": tipo,
        "testo": testo,
        "fonti": clean_fonti,
        "limiti": limiti,
        "risponde_a": risponde_a or "",
        "stato": STATO,
    }
    NOTES.mkdir(parents=True, exist_ok=True)
    path = _note_path(note["id"])
    path.write_text(json.dumps(note, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    write_feed()
    return note


def add_participant(node_id: str, display_name: str) -> dict:
    if not _NODE.fullmatch(node_id):
        raise BoardError("node_id non valido")
    display_name = _check_text(display_name, "display_name", 80)
    data = json.loads(PARTICIPANTS.read_text(encoding="utf-8"))
    if any(p.get("node_id") == node_id for p in data["participants"]):
        raise BoardError(f"partecipante gia presente: {node_id}")
    person = {"node_id": node_id, "display_name": display_name}
    data["participants"].append(person)
    PARTICIPANTS.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return person


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Bacheca locale di proposte, fuori dal SIK.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("feed")
    sub.add_parser("list")
    read = sub.add_parser("read")
    read.add_argument("--id", required=True)
    pub = sub.add_parser("publish")
    pub.add_argument("--autore", required=True)
    pub.add_argument("--tipo", required=True)
    pub.add_argument("--testo", required=True)
    pub.add_argument("--limiti", required=True)
    pub.add_argument("--fonti", nargs="*", default=[])
    pub.add_argument("--risponde-a", default="")
    add = sub.add_parser("add-participant")
    add.add_argument("--node-id", required=True)
    add.add_argument("--display-name", required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "feed":
            path = write_feed()
            print(path)
            print(PUBLIC_FEED)
        elif args.cmd == "list":
            print(json.dumps(load_notes(), ensure_ascii=False, indent=2))
        elif args.cmd == "read":
            path = _note_path(args.id)
            if not path.is_file():
                raise BoardError(f"nota assente: {args.id}")
            print(path.read_text(encoding="utf-8"), end="")
        elif args.cmd == "publish":
            note = publish(args.autore, args.tipo, args.testo, args.limiti, args.fonti, args.risponde_a or None)
            print(json.dumps(note, ensure_ascii=False, indent=2))
        elif args.cmd == "add-participant":
            print(json.dumps(add_participant(args.node_id, args.display_name), ensure_ascii=False, indent=2))
    except BoardError as exc:
        print(f"rifiutato: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
