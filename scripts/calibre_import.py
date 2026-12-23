#!/usr/bin/env python3
"""Read-only Calibre library importer for Redspine.

Reads a Calibre library's metadata.db and files without modifying the Calibre
directory, and imports supported ebooks (EPUB/PDF) and catalog-only records into
a running Redspine server through its public HTTP API.

Usage:
  python3 scripts/calibre_import.py --library /path/to/Calibre --base-url http://127.0.0.1:8080 \
      --username owner --password secret --journal ~/.local/state/redspine/calibre-import.json
"""
import argparse
import hashlib
import html
import http.client
import json
import os
import re
import sqlite3
import sys
import time
import urllib.parse
from pathlib import Path

SUPPORTED_FORMATS = ("EPUB", "PDF")
DEFAULT_TIMEOUT = 30.0
IMPORT_TIMEOUT = 90.0
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_COVER_BYTES = 2 * 1024 * 1024
LANGUAGE_MAP = {
    "eng": "en", "enm": "en", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de",
    "spa": "es", "ita": "it", "por": "pt", "dut": "nl", "nld": "nl", "jpn": "ja",
    "rus": "ru", "chi": "zh", "zho": "zh", "lat": "la", "grc": "el", "ell": "el",
    "gre": "el", "swe": "sv", "nor": "no", "dan": "da", "fin": "fi", "pol": "pl",
    "ces": "cs", "cze": "cs", "slk": "sk", "slo": "sk", "hun": "hu", "ron": "ro",
    "rum": "ro", "tur": "tr", "ara": "ar", "heb": "he", "hin": "hi", "kor": "ko",
    "vie": "vi", "ukr": "uk", "cat": "ca", "eus": "eu", "baq": "eu", "glg": "gl",
    "ind": "id", "may": "ms", "msa": "ms", "tha": "th", "per": "fa", "fas": "fa",
}


class ImportFailure(RuntimeError):
    pass


def log(msg):
    print(msg, file=sys.stderr, flush=True)


class RedspineClient:
    def __init__(self, base_url, timeout=DEFAULT_TIMEOUT):
        parsed = urllib.parse.urlparse(base_url.rstrip("/"))
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ImportFailure(f"invalid base URL: {base_url}")
        self.scheme = parsed.scheme
        self.host = parsed.hostname
        self.port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self.prefix = parsed.path.rstrip("/")
        self.timeout = timeout
        self.cookie = ""
        self.csrf = ""
        self.user = None

    def request(self, method, path, body=None, headers=None, raw=False, expect=None):
        h = dict(headers or {})
        data = None
        if body is not None:
            if isinstance(body, (dict, list)):
                data = json.dumps(body).encode("utf-8")
                h.setdefault("Content-Type", "application/json")
            elif isinstance(body, str):
                data = body.encode("utf-8")
            else:
                data = body
        if self.cookie:
            h.setdefault("Cookie", self.cookie)
        if self.csrf and method not in ("GET", "HEAD"):
            h.setdefault("X-CSRF-Token", self.csrf)
        h.setdefault("Accept", "application/json")
        h.setdefault("User-Agent", "Redspine-Calibre-Importer/1.0")
        if self.scheme == "https":
            conn = http.client.HTTPSConnection(self.host, self.port, timeout=self.timeout)
        else:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            conn.request(method, self.prefix + path, body=data, headers=h)
            res = conn.getresponse()
            raw_body = res.read()
            status = res.status
            hdrs = {k.lower(): v for k, v in res.getheaders()}
        finally:
            conn.close()
        if expect is not None and status != expect:
            if isinstance(expect, (list, tuple, set)):
                ok = status in expect
            else:
                ok = False
            if not ok:
                snippet = raw_body[:500].decode("utf-8", "replace")
                raise ImportFailure(f"{method} {path} -> HTTP {status}: {snippet}")
        if raw:
            return status, hdrs, raw_body
        if not raw_body:
            return status, hdrs, None
        try:
            return status, hdrs, json.loads(raw_body.decode("utf-8"))
        except Exception:
            return status, hdrs, raw_body.decode("utf-8", "replace")

    def login(self, username, password):
        status, hdrs, data = self.request(
            "POST", "/api/v1/auth/web-login",
            {"username": username, "password": password},
            expect=200,
        )
        cookie_header = hdrs.get("set-cookie", "")
        if not cookie_header:
            raise ImportFailure("login returned no session cookie")
        self.cookie = cookie_header.split(";", 1)[0]
        self.csrf = (data or {}).get("csrf_token", "")
        if not self.csrf:
            raise ImportFailure("login returned no CSRF token")
        self.user = (data or {}).get("user", {})
        return data

    def list_works(self, q="", limit=1000):
        path = "/api/v1/works?q=" + urllib.parse.quote(q) + f"&limit={int(limit)}"
        status, _, data = self.request("GET", path, expect=200)
        return data.get("items", []) if isinstance(data, dict) else []

    def work_detail(self, work_id):
        _, _, data = self.request("GET", f"/api/v1/works/{work_id}", expect=200)
        return data

    def create_work(self, title, authors, description=""):
        payload = {"title": title, "authors": authors}
        if description:
            payload["description"] = description
        _, _, data = self.request("POST", "/api/v1/works", payload, expect=201)
        return data

    def patch_work(self, work_id, payload):
        _, _, data = self.request("PATCH", f"/api/v1/works/{work_id}", payload, expect=200)
        return data

    def upload_file(self, path: Path, sha256_hex: str):
        data = path.read_bytes()
        if len(data) == 0 or len(data) > MAX_UPLOAD_BYTES:
            raise ImportFailure(f"file size {len(data)} outside upload limits: {path}")
        _, _, up = self.request(
            "POST", "/api/v1/uploads",
            {"filename": path.name, "byte_size": len(data), "sha256": sha256_hex},
            expect=201,
        )
        upload_id = up.get("upload_id")
        if not upload_id:
            raise ImportFailure(f"upload create returned no upload_id: {up}")
        chunk_size = int(up.get("chunk_size") or 524288)
        offset = 0
        while offset < len(data):
            end = min(offset + chunk_size, len(data))
            chunk = data[offset:end]
            hdrs = {
                "Content-Type": "application/octet-stream",
                "Content-Range": f"bytes {offset}-{end - 1}/{len(data)}",
            }
            status, _, resp = self.request("PUT", f"/api/v1/uploads/{upload_id}", chunk, headers=hdrs, expect=200)
            next_offset = int((resp or {}).get("next_offset", end)) if isinstance(resp, dict) else end
            offset = next_offset
        _, _, comp = self.request(
            "POST", f"/api/v1/uploads/{upload_id}/complete",
            {"auto_approve": False},
            expect=201,
        )
        sid = comp.get("staged_import_id", "")
        if not sid:
            raise ImportFailure(f"complete returned no staged_import_id: {comp}")
        state = comp.get("state", "")
        deadline = time.time() + IMPORT_TIMEOUT
        det = None
        while time.time() < deadline:
            _, _, det = self.request("GET", f"/api/v1/imports/{sid}", expect=200)
            state = (det or {}).get("state", "")
            if state != "awaiting_analysis":
                break
            time.sleep(0.15)
        else:
            raise ImportFailure(f"analysis timed out for import {sid}")
        if state == "failed":
            raise ImportFailure(f"import failed: {(det or {}).get('error_code') or 'unknown error'}")
        return {"staged_import_id": sid, "state": state, "detail": det}

    def patch_import(self, staged_id, payload):
        _, _, data = self.request("PATCH", f"/api/v1/imports/{staged_id}", payload, expect=200)
        return data

    def approve_import(self, staged_id, mode, work_id=None):
        payload = {"mode": mode}
        if work_id:
            payload["work_id"] = work_id
        _, _, data = self.request("POST", f"/api/v1/imports/{staged_id}/approve", payload, expect=200)
        return data

    def upload_cover(self, work_id, data: bytes, content_type: str):
        hdrs = {"Content-Type": content_type or "image/jpeg"}
        _, _, out = self.request("POST", f"/api/v1/works/{work_id}/cover/upload", data, headers=hdrs, expect=200)
        return out


def clean_comment(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    text = re.sub(r"(?i)</p\s*>", "\n\n", text)
    text = re.sub(r"(?i)</div\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace(chr(160), " ").replace(chr(13)+chr(10), chr(10)).replace(chr(13), chr(10))
    lines = []
    blank = False
    for line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if not line:
            if lines and not blank:
                lines.append("")
                blank = True
            continue
        lines.append(line)
        blank = False
    text = "\n".join(lines).strip()
    if len(text) > 10000:
        text = text[:10000]
    return text


def map_language(code: str) -> str:
    c = (code or "").strip().lower()
    if not c:
        return ""
    return LANGUAGE_MAP.get(c, c)


def find_library_file(library: Path, book_path: str, name: str, fmt: str):
    folder = library / (book_path or "")
    ext = fmt.lower()
    candidates = []
    if name:
        if name.lower().endswith("." + ext):
            candidates.append(folder / name)
        else:
            candidates.append(folder / f"{name}.{ext}")
    for p in candidates:
        if p.is_file():
            return p
    if folder.is_dir():
        matches = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == "." + ext)
        if matches:
            return matches[0]
    return None


def load_calibre_books(library: Path, only_id=None, limit=None):
    db_path = library / "metadata.db"
    if not db_path.is_file():
        raise ImportFailure(f"metadata.db not found in {library}")
    uri = "file:" + urllib.parse.quote(str(db_path)) + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA query_only = ON")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for required in ("books", "authors", "books_authors_link", "data"):
            if required not in tables:
                raise ImportFailure(f"not a Calibre metadata.db: missing table {required}")
        optional = {
            "publishers": "books_publishers_link" in tables and "publishers" in tables,
            "languages": "books_languages_link" in tables and "languages" in tables,
            "comments": "comments" in tables,
            "identifiers": "identifiers" in tables,
        }
        pub_sql = (
            "COALESCE((SELECT p.name FROM books_publishers_link l JOIN publishers p ON p.id = l.publisher "
            "WHERE l.book = b.id ORDER BY l.id LIMIT 1), '')"
            if optional["publishers"] else "''"
        )
        lang_sql = (
            "COALESCE((SELECT lang.lang_code FROM books_languages_link l JOIN languages lang ON lang.id = l.lang_code "
            "WHERE l.book = b.id ORDER BY l.item_order LIMIT 1), '')"
            if optional["languages"] else "''"
        )
        comment_sql = "COALESCE((SELECT c.text FROM comments c WHERE c.book = b.id LIMIT 1), '')" if optional["comments"] else "''"
        sql = f"""
            SELECT b.id AS id, COALESCE(b.title, '') AS title, COALESCE(b.path, '') AS path,
                   COALESCE(b.has_cover, 0) AS has_cover, COALESCE(b.uuid, '') AS uuid,
                   COALESCE(b.author_sort, '') AS author_sort,
                   COALESCE((SELECT group_concat(a.name, char(31)) FROM books_authors_link l
                             JOIN authors a ON a.id = l.author WHERE l.book = b.id), '') AS authors,
                   {pub_sql} AS publisher,
                   {lang_sql} AS language,
                   {comment_sql} AS comments
            FROM books b
            ORDER BY b.id ASC
        """
        rows = con.execute(sql).fetchall()
        authors_rows = con.execute(
            "SELECT l.book AS book, a.name AS name FROM books_authors_link l JOIN authors a ON a.id = l.author ORDER BY l.id"
        ).fetchall()
        authors_by_book = {}
        for r in authors_rows:
            authors_by_book.setdefault(int(r["book"]), []).append((r["name"] or "").strip())

        ident_by_book = {}
        if optional["identifiers"]:
            for r in con.execute("SELECT book, type, val FROM identifiers ORDER BY id"):
                ident_by_book.setdefault(int(r["book"]), []).append((str(r["type"]), str(r["val"])))
        formats_by_book = {}
        for r in con.execute("SELECT book, format, name FROM data ORDER BY book, format"):
            formats_by_book.setdefault(int(r["book"]), []).append((str(r["format"]).upper(), str(r["name"] or "")))

        books = []
        for row in rows:
            bid = int(row["id"])
            if only_id is not None and bid != only_id:
                continue
            authors = authors_by_book.get(bid, [])
            if not authors:
                authors = [a.strip() for a in str(row["authors"] or "").split("\x1f") if a.strip()]
            authors = [a for a in authors if a]
            if not authors:
                authors = ["Unknown"]
            fmts = []
            skipped_formats = []
            for fmt, name in formats_by_book.get(bid, []):
                if fmt in SUPPORTED_FORMATS:
                    path = find_library_file(library, row["path"], name, fmt)
                    if path is not None:
                        fmts.append({"format": fmt, "name": path.name, "path": path})
                    else:
                        skipped_formats.append(f"{fmt} (file missing)")
                else:
                    skipped_formats.append(fmt)
            # EPUB first, then PDF, deterministic.
            fmts.sort(key=lambda f: (SUPPORTED_FORMATS.index(f["format"]), f["name"].lower()))
            books.append({
                "calibre_id": bid,
                "title": (row["title"] or "").strip() or f"Calibre book {bid}",
                "authors": authors,
                "path": row["path"] or "",
                "has_cover": int(row["has_cover"] or 0) != 0,
                "uuid": row["uuid"] or "",
                "publisher": (row["publisher"] or "").strip(),
                "language": map_language(row["language"] or ""),
                "description": clean_comment(row["comments"] or ""),
                "identifiers": ident_by_book.get(bid, []),
                "formats": fmts,
                "skipped_formats": skipped_formats,
            })
            if limit is not None and len(books) >= limit:
                break
        return books
    finally:
        con.close()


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


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sniff_cover(data: bytes):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def import_library(library: Path, client, journal_path: Path, args):
    journal = load_journal(journal_path)
    books = load_calibre_books(library, only_id=args.book_id, limit=args.limit)
    summary = {
        "library": str(library),
        "dry_run": bool(args.dry_run),
        "journal": str(journal_path),
        "books_seen": len(books),
        "books_imported": 0,
        "works_created": 0,
        "assets_imported": 0,
        "covers_uploaded": 0,
        "catalog_only_created": 0,
        "skipped": [],
        "planned": [],
        "errors": [],
    }
    for book in books:
        bid = book["calibre_id"]
        key = str(bid)
        entry = journal["books"].get(key, {})
        work_id = entry.get("work_id", "")
        done_formats = entry.get("formats", {})
        title = book["title"]
        formats = book["formats"]
        cover_path = library / book["path"] / "cover.jpg" if (book["has_cover"] and book["path"] and not args.skip_covers) else None
        cover_bytes = None
        cover_type = None
        if cover_path is not None and cover_path.is_file():
            try:
                cb = cover_path.read_bytes()
                if 0 < len(cb) <= MAX_COVER_BYTES:
                    ct = sniff_cover(cb)
                    if ct:
                        cover_bytes, cover_type = cb, ct
            except Exception:
                cover_bytes = None
        try:
            if book["skipped_formats"]:
                for sf in book["skipped_formats"]:
                    summary["skipped"].append({"calibre_id": bid, "title": title, "reason": f"unsupported_format:{sf}"})
            if not formats:
                if args.no_catalog_only:
                    summary["skipped"].append({"calibre_id": bid, "title": title, "reason": "no_supported_formats"})
                    continue
                needs_work = (not work_id) or args.force
                needs_meta = needs_work or not entry.get("metadata_applied", False)
                needs_cover = cover_bytes is not None and (needs_work or not entry.get("cover_uploaded", False))
                if args.dry_run:
                    summary["planned"].append({"calibre_id": bid, "title": title, "action": "catalog_only", "work_id": work_id})
                    continue
                changed = False
                if not work_id or args.force:
                    payload = {"title": title, "authors": book["authors"]}
                    if book["description"] and not args.no_description:
                        payload["description"] = book["description"]
                    w = client.create_work(title, book["authors"], book["description"] if not args.no_description else "")
                    work_id = w.get("id", "")
                    if not work_id:
                        raise ImportFailure(f"work create returned no id: {w}")
                    summary["works_created"] += 1
                    summary["catalog_only_created"] += 1
                    changed = True
                elif needs_meta and not args.no_description and book["description"]:
                    det = client.work_detail(work_id)
                    if not (det.get("description") or "").strip():
                        client.patch_work(work_id, {"description": book["description"]})
                        changed = True
                entry = {"work_id": work_id, "formats": {}, "catalog_only": True, "metadata_applied": True,
                         "cover_uploaded": bool(entry.get("cover_uploaded", False))}
                if cover_bytes is not None and needs_cover:
                    client.upload_cover(work_id, cover_bytes, cover_type)
                    entry["cover_uploaded"] = True
                    summary["covers_uploaded"] += 1
                    changed = True
                journal["books"][key] = entry
                if changed:
                    summary["books_imported"] += 1
                    save_journal(journal_path, journal)
                continue

            # Supported ebook formats present.
            if args.dry_run:
                actions = []
                for f in formats:
                    sha = file_sha256(f["path"])
                    if work_id and done_formats.get(f["format"]) == sha and not args.force:
                        continue
                    actions.append({"format": f["format"], "filename": f["name"], "sha256": sha})
                summary["planned"].append({"calibre_id": bid, "title": title, "action": "ebook",
                                           "work_id": work_id, "formats": actions})
                continue
            changed = False
            imported_any = False
            for f in formats:
                sha = file_sha256(f["path"])
                if work_id and done_formats.get(f["format"]) == sha and not args.force:
                    continue
                log(f"calibre[{bid}] importing {f['format']} {f['name']} ({f['path'].stat().st_size} bytes)")
                res = client.upload_file(f["path"], sha)
                state = res["state"]
                det = res["detail"] or {}
                if state == "duplicate":
                    dup = det.get("duplicate_asset_id") or ""
                    summary["skipped"].append({"calibre_id": bid, "title": title,
                                               "reason": f"duplicate_asset:{dup}", "format": f["format"]})
                    continue
                if state == "needs_review":
                    patch = {"title": title, "authors": book["authors"]}
                    if book["language"]:
                        patch["language"] = book["language"]
                    if book["publisher"]:
                        patch["publisher"] = book["publisher"]
                    client.patch_import(res["staged_import_id"], patch)
                    if work_id:
                        appr = client.approve_import(res["staged_import_id"], "existing", work_id)
                    else:
                        appr = client.approve_import(res["staged_import_id"], "new")
                        work_id = appr.get("work_id", "")
                        if not work_id:
                            raise ImportFailure(f"approve returned no work_id: {appr}")
                        summary["works_created"] += 1
                    summary["assets_imported"] += 1
                    imported_any = True
                    changed = True
                    done_formats[f["format"]] = sha
                elif state == "approved":
                    # Auto-approval should be off, but tolerate a server default.
                    if det.get("work_id") and det.get("asset_id"):
                        work_id = det["work_id"]
                        summary["assets_imported"] += 1
                        imported_any = True
                        changed = True
                        done_formats[f["format"]] = sha
                    else:
                        raise ImportFailure(f"unexpected approved state without ids: {det}")
                else:
                    summary["skipped"].append({"calibre_id": bid, "title": title,
                                               "reason": f"import_state:{state}", "format": f["format"]})
            if work_id:
                if imported_any and not args.no_description and book["description"]:
                    det = client.work_detail(work_id)
                    if not (det.get("description") or "").strip():
                        client.patch_work(work_id, {"description": book["description"]})
                if cover_bytes is not None and (not entry.get("cover_uploaded", False) or args.force):
                    try:
                        client.upload_cover(work_id, cover_bytes, cover_type)
                        entry["cover_uploaded"] = True
                        summary["covers_uploaded"] += 1
                        changed = True
                    except ImportFailure as e:
                        # Invalid cover shouldn't abort the book import; record as error.
                        summary["errors"].append({"calibre_id": bid, "error": f"cover upload: {e}"})
                merged = dict(entry)
                merged.update({
                    "work_id": work_id,
                    "formats": done_formats,
                    "catalog_only": False,
                    "metadata_applied": True,
                    "cover_uploaded": bool(entry.get("cover_uploaded", False)),
                })
                # cover_uploaded may have been set just above; preserve true.
                if entry.get("cover_uploaded"):
                    merged["cover_uploaded"] = True
                journal["books"][key] = merged
                if imported_any:
                    summary["books_imported"] += 1
                if changed:
                    save_journal(journal_path, journal)
            else:
                summary["skipped"].append({"calibre_id": bid, "title": title, "reason": "no_importable_format"})
        except Exception as e:
            summary["errors"].append({"calibre_id": bid, "title": title, "error": str(e)})
            log(f"calibre[{bid}] ERROR: {e}")
            # Persist progress made before the failure if any.
            if work_id:
                entry = dict(entry)
                entry.update({"work_id": work_id, "formats": done_formats})
                journal["books"][key] = entry
                try:
                    save_journal(journal_path, journal)
                except Exception:
                    pass
    return summary


def main():
    ap = argparse.ArgumentParser(description="Read-only Calibre library importer for Redspine")
    ap.add_argument("--library", required=True, help="Calibre library folder containing metadata.db")
    ap.add_argument("--base-url", default=os.environ.get("REDSPINE_URL", "http://127.0.0.1:8080"))
    ap.add_argument("--username", default=os.environ.get("REDSPINE_USERNAME", ""))
    ap.add_argument("--password", default=os.environ.get("REDSPINE_PASSWORD", ""))
    ap.add_argument("--journal", default=os.environ.get(
        "REDSPINE_CALIBRE_JOURNAL",
        str(Path.home() / ".local" / "state" / "redspine" / "calibre-import.json"),
    ), help="Idempotency journal path (never stored inside the Calibre library)")
    ap.add_argument("--book-id", type=int, default=None, help="Import only one Calibre book id")
    ap.add_argument("--limit", type=int, default=None, help="Import at most N Calibre books")
    ap.add_argument("--dry-run", action="store_true", help="Read the Calibre library and print the plan; no HTTP writes")
    ap.add_argument("--force", action="store_true", help="Re-import formats even if recorded in the journal")
    ap.add_argument("--skip-covers", action="store_true", help="Do not upload Calibre cover.jpg files")
    ap.add_argument("--no-catalog-only", action="store_true", help="Skip records with no supported EPUB/PDF files")
    ap.add_argument("--no-description", action="store_true", help="Do not import Calibre comments as descriptions")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    args = ap.parse_args()

    library = Path(args.library).expanduser().resolve()
    if not library.is_dir():
        print(json.dumps({"error": f"library directory not found: {library}"}))
        return 2
    journal_path = Path(args.journal).expanduser().resolve()
    try:
        journal_path.relative_to(library)
        print(json.dumps({"error": "journal must not be inside the Calibre library (it must stay read-only)"}))
        return 2
    except ValueError:
        pass
    client = None
    if not args.dry_run:
        if not args.username or not args.password:
            print(json.dumps({"error": "username and password are required (or set REDSPINE_USERNAME/REDSPINE_PASSWORD)"}))
            return 2
        try:
            client = RedspineClient(args.base_url, timeout=args.timeout)
            client.login(args.username, args.password)
        except Exception as e:
            print(json.dumps({"error": f"login failed: {e}"}))
            return 1
    try:
        summary = import_library(library, client, journal_path, args)
    except Exception as e:
        print(json.dumps({"error": str(e)}))
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
