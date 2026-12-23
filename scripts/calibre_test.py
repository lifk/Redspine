#!/usr/bin/env python3
"""Integration test for the read-only Calibre importer against a real Blood server."""
import argparse
import base64
import hashlib
import http.client
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COVER_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAALQAAAEECAIAAAAOEomkAAADPUlEQVR42u3dMU7CcBjG4c+mB2DzDO4mHsWFgxAPYDwIi97ExBnO4OYRHEgaUypQUon0fZ5JTXFof/mA9l+42bwtC4a0VbVebe0IepYvd233k91BZzcv2t7v0E2KdvCvhM+MgTjMDzOj/4L08BYEzoxf4zA/zIxDcZgf4TPjSBzmR/LM2GnsHcSBOBAH4kAciANxUPNZ7HOij6/PwxvcL27tUJMDcSAOEAfiQByIA3EgDsSBOBAH4gBxIA7EgTgQB+JAHIgDcSAOEAfiQByIA3EgDsSBOBAH4kAcIA7EgTgQB+JAHIgDcSAOxAHiQByIA3EgDsSBOKiQ73ib1tP7q73/d54fHk0OPK0gDsSBOBAH4kAcIA7EgTgQB+JAHIiDsp6j/uWihPm52FIYkwNxIA7EgTgQB+JAHIgDcVBOn1fyeWJMDsSBOBAH4kAciANxIA7EAeJAHIgDcSAOynoOtzqaHIgDcSAOEAfiQByIA3EgDsSBOBAH4kAcIA7EgTgQB+JAHIiDcmvCdVu+3J2y2Xq1NTlAHIgDcSAOxIE4EAfiQByIA8SBOBAH4qjLXq8ftWVZz5GTRe8haQs7GmVc5rHimHMZgX00ytBHehy9I7pebU9/AbG/cUgfTWYZZ/yTwD4aZegjNI4JywjsI+gF6VRnKXLOdjTennjzUjlnSH87WmcfxaMP7DaY2VBx4Q1xIA7EgTgQB+JAHIgDcSAOEAeVfOGtu/p1dDHH2R81OfkyEZPjWhdwVOryDqvPywKO0DgmX9UX8oSSMjkm7COqjJSnlUn6SCsj6Ebq9Wr78+iO6mN/45A1xlafe3sijr+5b0Uc+gj94pXED2/ZHeNRLzsyv48n99rKqLvsy4U3EAfiQByIA3EgDsSBOBAH4gBxIA7EQVnPUe5HMjkQB+JAHIgDcSAOEAfiQByIA3EgDsSBOBAH4gBxUNe7TDDnI6TrH69ZNDkQB+JAHIgDceCtrHvRTA7EgTgQB4gDcSAOxIE4EAfiQByIA3FAnXHJ/n5xa3+ZHCAOxIE4EAfiQByIg5rXSbDAz0HgpDjcVkRrZjAiDjOD4TjMDIbjMDMYjsPMYDgOM4N9N5u3pb3AoG8dCbZNvACetgAAAABJRU5ErkJggg=="
)


def check(name, cond, detail=""):
    if not cond:
        raise AssertionError(f"FAIL {name}" + (f" [{detail}]" if detail else ""))
    print(f"PASS {name}" + (f" [{detail}]" if detail else ""), flush=True)


def req(port, method, path, body=None, headers=None, timeout=20):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    h = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode()
        else:
            data = body
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    raw = r.read()
    hdrs = {k.lower(): v for k, v in r.getheaders()}
    conn.close()
    text = raw.decode("utf-8", "replace")
    try:
        js = json.loads(text) if text else None
    except Exception:
        js = None
    return r.status, hdrs, raw, text, js


def wait_health(port, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            st, _, _, _, _ = req(port, "GET", "/healthz", timeout=1)
            if st == 200:
                return True
        except Exception:
            time.sleep(0.15)
    return False


def start_server(binary, port, db, web_dir, log_path):
    env = dict(os.environ)
    env["REDSPINE_DB"] = db
    env["REDSPINE_WEB_DIR"] = web_dir
    logf = open(log_path, "ab")
    p = subprocess.Popen([binary, "--port", str(port)], env=env, stdout=logf, stderr=subprocess.STDOUT)
    if not wait_health(port):
        p.terminate()
        raise RuntimeError("server did not become healthy; log: " + Path(log_path).read_text(errors="replace")[-2000:])
    return p, logf


def stop_server(p, logf):
    p.terminate()
    try:
        p.wait(timeout=5)
    except Exception:
        p.kill()
    logf.close()


def build_calibre_library(root: Path):
    lib = root / "Calibre Library"
    lib.mkdir(parents=True)
    book1 = lib / "Ursula K. Le Guin" / "The Quiet River (1)"
    book2 = lib / "Second Author" / "Plate Book (2)"
    book3 = lib / "Someone" / "Kindle Only (3)"
    for d in (book1, book2, book3):
        d.mkdir(parents=True)
    # Real fixtures from the repo.
    mini = ROOT / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub"
    pdf_outline = ROOT / "packages" / "android" / "core" / "fixtures" / "pdf_outline_2page.pdf"
    pdf_simple = ROOT / "spikes" / "s3-pdf" / "fixtures" / "simple_2page.pdf"
    (book1 / "The Quiet River - Ursula K. Le Guin.epub").write_bytes(mini.read_bytes())
    (book1 / "The Quiet River - Ursula K. Le Guin.pdf").write_bytes(pdf_outline.read_bytes())
    (book1 / "cover.jpg").write_bytes(COVER_PNG)
    (book2 / "Plate Book - Second Author.pdf").write_bytes(pdf_simple.read_bytes())
    (book3 / "Kindle Only - Someone.mobi").write_bytes(b"not a supported ebook format" * 20)
    (book3 / "cover.jpg").write_bytes(COVER_PNG)

    con = sqlite3.connect(str(lib / "metadata.db"))
    con.executescript("""
CREATE TABLE books (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, sort TEXT, author_sort TEXT,
    path TEXT NOT NULL, has_cover INTEGER DEFAULT 0, uuid TEXT, pubdate TEXT, timestamp TEXT, series_index REAL
);
CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE, sort TEXT, link TEXT);
CREATE TABLE books_authors_link (id INTEGER PRIMARY KEY, book INTEGER NOT NULL, author INTEGER NOT NULL);
CREATE TABLE publishers (id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE, sort TEXT);
CREATE TABLE books_publishers_link (id INTEGER PRIMARY KEY, book INTEGER NOT NULL, publisher INTEGER NOT NULL);
CREATE TABLE languages (id INTEGER PRIMARY KEY, lang_code TEXT NOT NULL COLLATE NOCASE UNIQUE);
CREATE TABLE books_languages_link (id INTEGER PRIMARY KEY, book INTEGER NOT NULL, lang_code INTEGER NOT NULL, item_order INTEGER);
CREATE TABLE identifiers (id INTEGER PRIMARY KEY, book INTEGER NOT NULL, type TEXT NOT NULL, val TEXT NOT NULL);
CREATE TABLE comments (id INTEGER PRIMARY KEY, book INTEGER NOT NULL, text TEXT NOT NULL);
CREATE TABLE data (id INTEGER PRIMARY KEY, book INTEGER NOT NULL, format TEXT NOT NULL, uncompressed_size INTEGER NOT NULL, name TEXT NOT NULL);
""")
    con.execute("INSERT INTO books VALUES (1,'The Quiet River','quiet','Le Guin, Ursula K.','Ursula K. Le Guin/The Quiet River (1)',1,'u1','2020-01-01','2020-01-01',1.0)")
    con.execute("INSERT INTO books VALUES (2,'Plate Book','plate','Author, Second','Second Author/Plate Book (2)',0,'u2','2021-01-01','2021-01-01',1.0)")
    con.execute("INSERT INTO books VALUES (3,'Kindle Only','kindle','Someone','Someone/Kindle Only (3)',1,'u3','2022-01-01','2022-01-01',1.0)")
    con.execute("INSERT INTO authors VALUES (1,'Ursula K. Le Guin','Le Guin, Ursula K.','')")
    con.execute("INSERT INTO authors VALUES (2,'Second Author','Author, Second','')")
    con.execute("INSERT INTO authors VALUES (3,'Someone','Someone','')")
    con.execute("INSERT INTO books_authors_link VALUES (1,1,1)")
    con.execute("INSERT INTO books_authors_link VALUES (2,2,2)")
    con.execute("INSERT INTO books_authors_link VALUES (3,3,3)")
    con.execute("INSERT INTO publishers VALUES (1,'Ace Books','Ace Books')")
    con.execute("INSERT INTO books_publishers_link VALUES (1,1,1)")
    con.execute("INSERT INTO languages VALUES (1,'eng')")
    con.execute("INSERT INTO books_languages_link VALUES (1,1,1,0)")
    con.execute("INSERT INTO identifiers VALUES (1,1,'isbn','9780441478125')")
    con.execute("INSERT INTO identifiers VALUES (2,1,'calibre','calibre-1')")
    con.execute("INSERT INTO comments VALUES (1,1,'<p>A river&nbsp;story.</p><p>Second line.</p>')")
    con.execute("INSERT INTO comments VALUES (2,3,'Catalog only description.')")
    con.execute("INSERT INTO data VALUES (1,1,'EPUB',3076,'The Quiet River - Ursula K. Le Guin')")
    con.execute("INSERT INTO data VALUES (2,1,'PDF',1700,'The Quiet River - Ursula K. Le Guin')")
    con.execute("INSERT INTO data VALUES (3,2,'PDF',1284,'Plate Book - Second Author')")
    con.execute("INSERT INTO data VALUES (4,3,'MOBI',820,'Kindle Only - Someone')")
    con.commit()
    con.close()
    return lib


def tree_digest(path: Path):
    h = hashlib.sha256()
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path).as_posix()
        if p.is_file():
            h.update(b"F" + rel.encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
        elif p.is_dir():
            h.update(b"D" + rel.encode() + b"\0")
    return h.hexdigest()


def run_importer(lib, port, journal, extra=None):
    cmd = [
        sys.executable, str(ROOT / "scripts" / "calibre_import.py"),
        "--library", str(lib), "--base-url", f"http://127.0.0.1:{port}",
        "--username", "luis", "--password", "redspine-pass-123",
        "--journal", str(journal),
    ]
    if extra:
        cmd.extend(extra)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180)
    try:
        summary = json.loads(p.stdout)
    except Exception:
        raise AssertionError(f"importer did not print JSON (rc={p.returncode})\nstdout={p.stdout}\nstderr={p.stderr}")
    return p.returncode, summary, p.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server"))
    ap.add_argument("--port", type=int, default=18096)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="redspine-calibre-test-"))
    db = str(tmp / "redspine.db")
    web_dir = str(ROOT / "packages" / "web" / "web")
    log_path = str(tmp / "server.log")
    srv = logf = None
    try:
        lib = build_calibre_library(tmp)
        before = tree_digest(lib)
        srv, logf = start_server(a.binary, a.port, db, web_dir, log_path)
        st, _, _, _, js = req(a.port, "POST", "/api/v1/setup", {
            "username": "luis", "password": "redspine-pass-123", "library_name": "Calibre Test",
        })
        check("server setup for calibre import", st == 201, f"status={st}")
        st, hdrs, _, _, login = req(a.port, "POST", "/api/v1/auth/web-login", {
            "username": "luis", "password": "redspine-pass-123",
        })
        cookie = hdrs.get("set-cookie", "").split(";", 1)[0]
        web = {"Cookie": cookie, "X-CSRF-Token": login["csrf_token"]}

        journal = tmp / "journal.json"
        # Dry run with an unreachable URL must not need network or write a journal.
        dry = subprocess.run([
            sys.executable, str(ROOT / "scripts" / "calibre_import.py"),
            "--library", str(lib), "--base-url", "http://127.0.0.1:1",
            "--dry-run", "--journal", str(journal),
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
        dry_js = json.loads(dry.stdout)
        check("dry run reads library without server or journal writes",
              dry.returncode == 0 and dry_js["books_seen"] == 3 and len(dry_js["planned"]) == 3
              and not journal.exists() and dry_js["assets_imported"] == 0,
              f"rc={dry.returncode} planned={len(dry_js.get('planned', []))}")

        # Journal inside the library must be rejected to keep source read-only.
        bad = subprocess.run([
            sys.executable, str(ROOT / "scripts" / "calibre_import.py"),
            "--library", str(lib), "--base-url", f"http://127.0.0.1:{a.port}",
            "--username", "luis", "--password", "redspine-pass-123",
            "--journal", str(lib / "journal.json"), "--dry-run",
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
        check("journal path inside Calibre library is rejected",
              bad.returncode == 2 and "read-only" in bad.stdout and not (lib / "journal.json").exists(),
              f"rc={bad.returncode} out={bad.stdout[:120]!r}")

        rc, summary, err = run_importer(lib, a.port, journal)
        check("first Calibre import succeeds", rc == 0 and summary["errors"] == [],
              f"rc={rc} errors={summary['errors']} stderr={err[-300:]}")
        check("first import summary counts",
              summary["books_seen"] == 3 and summary["works_created"] == 3
              and summary["assets_imported"] == 3 and summary["covers_uploaded"] == 2
              and summary["catalog_only_created"] == 1,
              json.dumps(summary, sort_keys=True)[:400])
        check("unsupported MOBI format reported as skipped",
              any(s.get("reason") == "unsupported_format:MOBI" and s.get("calibre_id") == 3 for s in summary["skipped"]),
              str(summary["skipped"])[:200])
        check("Calibre library tree unchanged after import (read-only source)",
              tree_digest(lib) == before)

        st, _, _, _, works = req(a.port, "GET", "/api/v1/works?q=&limit=100", headers={"Cookie": cookie})
        items = works.get("items", []) if isinstance(works, dict) else []
        titles = sorted(w["title"] for w in items)
        check("all three Calibre works exist in Redspine",
              st == 200 and titles == ["Kindle Only", "Plate Book", "The Quiet River"], str(titles))
        by_title = {w["title"]: w for w in items}

        # Multi-format work: EPUB + PDF, Calibre metadata and cover.
        w1 = by_title["The Quiet River"]
        st, _, _, _, d1 = req(a.port, "GET", f"/api/v1/works/{w1['id']}", headers={"Cookie": cookie})
        assets1 = [asst for ed in d1.get("editions", []) for cp in ed.get("copies", []) for asst in cp.get("assets", [])]
        fmts1 = sorted((asst["format"], asst["coord_total"]) for asst in assets1)
        check("multi-format book has EPUB(704) + PDF(2) assets",
              st == 200 and fmts1 == [("epub", 704), ("pdf", 2)], str(fmts1))
        authors1 = d1.get("authors", [])
        check("Calibre metadata imported (title/authors/description)",
              d1.get("title") == "The Quiet River" and "Ursula K. Le Guin" in authors1
              and d1.get("description") == "A river story.\n\nSecond line.",
              f"authors={authors1} desc={d1.get('description')!r}")
        check("Calibre cover uploaded and served byte-exact",
              bool(d1.get("cover_url")), str(d1.get("cover_url")))
        st, _, raw, _, _ = req(a.port, "GET", d1["cover_url"], headers={"Cookie": cookie})
        check("uploaded cover bytes match Calibre cover.jpg", st == 200 and raw == COVER_PNG,
              f"status={st} len={len(raw)}")

        # Single PDF book.
        w2 = by_title["Plate Book"]
        st, _, _, _, d2 = req(a.port, "GET", f"/api/v1/works/{w2['id']}", headers={"Cookie": cookie})
        assets2 = [asst for ed in d2.get("editions", []) for cp in ed.get("copies", []) for asst in cp.get("assets", [])]
        check("PDF-only book imported with 2-page asset",
              st == 200 and len(assets2) == 1 and assets2[0]["format"] == "pdf" and assets2[0]["coord_total"] == 2,
              str([(x["format"], x["coord_total"]) for x in assets2]))

        # Catalog-only book + cover.
        w3 = by_title["Kindle Only"]
        st, _, _, _, d3 = req(a.port, "GET", f"/api/v1/works/{w3['id']}", headers={"Cookie": cookie})
        assets3 = [asst for ed in d3.get("editions", []) for cp in ed.get("copies", []) for asst in cp.get("assets", [])]
        check("unsupported-format book becomes catalog-only with description and cover",
              st == 200 and len(assets3) == 0 and d3.get("description") == "Catalog only description."
              and bool(d3.get("cover_url")), f"assets={len(assets3)} cover={bool(d3.get('cover_url'))}")

        # Idempotent rerun with same journal.
        st, _, _, _, before_works = req(a.port, "GET", "/api/v1/works?q=&limit=100", headers={"Cookie": cookie})
        before_count = len(before_works.get("items", []))
        rc2, summary2, err2 = run_importer(lib, a.port, journal)
        st, _, _, _, after_works = req(a.port, "GET", "/api/v1/works?q=&limit=100", headers={"Cookie": cookie})
        after_count = len(after_works.get("items", []))
        check("second import is a no-op with existing journal",
              rc2 == 0 and summary2["errors"] == [] and summary2["works_created"] == 0
              and summary2["assets_imported"] == 0 and summary2["covers_uploaded"] == 0
              and before_count == 3 and after_count == 3,
              f"rc={rc2} summary={json.dumps(summary2, sort_keys=True)[:240]} counts={before_count}->{after_count}")

        # Journal outside library exists and records work ids.
        jdata = json.loads(journal.read_text())
        check("journal records all three Calibre ids and format hashes",
              set(jdata["books"].keys()) == {"1", "2", "3"}
              and all(jdata["books"][k].get("work_id") for k in ("1", "2", "3"))
              and set(jdata["books"]["1"]["formats"].keys()) == {"EPUB", "PDF"},
              str({k: list(v.get("formats", {}).keys()) for k, v in jdata["books"].items()}))
        check("Calibre library tree still unchanged after rerun", tree_digest(lib) == before)

        log_text = Path(log_path).read_text(errors="replace")
        check("server log contains no password/token", "redspine-pass-123" not in log_text and "X-CSRF" not in log_text)
        print(f"CALIBRE_TEST_OK works={after_count} assets=3 covers=2 catalog_only=1")
        return 0
    finally:
        if srv is not None:
            stop_server(srv, logf)
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(str(e))
        sys.exit(1)
