#!/usr/bin/env python3
"""
Export Bible translations and section headings from MyBible SQLite3 modules
into the memorizer-data JSON layout:

  <version>/books.json
  <version>/<book_index>/<chapter>.json

Each chapter JSON has the structure:
  {
    "book": "John",
    "chapter": 1,
    "headings": {
      "1": ["The Word Became Flesh"],
      "19": ["The Testimony of John the Baptist"]
    },
    "1": "In the beginning was the Word...",
    ...
  }
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Standard 66-book canonical MyBible book_number -> 1..66 index mapping.
CANONICAL_BOOK_NUMBERS: Tuple[int, ...] = (
    # Old Testament (1..39)
    10, 20, 30, 40, 50, 60, 70, 80, 90, 100,
    110, 120, 130, 140, 150, 160, 190, 220, 230, 240,
    250, 260, 290, 300, 310, 330, 340, 350, 360, 370,
    380, 390, 400, 410, 420, 430, 440, 450, 460,
    # New Testament (40..66)
    470, 480, 490, 500, 510, 520, 530, 540, 550, 560,
    570, 580, 590, 600, 610, 620, 630, 640, 650, 660,
    670, 680, 690, 700, 710, 720, 730,
)

BOOK_NUMBER_TO_INDEX: Dict[int, int] = {
    bn: idx for idx, bn in enumerate(CANONICAL_BOOK_NUMBERS, start=1)
}

# Tags whose entire content (not just the tag itself) should be removed from verse text.
_DROP_CONTENT_RE = re.compile(
    r"<(f|S|m|n|e|h|rf)(?:\s[^>]*)?>.*?</\1>",
    flags=re.DOTALL | re.IGNORECASE,
)
# Block/line-break tags replaced with a single space.
_SPACE_TAG_RE = re.compile(
    r"</?(?:pb|t|br|p)(?:\s[^>]*)?/?>",
    flags=re.IGNORECASE,
)
# Remaining inline tags (e.g., <J>, <i>, <j>, etc.) unwrapped, preserving inner text.
_ANY_TAG_RE = re.compile(r"</?[a-zA-Z0-9_]+(?:\s[^>]*)?/?>")
_MULTI_SPACE_RE = re.compile(r"\s+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.])")


def clean_mybible_verse(raw: str) -> str:
    """Strip MyBible HTML/Strong/footnote markup and normalize whitespace."""
    if not raw:
        return ""
    text = _DROP_CONTENT_RE.sub("", raw)
    text = _SPACE_TAG_RE.sub(" ", text)
    text = _ANY_TAG_RE.sub("", text)
    text = html.unescape(text)
    text = _MULTI_SPACE_RE.sub(" ", text).strip()
    text = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)
    return text


def clean_heading_text(raw: str) -> str:
    """Clean a single heading string."""
    text = _ANY_TAG_RE.sub("", raw or "")
    text = html.unescape(text)
    return _MULTI_SPACE_RE.sub(" ", text).strip()


def load_headings(
    db_path: Path,
    *,
    include_xrefs: bool = False,
) -> Dict[Tuple[int, int], Dict[str, List[str]]]:
    """
    Load headings from either a MyBible Bible SQLite3 (`stories` table)
    or a MyBible subheadings SQLite3 (`subheadings` table).

    Returns a dict keyed by (book_index, chapter) -> { verse_str: [heading, ...] }.
    """
    con = sqlite3.connect(str(db_path))
    try:
        cur = con.cursor()
        tables = {
            r[0]
            for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        if "subheadings" in tables:
            query = (
                "SELECT book_number, chapter, verse, subheading "
                "FROM subheadings "
                "ORDER BY book_number, chapter, verse, order_if_several"
            )
        elif "stories" in tables:
            query = (
                "SELECT book_number, chapter, verse, title "
                "FROM stories "
                "ORDER BY book_number, chapter, verse, order_if_several"
            )
        else:
            return {}

        headings: Dict[Tuple[int, int], Dict[str, List[str]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for book_number, chapter, verse, raw_text in cur.execute(query):
            book_idx = BOOK_NUMBER_TO_INDEX.get(int(book_number))
            if book_idx is None:
                continue
            if not raw_text:
                continue
            if not include_xrefs and "<x>" in raw_text:
                continue
            cleaned = clean_heading_text(raw_text)
            if not cleaned:
                continue
            headings[(book_idx, int(chapter))][str(int(verse))].append(cleaned)

        return {k: dict(v) for k, v in headings.items()}
    finally:
        con.close()


def write_json(path: Path, payload: object, *, ensure_ascii: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=ensure_ascii)
    path.write_text(text, encoding="utf-8")


def cmd_export(args: argparse.Namespace) -> None:
    bible_db = Path(args.bible_db)
    out_dir = Path(args.out_dir)
    headings_db = Path(args.headings_db) if args.headings_db else bible_db

    headings_map = load_headings(headings_db, include_xrefs=args.include_xrefs)

    con = sqlite3.connect(str(bible_db))
    try:
        cur = con.cursor()
        book_rows = cur.execute(
            "SELECT book_number, long_name FROM books ORDER BY book_number"
        ).fetchall()

        books_by_idx: Dict[int, Tuple[int, str]] = {}
        for bn, long_name in book_rows:
            idx = BOOK_NUMBER_TO_INDEX.get(int(bn))
            if idx is not None:
                books_by_idx[idx] = (int(bn), str(long_name).strip())

        if len(books_by_idx) != 66:
            print(f"Warning: found {len(books_by_idx)} canonical books in {bible_db.name}")

        books_meta: List[Dict[str, object]] = []
        total_chapters = 0
        total_verses = 0
        total_headings = 0

        for idx in sorted(books_by_idx):
            bn, book_name = books_by_idx[idx]
            chapters: Dict[int, Dict[int, str]] = defaultdict(dict)
            for ch, v, raw_text in cur.execute(
                "SELECT chapter, verse, text FROM verses "
                "WHERE book_number = ? ORDER BY chapter, verse",
                (bn,),
            ):
                ch_i, v_i = int(ch), int(v)
                if ch_i <= 0 or v_i <= 0:
                    continue
                chapters[ch_i][v_i] = clean_mybible_verse(raw_text or "")

            books_meta.append(
                {
                    "index": idx,
                    "name": book_name,
                    "chapters": len(chapters),
                }
            )

            for ch_i in sorted(chapters):
                ch_headings = headings_map.get((idx, ch_i), {})
                payload: Dict[str, object] = {
                    "book": book_name,
                    "chapter": ch_i,
                    "headings": ch_headings,
                }
                for v_i in sorted(chapters[ch_i]):
                    payload[str(v_i)] = chapters[ch_i][v_i]
                    total_verses += 1

                total_headings += sum(len(hs) for hs in ch_headings.values())
                write_json(
                    out_dir / str(idx) / f"{ch_i}.json",
                    payload,
                    ensure_ascii=not args.utf8,
                )
                total_chapters += 1

        write_json(out_dir / "books.json", books_meta, ensure_ascii=not args.utf8)
        print(
            f"Exported {bible_db.name} -> {out_dir}: "
            f"{len(books_meta)} books, {total_chapters} chapters, "
            f"{total_verses} verses, {total_headings} headings."
        )
    finally:
        con.close()


def cmd_inject_headings(args: argparse.Namespace) -> None:
    target_dir = Path(args.target_dir)
    headings_db = Path(args.headings_db)
    headings_map = load_headings(headings_db, include_xrefs=args.include_xrefs)

    if not headings_map:
        raise SystemExit(f"No headings found in {headings_db}")

    updated_files = 0
    chapters_with_headings = 0
    total_headings = 0

    for book_dir in sorted(target_dir.iterdir(), key=lambda p: (not p.name.isdigit(), int(p.name) if p.name.isdigit() else 0)):
        if not book_dir.is_dir() or not book_dir.name.isdigit():
            continue
        book_idx = int(book_dir.name)
        for ch_file in sorted(book_dir.glob("*.json"), key=lambda p: int(p.stem) if p.stem.isdigit() else 0):
            if not ch_file.stem.isdigit():
                continue
            ch_idx = int(ch_file.stem)
            data = json.loads(ch_file.read_text(encoding="utf-8"))

            ch_headings = headings_map.get((book_idx, ch_idx), {})
            if ch_headings:
                chapters_with_headings += 1
                total_headings += sum(len(hs) for hs in ch_headings.values())

            # Rebuild object with consistent key order: book, chapter, headings, verses...
            new_data: Dict[str, object] = {
                "book": data["book"],
                "chapter": data["chapter"],
                "headings": ch_headings,
            }
            for k, v in data.items():
                if k in ("book", "chapter", "headings"):
                    continue
                new_data[k] = v

            write_json(ch_file, new_data, ensure_ascii=not args.utf8)
            updated_files += 1

    print(
        f"Injected headings from {headings_db.name} -> {target_dir}: "
        f"{updated_files} chapters updated, {chapters_with_headings} with headings, "
        f"{total_headings} total headings."
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export MyBible SQLite3 modules or inject headings into memorizer-data JSON."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_exp = sub.add_parser("export", help="Export a full Bible translation from MyBible SQLite3.")
    p_exp.add_argument("bible_db", help="Path to the Bible .SQLite3 module.")
    p_exp.add_argument("out_dir", help="Target output directory (e.g. sg21).")
    p_exp.add_argument(
        "--headings-db",
        help="Optional separate .subheadings.SQLite3 (or Bible .SQLite3 with stories table).",
    )
    p_exp.add_argument(
        "--include-xrefs",
        action="store_true",
        help="Include parallel-passage rows containing <x> tags from subheadings modules.",
    )
    p_exp.add_argument(
        "--utf8",
        action="store_true",
        help="Write raw UTF-8 characters instead of \\uXXXX escapes.",
    )
    p_exp.set_defaults(func=cmd_export)

    p_inj = sub.add_parser(
        "inject-headings",
        help="Inject inline 'headings' into an existing memorizer-data version directory.",
    )
    p_inj.add_argument("target_dir", help="Existing version directory (e.g. esv or rvr1960).")
    p_inj.add_argument(
        "headings_db",
        help="Path to a .subheadings.SQLite3 or Bible .SQLite3 containing a stories table.",
    )
    p_inj.add_argument(
        "--include-xrefs",
        action="store_true",
        help="Include parallel-passage rows containing <x> tags from subheadings modules.",
    )
    p_inj.add_argument(
        "--utf8",
        action="store_true",
        help="Write raw UTF-8 characters instead of \\uXXXX escapes.",
    )
    p_inj.set_defaults(func=cmd_inject_headings)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
