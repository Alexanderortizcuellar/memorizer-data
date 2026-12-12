# memorizer-data

Static JSON Bible dataset designed for fast, zero-extra-latency chapter queries across web, desktop, and mobile applications.

---

## Available Versions

| Folder (`version`) | Translation | Language | Books | Chapters | Verses | Inline Headings | Notes |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `esv` | English Standard Version | `en` | 66 | 1,189 | 31,104 | 2,542 | Headings sourced from MyBible `ESV.SQLite3` (`stories`) |
| `rvr1960` | Reina-Valera 1960 | `es` | 66 | 1,189 | 31,103 | 2,076 | Headings sourced from MyBible `RV60-s.subheadings.SQLite3` (parallel-passage tags excluded) |
| `sg21` | Segond 21 | `fr` | 66 | 1,189 | 31,169 | 0 (`{}`) | `headings` is always `{}` (upstream MyBible `SG'21` embeds titles in verse text); uses French chapter numbering (Joel: 4, Malachi: 3) |

---

## Directory Layout & Path Convention

Every translation follows the exact same directory structure:

```text
<version>/
├── books.json              # Book index, localized names, and chapter counts (66 books)
└── <book_index>/           # 1-based canonical book index: 1 (Genesis) .. 66 (Revelation)
    └── <chapter>.json      # 1-based chapter number (no zero-padding): 1.json .. N.json
```

**Examples:**
- Genesis 1 (ESV): `esv/1/1.json`
- John 1 (RVR1960): `rvr1960/43/1.json`
- Jean 1 (Segond 21): `sg21/43/1.json`
- Book catalog (Segond 21): `sg21/books.json`

> **Important:** Always read chapter counts from `<version>/books.json` rather than hardcoding them across translations. In French versification (`sg21`), **Joel (book `29`) has 4 chapters** and **Malachi (book `39`) has 3 chapters** (vs. 3 and 4 in `esv` and `rvr1960`).

---

## JSON Schemas

### 1. `<version>/books.json`

An ordered JSON array of 66 book metadata objects (`index` `1` through `66`):

```json
[
  {
    "index": 1,
    "name": "Genesis",
    "chapters": 50
  },
  {
    "index": 43,
    "name": "John",
    "chapters": 21
  }
]
```

**TypeScript definition:**
```ts
export interface BookMeta {
  index: number;    // 1..66 (canonical Protestant order; matches folder name)
  name: string;     // Localized book name for this translation
  chapters: number; // Number of chapter JSON files in <version>/<index>/
}

export type BooksManifest = BookMeta[];
```

---

### 2. `<version>/<book_index>/<chapter>.json`

A single JSON object containing chapter metadata, inline section headings, and verse text keyed by verse number string:

```json
{
  "book": "John",
  "chapter": 1,
  "headings": {
    "1": [
      "The Word Became Flesh"
    ],
    "19": [
      "The Testimony of John the Baptist"
    ],
    "29": [
      "Behold, the Lamb of God"
    ]
  },
  "1": "In the beginning was the Word, and the Word was with God, and the Word was God.",
  "2": "He was in the beginning with God."
}
```

**TypeScript definition:**
```ts
export interface ChapterData {
  book: string;
  chapter: number;
  /**
   * Section headings keyed by verse number string (e.g. "1", "19").
   * Always present (never null/undefined); empty object `{}` if a chapter has no headings.
   * Each value is an ordered array of one or more heading strings to render ABOVE that verse.
   */
  headings: Record<string, string[]>;
  /**
   * Verse texts keyed by 1-based verse number string ("1", "2", ...).
   */
  [verseNumber: string]: string | number | Record<string, string[]>;
}
```

#### Field Rules & Guarantees

| Field | Type | Always Present? | Details |
| --- | --- | --- | --- |
| `book` | `string` | Yes | Matches `name` in `<version>/books.json` for this book. |
| `chapter` | `number` | Yes | 1-based chapter integer matching the filename (`<chapter>.json`). |
| `headings` | `Record<string, string[]>` | Yes | Maps verse number strings (e.g. `"1"`) to an ordered non-empty array of section titles to display **before** that verse. Always `{}` if the chapter has no headings. |
| `"1"`, `"2"`, … | `string` | Yes | Plain-text verse content keyed by numeric string. Always filter keys with `/^\d+$/` and sort numerically (`Number(a) - Number(b)`). |

**Why is each heading value an array (`string[]`)?**  
Some verses have multiple stacked headings above them. For example, Psalm 1:1 in ESV has:
```json
"headings": {
  "1": [
    "Book One",
    "The Way of the Righteous and the Wicked"
  ]
}
```
Render every item in the array in order directly above the corresponding verse.

---

## Migrating Existing Applications (Old Schema → Current Schema)

If an application was built against the previous version of `memorizer-data`, **only one structural change** was added to `<book>/<chapter>.json`: the `"headings"` key.

### Checklist for Updating Consumers

1. **Do NOT assume every key besides `"book"` and `"chapter"` is a verse.**
   - **Old pattern (breaks now):**
     ```ts
     // BAD: treats "headings" as a verse!
     const verses = Object.entries(data).filter(([k]) => k !== "book" && k !== "chapter");
     ```
   - **Safe pattern (recommended):**
     ```ts
     // GOOD: explicitly match numeric verse keys and sort numerically
     const verses = Object.entries(data)
       .filter(([k]) => /^\d+$/.test(k))
       .sort(([a], [b]) => Number(a) - Number(b)) as [string, string][];
     ```
2. **Render headings above each verse (optional):**
   ```ts
   const headingsForVerse: string[] = data.headings?.[verseNum] ?? [];
   ```
3. **Add `sg21` if versions are configured manually:**
   - Version ID: `"sg21"` (`Segond 21`, `fr`)
   - Ensure chapter selectors read `chapters` from `<version>/books.json` so Joel (4 chapters) and Malachi (3 chapters) work correctly.

---

## Query Examples

### TypeScript / JavaScript

```ts
const BASE_URL = "https://raw.githubusercontent.com/<user>/memorizer-data/main";

async function loadBooks(version: "esv" | "rvr1960" | "sg21") {
  const res = await fetch(`${BASE_URL}/${version}/books.json`);
  return res.json();
}

async function loadChapter(version: string, bookIndex: number, chapter: number) {
  const res = await fetch(`${BASE_URL}/${version}/${bookIndex}/${chapter}.json`);
  const data = await res.json();

  const verses = Object.entries(data)
    .filter(([key]) => /^\d+$/.test(key))
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([num, text]) => ({
      verse: Number(num),
      headings: (data.headings?.[num] as string[] | undefined) ?? [],
      text: text as string,
    }));

  return {
    book: data.book as string,
    chapter: data.chapter as number,
    verses,
  };
}
```

### Python

```python
import json
from pathlib import Path

def load_chapter(root: Path, version: str, book_index: int, chapter: int):
    data = json.loads((root / version / str(book_index) / f"{chapter}.json").read_text(encoding="utf-8"))
    headings = data.get("headings", {})
    verses = [
        {
            "verse": int(k),
            "headings": headings.get(k, []),
            "text": v,
        }
        for k, v in sorted(
            ((k, v) for k, v in data.items() if k.isdigit()),
            key=lambda kv: int(kv[0]),
        )
    ]
    return {"book": data["book"], "chapter": data["chapter"], "verses": verses}
```

### Rust (`serde_json`)

```rust
use serde::Deserialize;
use std::collections::HashMap;

#[derive(Deserialize)]
struct ChapterFile {
    book: String,
    chapter: u32,
    #[serde(default)]
    headings: HashMap<String, Vec<String>>,
    #[serde(flatten)]
    verses: HashMap<String, String>,
}
```

*(With `#[serde(flatten)]`, all remaining string fields—i.e., `"1"`, `"2"`, …—are collected into `verses` cleanly while `book`, `chapter`, and `headings` are parsed into their typed fields.)*

---

## Exporting / Updating Data from MyBible Modules

Use `scripts/export_mybible.py` to export new Bible translations or inject headings from MyBible `.SQLite3` modules:

```bash
# Export a full translation (uses embedded `stories` table if present)
python scripts/export_mybible.py export path/to/Module.SQLite3 <version>

# Export with a separate subheadings module
python scripts/export_mybible.py export path/to/Bible.SQLite3 <version> --headings-db path/to/Module.subheadings.SQLite3

# Inject headings into an existing version without changing verse texts
python scripts/export_mybible.py inject-headings esv path/to/ESV.SQLite3
python scripts/export_mybible.py inject-headings rvr1960 path/to/RV60-s.subheadings.SQLite3
```
