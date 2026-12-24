#!/usr/bin/env python3
"""Read-only Grimmory (BookLore) library importer for Redspine.

Reads a Grimmory instance through its public HTTP API, downloads cover images and
EPUB/PDF files, and creates rich catalog works in a running Redspine server:
warnings/read status, physical copies, personal libraries mapped from Grimmory
libraries, covers and metadata (title, subtitle, authors, publisher, date,
language, pages, ISBN-10/13, series, position, genres).

Usage:
  python3 scripts/grimmory_import.py \
      --grimmory-url https://booklore.home.luis.quest \
      --grimmory-username lifk --grimmory-password secret \
      --base-url http://127.0.0.1:8091 --username demo --password redspine-demo \
      --insecure --journal ~/.local/state/redspine/grimmory-import.json
"""
import argparse
import hashlib
import http.client
import json
import os
import re
import ssl
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calibre_import import (  # noqa: E402
    ImportFailure,
    MAX_COVER_BYTES,
    MAX_UPLOAD_BYTES,
    RedspineClient,
    map_language,
    sniff_cover,
)

SUPPORTED_FORMATS = ("EPUB", "PDF")
DEFAULT_TIMEOUT = 30.0
LIBRARY_LANGUAGE_MAP = {
    "english": "en", "spanish": "es", "castilian": "es", "french": "fr", "german": "de",
    "italian": "it", "portuguese": "pt", "japanese": "ja", "russian": "ru", "dutch": "nl",
    "chinese": "zh", "catalan": "ca", "basque": "eu", "galician": "gl", "swedish": "sv",
    "norwegian": "no", "danish": "da", "finnish": "fi", "polish": "pl", "czech": "cs",
    "turkish": "tr", "arabic": "ar", "korean": "ko", "latin": "la", "greek": "el",
    "romanian": "ro", "hungarian": "hu", "hindi": "hi", "vietnamese": "vi", "ukrainian": "uk",
    "indonesian": "id", "persian": "fa", "hebrew": "he",
}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def normalize_language(raw):
    text = (raw or "").strip()
    if not text:
        return ""
    low = text.lower()
    if low in LIBRARY_LANGUAGE_MAP:
        return LIBRARY_LANGUAGE_MAP[low]
    head = low.split(";")[0].strip()
    if head in LIBRARY_LANGUAGE_MAP:
        return LIBRARY_LANGUAGE_MAP[head]
    if len(head) in (2, 3):
        return map_language(head)
    return text


def series_position(value):
    if value is None:
        return ""
    try:
        f = float(value)
    except Exception:
        return str(value).strip()
    if f <= 0:
        return ""
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    return ("%.2f" % f).rstrip("0").rstrip(".")


def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


class GrimmoryClient:
    def __init__(self, base_url, timeout=DEFAULT_TIMEOUT, insecure=False, ca_file=None):
        parsed = urllib.parse.urlparse(base_url.rstrip("/"))
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ImportFailure(f"invalid Grimmory base URL: {base_url}")
        self.scheme = parsed.scheme
        self.host = parsed.hostname
        self.port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self.prefix = parsed.path.rstrip("/")
        self.timeout = timeout
        self.token = ""
        if insecure:
            self.ssl_context = ssl._create_unverified_context()
        elif ca_file:
            self.ssl_context = ssl.create_default_context(cafile=ca_file)
        else:
            self.ssl_context = ssl.create_default_context()

    def request(self, method, path, body=None, raw=False, expect=200, timeout=None):
        headers = {"Accept": "application/json", "User-Agent": "Redspine-Grimmory-Importer/1.0"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.scheme == "https":
            conn = http.client.HTTPSConnection(self.host, self.port, timeout=timeout or self.timeout, context=self.ssl_context)
        else:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout or self.timeout)
        try:
            conn.request(method, self.prefix + path, body=data, headers=headers)
            res = conn.getresponse()
            payload = res.read()
            status = res.status
        finally:
            conn.close()
        expected = expect if isinstance(expect, (list, tuple, set)) else (expect,)
        if status not in expected:
            snippet = payload[:400].decode("utf-8", "replace")
            raise ImportFailure(f"Grimmory {method} {path} -> HTTP {status}: {snippet}")
        if raw:
            return status, payload
        if not payload:
            return None
        try:
            return json.loads(payload.decode("utf-8"))
        except Exception:
            return payload.decode("utf-8", "replace")

    def login(self, username, password):
        data = self.request(
            "POST", "/api/v1/auth/login",
            {"username": username, "password": password}, expect=200,
        )
        token = (data or {}).get("accessToken", "") if isinstance(data, dict) else ""
        if not token:
            raise ImportFailure("Grimmory login returned no accessToken")
        self.token = token
        return data

    def list_books(self):
        data = self.request("GET", "/api/v1/books", expect=200, timeout=60.0)
        if isinstance(data, dict) and "items" in data:
            return data["items"]
        return data if isinstance(data, list) else []

    def list_libraries(self):
        data = self.request("GET", "/api/v1/libraries", expect=200)
        return data if isinstance(data, list) else []

    def list_shelves(self):
        try:
            data = self.request("GET", "/api/v1/shelves", expect=200)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def fetch_cover(self, book_id):
        try:
            _, payload = self.request("GET", f"/api/v1/media/book/{int(book_id)}/cover", raw=True, expect=200, timeout=30.0)
        except ImportFailure as e:
            if "HTTP 404" in str(e) or "HTTP 204" in str(e):
                return None, None
            raise
        if not payload or len(payload) > MAX_COVER_BYTES:
            return None, None
        ctype = sniff_cover(payload)
        if not ctype:
            return None, None
        return payload, ctype

    def download_book(self, book_id, max_bytes=MAX_UPLOAD_BYTES):
        _, payload = self.request("GET", f"/api/v1/books/{int(book_id)}/download", raw=True, expect=200, timeout=120.0)
        if not payload or len(payload) > max_bytes:
            raise ImportFailure(f"Grimmory book {book_id} download size {len(payload)} outside upload limits")
        return payload


class RedspineExtClient(RedspineClient):
    def __init__(self, base_url, timeout=DEFAULT_TIMEOUT):
        super().__init__(base_url, timeout=timeout)
        self.user_agent = "Redspine-Grimmory-Importer/1.0"

    def request(self, method, path, body=None, headers=None, raw=False, expect=None):
        h = dict(headers or {})
        h.setdefault("User-Agent", "Redspine-Grimmory-Importer/1.0")
        return super().request(method, path, body=body, headers=h, raw=raw, expect=expect)

    def list_libraries(self):
        _, _, data = self.request("GET", "/api/v1/libraries", expect=200)
        return data.get("items", []) if isinstance(data, dict) else []

    def create_library(self, name):
        _, _, data = self.request("POST", "/api/v1/libraries", {"name": name}, expect=201)
        return data

    def delete_library(self, coll_id):
        self.request("DELETE", f"/api/v1/libraries/{coll_id}", expect=(200, 204))

    def add_library_item(self, coll_id, work_id, present=True):
        self.request("POST", f"/api/v1/libraries/{coll_id}/items", {"work_id": work_id, "present": bool(present)}, expect=200)

    def create_rich_work(self, payload):
        _, _, data = self.request("POST", "/api/v1/works", payload, expect=201)
        return data

    def add_copy(self, work_id, payload):
        _, _, data = self.request("POST", f"/api/v1/works/{work_id}/copies", payload, expect=201)
        return data

    def set_read_status(self, work_id, status):
        _, _, data = self.request("PATCH", f"/api/v1/works/{work_id}/read-status", {"status": status}, expect=200)
        return data


def load_journal(path: Path):
    if not path.exists():
        return {"version": 1, "books": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        raise ImportFailure(f"cannot read journal {path}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("books"), dict):
        raise ImportFailure(f"invalid journal format: {path}")
    return data


def save_journal(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def valid_isbn10(raw):
    s = re.sub(r"[^0-9Xx]", "", raw or "").upper()
    if len(s) != 10:
        return False
    total = 0
    for i, ch in enumerate(s):
        val = 10 if ch == "X" else (ord(ch) - 48 if ch.isdigit() else -1)
        if val < 0 or (ch == "X" and i != 9):
            return False
        total += (10 - i) * val
    return total % 11 == 0


def valid_isbn13(raw):
    s = re.sub(r"[^0-9]", "", raw or "")
    if len(s) != 13:
        return False
    total = 0
    for i, ch in enumerate(s):
        total += int(ch) * (1 if i % 2 == 0 else 3)
    return total % 10 == 0


def clean_isbn10(raw):
    s = re.sub(r"[^0-9Xx]", "", raw or "").upper()
    return s if valid_isbn10(s) else ""


def clean_isbn13(raw):
    s = re.sub(r"[^0-9]", "", raw or "")
    return s if valid_isbn13(s) else ""


def build_work_payload(book, include_description=True):
    gid = int(book.get("id") or 0)
    meta = book.get("metadata") or {}
    title = clean_text(meta.get("title") or book.get("title")) or f"Grimmory book {gid}"
    authors = [clean_text(a) for a in (meta.get("authors") or []) if clean_text(a)]
    if not authors:
        authors = ["Unknown"]
    payload = {"title": title[:200], "authors": authors[:50]}
    subtitle = clean_text(meta.get("subtitle"))
    if subtitle:
        payload["subtitle"] = subtitle[:300]
    description = clean_text(meta.get("description"))
    if description and include_description:
        payload["description"] = description[:10000]
    publisher = clean_text(meta.get("publisher"))
    if publisher:
        payload["publisher"] = publisher[:200]
    published = clean_text(meta.get("publishedDate") or meta.get("published_date"))
    if published:
        payload["published_date"] = published[:64]
    language = normalize_language(meta.get("language"))
    if language:
        payload["language"] = language[:32]
    try:
        pages = int(meta.get("pageCount") or 0)
    except Exception:
        pages = 0
    if pages > 0:
        payload["page_count"] = pages
    isbn10 = clean_isbn10(meta.get("isbn10"))
    if isbn10:
        payload["isbn10"] = isbn10
    isbn13 = clean_isbn13(meta.get("isbn13"))
    if isbn13:
        payload["isbn13"] = isbn13
    series = clean_text(meta.get("seriesName"))
    if series:
        payload["series_name"] = series[:200]
        pos = series_position(meta.get("seriesNumber"))
        if pos:
            payload["series_position"] = pos[:32]
    genres = []
    blocked = {"ebooks", "ebook", "audiobook", "audiobooks", "kindle", "epub", "pdf", "paperback", "hardcover"}
    for g in (meta.get("categories") or []):
        gg = clean_text(g)
        if gg and gg.lower() not in blocked and gg not in genres:
            genres.append(gg)
    for g in (meta.get("genres") or []):
        gg = clean_text(g)
        if gg and gg.lower() not in blocked and gg not in genres:
            genres.append(gg)
    if genres:
        payload["genres"] = genres[:50]
    return payload


def book_format(book):
    primary = book.get("primaryFile") or {}
    ext = clean_text(primary.get("extension") or primary.get("bookType")).upper()
    if ext in SUPPORTED_FORMATS:
        return ext, clean_text(primary.get("fileName")) or f"book-{book.get('id')}.{ext.lower()}"
    return "", ""


def book_library_name(book):
    return clean_text(book.get("libraryName")) or "Library"


def process_books(grim, red, journal_path, args):
    journal = load_journal(journal_path)
    if args.books_json:
        data = json.loads(Path(args.books_json).expanduser().read_text(encoding="utf-8"))
        books = data.get("items", data) if isinstance(data, dict) else data
        if not isinstance(books, list):
            raise ImportFailure("books JSON must be a list or an object with an items list")
    else:
        books = grim.list_books()
    if args.book_id:
        books = [b for b in books if int(b.get("id") or 0) == int(args.book_id)]
    if args.limit is not None:
        books = books[:int(args.limit)]
    summary = {
        "grimmory_url": args.grimmory_url,
        "books_seen": len(books),
        "books_imported": 0,
        "works_created": 0,
        "copies_added": 0,
        "assets_imported": 0,
        "covers_uploaded": 0,
        "catalog_only_created": 0,
        "read_marked": 0,
        "libraries_created": 0,
        "library_assignments": 0,
        "skipped": [],
        "planned": [],
        "errors": [],
        "dry_run": bool(args.dry_run),
    }
    if args.dry_run:
        for book in books:
            gid = int(book.get("id") or 0)
            fmt, fname = book_format(book)
            payload = build_work_payload(book)
            summary["planned"].append({
                "grimmory_id": gid,
                "title": payload["title"],
                "library": book_library_name(book),
                "physical": bool(book.get("isPhysical")),
                "format": fmt,
                "file": fname,
                "read_status": book.get("readStatus") or "",
                "series": payload.get("series_name", ""),
                "genres": payload.get("genres", []),
            })
        return summary

    lib_map = {}
    for lib in red.list_libraries():
        lib_map[lib.get("name", "").lower()] = lib.get("id", "")
    grim_libs = []
    if not args.books_json:
        try:
            grim_libs = grim.list_libraries()
        except Exception as e:
            summary["errors"].append({"grimmory_libraries": str(e)})
    for gl in grim_libs:
        name = clean_text(gl.get("name"))[:80]
        if not name:
            continue
        if name.lower() not in lib_map:
            try:
                created = red.create_library(name)
                coll_id = created.get("id", "") if isinstance(created, dict) else ""
                if coll_id:
                    lib_map[name.lower()] = coll_id
                    summary["libraries_created"] += 1
                    log(f"created Redspine library {name!r} -> {coll_id}")
            except Exception as e:
                summary["errors"].append({"library": name, "error": str(e)})
    if args.prune_empty_libraries:
        used = {book_library_name(b).lower() for b in books}
        try:
            for lib in red.list_libraries():
                name = (lib.get("name") or "")
                if name.lower() not in used and int(lib.get("work_count") or 0) == 0:
                    red.delete_library(lib.get("id", ""))
                    log(f"removed empty default library {name!r}")
                    lib_map.pop(name.lower(), None)
        except Exception as e:
            summary["errors"].append({"prune_libraries": str(e)})

    for idx, book in enumerate(books, 1):
        gid = int(book.get("id") or 0)
        key = str(gid)
        entry = dict(journal["books"].get(key, {}))
        work_id = entry.get("work_id", "")
        title = build_work_payload(book)["title"]
        fmt, filename = book_format(book)
        log(f"grimmory[{idx}/{len(books)}] {gid} {title} ({'physical' if book.get('isPhysical') else fmt or 'catalog'})")
        try:
            changed = False
            if not work_id:
                payload = build_work_payload(book)
                created = red.create_rich_work(payload)
                work_id = created.get("id", "")
                if not work_id:
                    raise ImportFailure(f"work create returned no id: {created}")
                summary["works_created"] += 1
                entry = {"work_id": work_id, "formats": {}, "metadata_applied": True,
                         "cover_uploaded": False, "copy_added": False, "read_marked": False,
                         "library_id": ""}
                changed = True

            if book.get("isPhysical"):
                if not entry.get("copy_added") or args.force:
                    det = red.work_detail(work_id)
                    editions = det.get("editions") or []
                    copy_payload = {"binding": "unknown", "ownership_status": "owned", "condition": "unknown"}
                    if editions:
                        ed_id = editions[0].get("id", "")
                        if ed_id:
                            copy_payload["edition_id"] = ed_id
                    red.add_copy(work_id, copy_payload)
                    entry["copy_added"] = True
                    summary["copies_added"] += 1
                    changed = True

            if fmt and not args.skip_files:
                done = entry.get("formats", {})
                if fmt not in done or args.force:
                    data = grim.download_book(gid)
                    sha = hashlib.sha256(data).hexdigest()
                    safe_name = re.sub(r"[^A-Za-z0-9._ -]+", "_", filename).strip() or f"book-{gid}.{fmt.lower()}"
                    with tempfile.TemporaryDirectory(prefix="redspine-grimmory-") as td:
                        tmp_path = Path(td) / safe_name
                        tmp_path.write_bytes(data)
                        res = red.upload_file(tmp_path, sha)
                    state = res.get("state", "")
                    det = res.get("detail") or {}
                    if state == "duplicate":
                        summary["skipped"].append({"grimmory_id": gid, "title": title, "reason": "duplicate_asset", "format": fmt})
                    elif state == "needs_review":
                        patch = {"title": title, "authors": build_work_payload(book)["authors"]}
                        meta = book.get("metadata") or {}
                        lang = normalize_language(meta.get("language"))
                        if lang:
                            patch["language"] = lang
                        pub = clean_text(meta.get("publisher"))
                        if pub:
                            patch["publisher"] = pub
                        red.patch_import(res["staged_import_id"], patch)
                        red.approve_import(res["staged_import_id"], "existing", work_id)
                        done[fmt] = sha
                        entry["formats"] = done
                        summary["assets_imported"] += 1
                        changed = True
                    elif state == "approved":
                        done[fmt] = sha
                        entry["formats"] = done
                        summary["assets_imported"] += 1
                        changed = True
                    else:
                        summary["skipped"].append({"grimmory_id": gid, "title": title, "reason": f"import_state:{state}", "format": fmt})
                elif fmt in done:
                    pass
            if not book.get("isPhysical") and (not fmt or args.skip_files):
                if not entry.get("catalog_only"):
                    summary["catalog_only_created"] += 1
                    entry["catalog_only"] = True
                    changed = True
            elif not book.get("isPhysical") and fmt and not args.skip_files and not entry.get("formats"):
                pass

            if not args.skip_covers and not entry.get("cover_uploaded"):
                cover, ctype = grim.fetch_cover(gid)
                if cover:
                    red.upload_cover(work_id, cover, ctype)
                    entry["cover_uploaded"] = True
                    summary["covers_uploaded"] += 1
                    changed = True

            if (book.get("readStatus") or "").upper() == "READ" and (not entry.get("read_marked") or args.force):
                red.set_read_status(work_id, "read")
                entry["read_marked"] = True
                summary["read_marked"] += 1
                changed = True

            lib_name = book_library_name(book)
            coll_id = lib_map.get(lib_name.lower(), "")
            if not coll_id:
                try:
                    created = red.create_library(lib_name[:80])
                    coll_id = created.get("id", "") if isinstance(created, dict) else ""
                    if coll_id:
                        lib_map[lib_name.lower()] = coll_id
                        summary["libraries_created"] += 1
                except Exception as e:
                    summary["errors"].append({"grimmory_id": gid, "library": lib_name, "error": str(e)})
            if coll_id and entry.get("library_id") != coll_id or args.force:
                if coll_id:
                    if entry.get("library_id") and entry.get("library_id") != coll_id:
                        try:
                            red.add_library_item(entry["library_id"], work_id, present=False)
                        except Exception:
                            pass
                    red.add_library_item(coll_id, work_id, present=True)
                    entry["library_id"] = coll_id
                    summary["library_assignments"] += 1
                    changed = True

            journal["books"][key] = entry
            if changed:
                summary["books_imported"] += 1
                save_journal(journal_path, journal)
        except Exception as e:
            summary["errors"].append({"grimmory_id": gid, "title": title, "error": str(e)})
            log(f"grimmory[{gid}] ERROR: {e}")
            if work_id:
                entry["work_id"] = work_id
                journal["books"][key] = entry
                try:
                    save_journal(journal_path, journal)
                except Exception:
                    pass
    return summary


def main():
    ap = argparse.ArgumentParser(description="Read-only Grimmory -> Redspine library importer")
    ap.add_argument("--grimmory-url", default=os.environ.get("GRIMMORY_URL", "https://booklore.home.luis.quest"))
    ap.add_argument("--grimmory-username", default=os.environ.get("GRIMMORY_USERNAME", os.environ.get("bookloreuser", "")))
    ap.add_argument("--grimmory-password", default=os.environ.get("GRIMMORY_PASSWORD", os.environ.get("booklorepassword", "")))
    ap.add_argument("--insecure", action="store_true", help="Do not verify the Grimmory TLS certificate (local/self-signed instances)")
    ap.add_argument("--ca-file", default=os.environ.get("GRIMMORY_CA_FILE", ""))
    ap.add_argument("--base-url", default=os.environ.get("REDSPINE_URL", "http://127.0.0.1:8080"))
    ap.add_argument("--username", default=os.environ.get("REDSPINE_USERNAME", ""))
    ap.add_argument("--password", default=os.environ.get("REDSPINE_PASSWORD", ""))
    ap.add_argument("--journal", default=os.environ.get(
        "REDSPINE_GRIMMORY_JOURNAL",
        str(Path.home() / ".local" / "state" / "redspine" / "grimmory-import.json"),
    ))
    ap.add_argument("--books-json", default="", help="Read a saved Grimmory /api/v1/books JSON list instead of fetching live (testing/offline)")
    ap.add_argument("--book-id", type=int, default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--skip-covers", action="store_true")
    ap.add_argument("--skip-files", action="store_true", help="Catalog metadata/copies only; do not download EPUB/PDF files")
    ap.add_argument("--prune-empty-libraries", action="store_true", help="Delete empty Redspine libraries that are not present in Grimmory")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    args = ap.parse_args()

    if not args.grimmory_url:
        print(json.dumps({"error": "Grimmory URL is required"}))
        return 2
    journal_path = Path(args.journal).expanduser().resolve()
    grim = GrimmoryClient(args.grimmory_url, timeout=args.timeout, insecure=args.insecure, ca_file=args.ca_file or None)
    summary = None
    try:
        need_grim = not (args.books_json and (args.dry_run or (args.skip_covers and args.skip_files)))
        if need_grim:
            if not args.grimmory_username or not args.grimmory_password:
                raise ImportFailure("Grimmory username/password are required (flags or GRIMMORY_* env)")
            grim.login(args.grimmory_username, args.grimmory_password)
        red = None
        if not args.dry_run:
            if not args.username or not args.password:
                raise ImportFailure("Redspine username/password are required (flags or REDSPINE_* env)")
            red = RedspineExtClient(args.base_url, timeout=args.timeout)
            red.login(args.username, args.password)
        summary = process_books(grim, red, journal_path, args)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0 if not summary.get("errors") else 1
    except ImportFailure as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
