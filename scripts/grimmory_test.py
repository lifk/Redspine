#!/usr/bin/env python3
"""Offline checks for scripts/grimmory_import.py mapping and validation rules."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grimmory_import as gi  # noqa: E402

checks = []
def check(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    if not cond:
        raise AssertionError(f"{name}: {detail}")

check("isbn13 checksum valid", gi.valid_isbn13("9788445000199"))
check("isbn13 checksum valid second", gi.valid_isbn13("9780306406157"))
check("isbn13 rejects invalid checksum", not gi.valid_isbn13("9788427208380"))
check("isbn10 accepts X check digit", gi.valid_isbn10("043942089X"))
check("isbn10 rejects malformed", not gi.valid_isbn10("12345"))

check("language map Spanish; Castilian", gi.normalize_language("Spanish; Castilian") == "es")
check("language map English", gi.normalize_language("English") == "en")
check("series position whole", gi.series_position(3.0) == "3")
check("series position decimal", gi.series_position(2.5) == "2.5")
check("series position zero omitted", gi.series_position(0) == "")

book = {
    "id": 42,
    "isPhysical": True,
    "libraryName": "Paper",
    "readStatus": "READ",
    "metadata": {
        "title": "  El sueño de los dioses ",
        "subtitle": "Saga de Tramórea, 3",
        "authors": ["Javier Negrete", " "],
        "publisher": "Booket",
        "publishedDate": "2012-04-10T00:00:00Z",
        "language": "Spanish; Castilian",
        "pageCount": 496,
        "isbn13": "9788445000199",
        "isbn10": "8445000195",
        "seriesName": "Saga de Tramórea",
        "seriesNumber": 3.0,
        "categories": ["Fantasy", "Audiobook", "Ebooks", "Fiction"],
    },
}
p = gi.build_work_payload(book)
check("work title trimmed", p["title"] == "El sueño de los dioses", p)
check("authors filtered", p["authors"] == ["Javier Negrete"], p)
check("subtitle kept", p["subtitle"] == "Saga de Tramórea, 3")
check("publisher kept", p["publisher"] == "Booket")
check("published date normalized", p["published_date"].startswith("2012-04-10"), p.get("published_date"))
check("language mapped", p["language"] == "es", p.get("language"))
check("page count integer", p["page_count"] == 496)
check("isbns kept", p["isbn13"] == "9788445000199" and p["isbn10"] == "8445000195")
check("series fields", p["series_name"] == "Saga de Tramórea" and p["series_position"] == "3")
check("format tags excluded from genres", p["genres"] == ["Fantasy", "Fiction"], p.get("genres"))

bad = dict(book)
bad["metadata"] = dict(book["metadata"], isbn13="9788427208380", isbn10="bad", authors=[])
bp = gi.build_work_payload(bad)
check("invalid isbns omitted", "isbn13" not in bp and "isbn10" not in bp, bp)
check("missing author falls back", bp["authors"] == ["Unknown"], bp)

epub = {"id": 9, "isPhysical": False, "primaryFile": {"extension": "epub", "fileName": "Jade City.epub"}}
check("epub detected", gi.book_format(epub) == ("EPUB", "Jade City.epub"))
check("unsupported format ignored", gi.book_format({"primaryFile": {"extension": "mobi", "fileName": "x.mobi"}}) == ("", ""))
check("library name default", gi.book_library_name({}) == "Library")

try:
    gi.GrimmoryClient("not-a-url")
    bad_url = False
except gi.ImportFailure:
    bad_url = True
check("invalid base URL rejected", bad_url)
check("all checks", len(checks) >= 18, f"{len(checks)} checks")
print(f"GRIMMORY_TEST_OK checks={len(checks)}")
