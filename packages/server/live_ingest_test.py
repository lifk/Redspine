#!/usr/bin/env python3
"""Live ingest pipeline test: resumable upload -> analysis (EPUB/PDF) -> staged import -> approve -> asset -> sync."""
import argparse, hashlib, http.client, io, json, os, shutil, subprocess, sys, tempfile, time, zipfile
import tempfile

def req(port, method, path, body=None, headers=None, timeout=20):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    h = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode(); h.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode()
        else:
            data = body
    c.request(method, path, data, h)
    r = c.getresponse(); raw = r.read(); hd = {k.lower(): v for k, v in r.getheaders()}; c.close()
    text = raw.decode("utf-8", "replace")
    try: js = json.loads(text) if text else None
    except Exception: js = None
    return r.status, hd, raw, text, js

def wait_health(port, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if req(port, "GET", "/healthz", timeout=1)[0] == 200: return True
        except Exception: time.sleep(0.15)
    return False

def build_epub(title="Second Book", author="Second Author"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zi = zipfile.ZipInfo("mimetype"); zi.compress_type = zipfile.ZIP_STORED; z.writestr(zi, "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf", f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">urn:uuid:22222222-2222-2222-2222-222222222222</dc:identifier><dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:language>en</dc:language></metadata><manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="ch1"/></spine></package>')
        z.writestr("OEBPS/ch1.xhtml", f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title></head><body><h1>{title}</h1><p>Hello from the second uploaded book.</p></body></html>')
    return buf.getvalue()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server")); ap.add_argument("--port", type=int, default=18089)
    a = ap.parse_args(); root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    tmp = tempfile.mkdtemp(prefix="redspine-ingest-live-"); db = os.path.join(tmp, "redspine.db"); p = a.port
    env = dict(os.environ, REDSPINE_DB=db, REDSPINE_WEB_DIR=os.path.join(root, "packages", "web", "web"))
    lf = open(db + ".log", "wb"); srv = subprocess.Popen([a.binary, "--port", str(p)], env=env, stdout=lf, stderr=subprocess.STDOUT)
    passed = 0; failed = 0; lines = []
    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond: passed += 1; lines.append(f"PASS {name}" + (f" [{detail}]" if detail else ""))
        else: failed += 1; lines.append(f"FAIL {name}" + (f" [{detail}]" if detail else ""))
    def start():
        nonlocal srv, lf
        if not wait_health(p):
            raise RuntimeError("server did not start: " + open(db + ".log", "rb").read().decode("utf-8", "replace")[-1500:])
    try:
        start()
        epub = open(os.path.join(root, "spikes", "s1-s2-reader", "fixtures", "mini.epub"), "rb").read()
        pdf = open(os.path.join(root, "spikes", "s3-pdf", "fixtures", "simple_2page.pdf"), "rb").read()
        enc_pdf = open(os.path.join(root, "spikes", "s3-pdf", "fixtures", "encrypted_rc4.pdf"), "rb").read()
        st, _, _, _, _ = req(p, "GET", "/healthz"); check("health up", st == 200)
        # auth
        st, _, _, _, _ = req(p, "POST", "/api/v1/uploads", {"filename": "x.epub"}, headers={"Content-Type": "application/json"})
        check("upload create unauthenticated 401", st == 401)
        st, _, _, _, _ = req(p, "POST", "/api/v1/setup", {"username": "luis", "password": "redspine-pass-123"}); check("setup", st == 201)
        st, hd, _, _, js = req(p, "POST", "/api/v1/auth/web-login", {"username": "luis", "password": "redspine-pass-123"})
        cookie = hd.get("set-cookie", "").split(";", 1)[0]; csrf = js["csrf_token"]
        web = {"Cookie": cookie, "X-CSRF-Token": csrf}; cookie_h = {"Cookie": cookie}
        st, _, _, _, _ = req(p, "POST", "/api/v1/uploads", {"filename": "x.epub"}, headers={"Cookie": cookie, "Content-Type": "application/json"})
        check("upload create without CSRF -> 403", st == 403)
        st, _, _, _, cj = req(p, "POST", "/api/v1/devices/pairing-codes", {}, headers=web)
        st, _, _, _, pr = req(p, "POST", "/api/v1/auth/pair", {"code": cj["code"], "device": {"name": "Ingest Phone", "platform": "android", "app_version": "0.2.0"}})
        bearer = {"Authorization": f"Bearer {pr['token']}"}; tok = pr["token"]
        check("pair device", st == 200 and tok.startswith("sng_"))
        # create upload via Bearer
        sha_epub = hashlib.sha256(epub).hexdigest()
        st, _, _, text, up = req(p, "POST", "/api/v1/uploads", {"filename": "mini.epub", "byte_size": len(epub), "sha256": sha_epub}, headers=bearer)
        ok = st == 201 and up.get("upload_id") and up.get("chunk_size") == 524288 and up.get("existing_asset") is None
        check("create EPUB upload via bearer (201)", ok, f"status={st} {text[:200]}")
        uid = up["upload_id"]
        # chunk upload 3 pieces
        parts = [epub[:1200], epub[1200:2400], epub[2400:]]
        off = 0
        for idx, part in enumerate(parts):
            h = dict(bearer); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes {off}-{off+len(part)-1}/{len(epub)}"
            st, _, _, text, js = req(p, "PUT", f"/api/v1/uploads/{uid}", part, headers=h)
            ok = st == 200 and js.get("next_offset") == off + len(part) and js.get("received_bytes") == off + len(part)
            check(f"chunk {idx} accepted", ok, f"status={st} {text[:160]}")
            off += len(part)
        # wrong offset (replay last chunk) -> 409 with next_offset
        h = dict(bearer); h["Content-Range"] = f"bytes 0-{len(parts[0])-1}/{len(epub)}"
        st, hd, _, text, js = req(p, "PUT", f"/api/v1/uploads/{uid}", parts[0], headers=h)
        check("wrong offset -> 409 upload_offset_mismatch + next_offset", st == 409 and js.get("code") == "upload_offset_mismatch" and js.get("next_offset") == len(epub), f"status={st} {text[:200]}")
        # complete
        st, _, _, text, comp = req(p, "POST", f"/api/v1/uploads/{uid}/complete", b"", headers=bearer)
        ok = st == 201 and comp.get("state") == "needs_review" and comp.get("staged_import_id") and comp.get("duplicate_asset") is None
        check("complete EPUB -> staged needs_review", ok, f"status={st} {text[:300]}")
        sid = comp["staged_import_id"]
        st, _, _, _, det = req(p, "GET", f"/api/v1/imports/{sid}", headers=cookie_h)
        ok = st == 200 and det.get("title") == "The Quiet River" and det.get("format") == "epub" and det.get("coord_total") == 704 and det.get("spine_count") == 4 and det.get("coord_version") == "epub_text_v1" and det.get("text_model_hash", "").startswith("sha256:") and det.get("language") == "en" and det.get("authors") == []
        check("import detail: EPUB analysis (704 cp, 4 spine, hash, language)", ok, f"status={st} {text[:200]} det={str(det)[:300]}")
        st, _, _, _, lst = req(p, "GET", "/api/v1/imports?state=needs_review", headers=cookie_h)
        check("list imports state=needs_review", st == 200 and any(i["id"] == sid for i in lst.get("items", [])), str(lst)[:200])
        # patch authors
        st, _, _, text, pat = req(p, "PATCH", f"/api/v1/imports/{sid}", {"authors": ["Ursula K. Le Guin"]}, headers=web)
        check("patch proposed authors", st == 200 and pat.get("authors") == ["Ursula K. Le Guin"], f"status={st} {text[:200]}")
        st, _, _, text, pat2 = req(p, "PATCH", f"/api/v1/imports/{sid}", {"authors": []}, headers=web)
        check("patch empty authors -> 422", st == 422, f"status={st}")
        # approve new
        st, _, _, text, appr = req(p, "POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"}, headers=web)
        ok = st == 200 and all(appr.get(k) for k in ("work_id", "edition_id", "copy_id", "asset_id"))
        check("approve new -> work/edition/copy/asset", ok, f"status={st} {text[:240]}")
        work_id = appr.get("work_id", ""); asset_id = appr.get("asset_id", "")
        st, _, _, _, det = req(p, "GET", f"/api/v1/imports/{sid}", headers=cookie_h)
        check("import detail approved with ids", st == 200 and det.get("state") == "approved" and det.get("asset_id") == asset_id and det.get("work_id") == work_id, str(det)[:200])
        st, _, _, _, pat3 = req(p, "PATCH", f"/api/v1/imports/{sid}", {"title": "Nope"}, headers=web)
        check("patch after approval -> 409", st == 409, f"status={st}")
        st, _, _, text, again = req(p, "POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"}, headers=web)
        check("approve twice -> 409", st == 409 and (again or {}).get("code") == "import_already_approved", f"status={st}")
        st, _, _, text, works = req(p, "GET", "/api/v1/works", headers=cookie_h)
        w = next((x for x in works.get("items", []) if x["id"] == work_id), None)
        check("approved work visible in catalog with author", st == 200 and w and w["title"] == "The Quiet River" and w["authors"] == ["Ursula K. Le Guin"] and w["revision"] == 1, str(w))
        st, hd, raw, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=cookie_h)
        check("asset file download matches uploaded bytes", st == 200 and raw == epub and "epub+zip" in hd.get("content-type", "") and hd.get("etag") == f'"{sha_epub}"', f"status={st} len={len(raw)}")
        st, _, raw2, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=bearer)
        check("asset file download via bearer", st == 200 and raw2 == epub, f"status={st}")
        st, hdh, rawh, _, _ = req(p, "HEAD", f"/api/v1/assets/{asset_id}/file", headers=cookie_h)
        check("asset HEAD has length/etag/accept-ranges, no body", st == 200 and rawh == b"" and hdh.get("content-length") == str(len(epub)) and hdh.get("accept-ranges") == "bytes" and hdh.get("etag") == f'"{sha_epub}"', f"status={st} hd={hdh}")
        h = dict(cookie_h); h["Range"] = "bytes=0-99"
        st, hdr, rawr, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=h)
        check("asset Range 0-99 -> 206 partial", st == 206 and rawr == epub[:100] and hdr.get("content-range") == f"bytes 0-99/{len(epub)}" and hdr.get("content-length") == "100", f"status={st} hd={hdr}")
        h = dict(cookie_h); h["Range"] = "bytes=-10"
        st, hdr, rawr, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=h)
        check("asset suffix Range -10 -> 206", st == 206 and rawr == epub[-10:] and hdr.get("content-range", "").endswith(f"-{len(epub)-1}/{len(epub)}"), f"status={st}")
        h = dict(cookie_h); h["Range"] = "bytes=99999-"
        st, hdr, _, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=h)
        check("asset out-of-range -> 416", st == 416 and hdr.get("content-range") == f"bytes */{len(epub)}", f"status={st} hdr={hdr}")
        h = dict(cookie_h); h["If-None-Match"] = f'"{sha_epub}"'
        st, _, raw304, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=h)
        check("asset If-None-Match -> 304", st == 304 and raw304 == b"", f"status={st}")
        st, _, _, text, wd = req(p, "GET", f"/api/v1/works/{work_id}", headers=cookie_h)
        a0 = wd.get("editions", [{}])[0].get("copies", [{}])[0].get("assets", [{}])[0] if isinstance(wd, dict) else {}
        check("work detail includes edition/copy/asset metadata", st == 200 and wd.get("title") == "The Quiet River" and wd.get("authors") == ["Ursula K. Le Guin"] and a0.get("id") == asset_id and a0.get("coord_total") == 704 and a0.get("coord_version") == "epub_text_v1", f"status={st} {text[:200]}")
        st, _, _, _, cat = req(p, "GET", "/api/v1/sync/catalog?after=0", headers=bearer)
        check("catalog sync has approved work", st == 200 and any(c["id"] == work_id and c["data"]["title"] == "The Quiet River" for c in cat.get("changes", [])), str(cat)[:240])
        # duplicate upload via expected sha (existing_asset) then complete duplicate
        st, _, _, _, up2 = req(p, "POST", "/api/v1/uploads", {"filename": "mini-copy.epub", "byte_size": len(epub), "sha256": sha_epub}, headers=web)
        check("create upload with known sha returns existing_asset", st == 201 and (up2.get("existing_asset") or {}).get("id") == asset_id, str(up2)[:200])
        uid2 = up2["upload_id"]; h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(epub)-1}/{len(epub)}"
        st, _, _, _, _ = req(p, "PUT", f"/api/v1/uploads/{uid2}", epub, headers=h)
        st, _, _, text, c2 = req(p, "POST", f"/api/v1/uploads/{uid2}/complete", b"", headers=web)
        check("duplicate complete -> state duplicate + duplicate_asset", st == 201 and c2.get("state") == "duplicate" and (c2.get("duplicate_asset") or {}).get("id") == asset_id, f"status={st} {text[:200]}")
        # second EPUB upload built in test, approve existing -> revision 2
        epub2 = build_epub("Second Book", "Second Author"); sha2 = hashlib.sha256(epub2).hexdigest()
        st, _, _, _, up3 = req(p, "POST", "/api/v1/uploads", {"filename": "second.epub", "byte_size": len(epub2), "sha256": sha2}, headers=web); uid3 = up3["upload_id"]
        h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(epub2)-1}/{len(epub2)}"
        st, _, _, _, _ = req(p, "PUT", f"/api/v1/uploads/{uid3}", epub2, headers=h)
        st, _, _, text, comp3 = req(p, "POST", f"/api/v1/uploads/{uid3}/complete", b"", headers=web)
        check("second EPUB complete needs_review", st == 201 and comp3.get("state") == "needs_review", f"status={st} {text[:200]}")
        sid2 = comp3["staged_import_id"]
        st, _, _, _, det2 = req(p, "GET", f"/api/v1/imports/{sid2}", headers=cookie_h)
        check("second EPUB proposal has title/author", st == 200 and det2.get("title") == "Second Book" and det2.get("authors") == ["Second Author"], str(det2)[:200])
        st, _, _, text, appr2 = req(p, "POST", f"/api/v1/imports/{sid2}/approve", {"mode": "existing", "work_id": work_id}, headers=web)
        check("approve existing attaches second asset/work revision", st == 200 and appr2.get("work_id") == work_id and appr2.get("asset_id") != asset_id, f"status={st} {text[:200]}")
        st, _, _, _, works = req(p, "GET", "/api/v1/works", headers=cookie_h)
        w = next((x for x in works.get("items", []) if x["id"] == work_id), None)
        check("existing work revision bumped to 2", w and w["revision"] == 2, str(w))
        # reject/cancel/error cases
        st, _, _, _, up4 = req(p, "POST", "/api/v1/uploads", {"filename": "one.pdf", "byte_size": len(open(os.path.join(root, "spikes", "s3-pdf", "fixtures", "simple_1page.pdf"), "rb").read())}, headers=web); uid4 = up4["upload_id"]
        p1 = open(os.path.join(root, "spikes", "s3-pdf", "fixtures", "simple_1page.pdf"), "rb").read()
        h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(p1)-1}/{len(p1)}"
        st, _, _, _, _ = req(p, "PUT", f"/api/v1/uploads/{uid4}", p1, headers=h)
        st, _, _, _, comp4 = req(p, "POST", f"/api/v1/uploads/{uid4}/complete", b"", headers=web)
        sid4 = comp4["staged_import_id"]
        st, _, _, _, det4 = req(p, "GET", f"/api/v1/imports/{sid4}", headers=cookie_h)
        check("PDF proposal: 1 page fixed_pages", st == 200 and det4.get("format") == "pdf" and det4.get("coord_total") == 1 and det4.get("page_count") == 1 and det4.get("coord_space") == "fixed_pages", str(det4)[:240])
        st, _, _, _, _ = req(p, "POST", f"/api/v1/imports/{sid4}/reject", {"reason": "not_a_book"}, headers=web)
        check("reject import -> 204", st == 204, f"status={st}")
        st, _, _, _, det4b = req(p, "GET", f"/api/v1/imports/{sid4}", headers=cookie_h)
        check("rejected state persisted", st == 200 and det4b.get("state") == "rejected", str(det4b)[:120])
        st, _, _, _, rejapp = req(p, "POST", f"/api/v1/imports/{sid4}/approve", {"mode": "new"}, headers=web)
        check("approve rejected -> 409", st == 409, f"status={st}")
        # cancel upload
        st, _, _, _, up5 = req(p, "POST", "/api/v1/uploads", {"filename": "cancel.pdf", "byte_size": len(p1)}, headers=web); uid5 = up5["upload_id"]
        h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(p1)-1}/{len(p1)}"
        req(p, "PUT", f"/api/v1/uploads/{uid5}", p1, headers=h)
        st, _, _, _, _ = req(p, "DELETE", f"/api/v1/uploads/{uid5}", headers=web)
        check("cancel upload -> 204", st == 204, f"status={st}")
        st, _, _, text, _ = req(p, "PUT", f"/api/v1/uploads/{uid5}", p1, headers=h)
        check("PUT canceled upload -> 409 upload_closed", st == 409 and "upload_closed" in text, f"status={st} {text[:160]}")
        # PDF 2-page upload approve new + asset download
        st, _, _, _, up6 = req(p, "POST", "/api/v1/uploads", {"filename": "simple_2page.pdf", "byte_size": len(pdf)}, headers=web); uid6 = up6["upload_id"]
        h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(pdf)-1}/{len(pdf)}"
        req(p, "PUT", f"/api/v1/uploads/{uid6}", pdf, headers=h)
        st, _, _, text, comp6 = req(p, "POST", f"/api/v1/uploads/{uid6}/complete", b"", headers=web)
        sid6 = comp6.get("staged_import_id", "")
        st, _, _, _, det6 = req(p, "GET", f"/api/v1/imports/{sid6}", headers=cookie_h)
        check("2-page PDF analysis needs_review", st == 200 and det6.get("state") == "needs_review" and det6.get("coord_total") == 2 and det6.get("page_count") == 2, str(det6)[:200])
        st, _, _, _, _ = req(p, "PATCH", f"/api/v1/imports/{sid6}", {"title": "Simple Two Page", "authors": ["PDF Author"]}, headers=web)
        st, _, _, text, appr6 = req(p, "POST", f"/api/v1/imports/{sid6}/approve", {"mode": "new"}, headers=web)
        check("approve PDF new", st == 200 and appr6.get("work_id") and appr6.get("asset_id"), f"status={st} {text[:160]}")
        st, hd, raw, _, _ = req(p, "GET", f"/api/v1/assets/{appr6['asset_id']}/file", headers=cookie_h)
        check("PDF asset download", st == 200 and raw == pdf and "pdf" in hd.get("content-type", ""), f"status={st} len={len(raw)}")
        # failure cases
        for name, data, expect_codes in [("encrypted.pdf", enc_pdf, ("drm_protected", "pdf_unreadable")), ("corrupt.pdf", b"%PDF-1.4 not a real pdf", ("pdf_unreadable",)), ("notes.txt", b"hello world", ("unsupported_format",))]:
            st, _, _, _, upf = req(p, "POST", "/api/v1/uploads", {"filename": name, "byte_size": len(data)}, headers=web); ufid = upf["upload_id"]
            h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(data)-1}/{len(data)}"
            req(p, "PUT", f"/api/v1/uploads/{ufid}", data, headers=h)
            st, _, _, text, cf = req(p, "POST", f"/api/v1/uploads/{ufid}/complete", b"", headers=web)
            sidf = cf.get("staged_import_id", "")
            st2, _, _, _, detf = req(p, "GET", f"/api/v1/imports/{sidf}", headers=cookie_h)
            check(f"reject analysis failure {name}", st == 201 and cf.get("state") == "failed" and cf.get("error_code") in expect_codes and detf.get("state") == "failed", f"status={st} code={cf.get('error_code')} {text[:160]}")
        # checksum mismatch
        st, _, _, _, upm = req(p, "POST", "/api/v1/uploads", {"filename": "badsha.pdf", "byte_size": len(p1), "sha256": "0" * 64}, headers=web); umid = upm["upload_id"]
        h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(p1)-1}/{len(p1)}"
        req(p, "PUT", f"/api/v1/uploads/{umid}", p1, headers=h)
        st, _, _, text, _ = req(p, "POST", f"/api/v1/uploads/{umid}/complete", b"", headers=web)
        check("checksum mismatch -> 422", st == 422 and "checksum_mismatch" in text, f"status={st} {text[:160]}")
        st, _, _, _, _ = req(p, "DELETE", f"/api/v1/uploads/{umid}", headers=web)
        check("cancel mismatched upload cleans temp", st == 204, f"status={st}")
        # restart persistence
        srv.terminate(); srv.wait(timeout=5); lf.close(); lf = open(db + ".log", "ab"); srv = subprocess.Popen([a.binary, "--port", str(p)], env=env, stdout=lf, stderr=subprocess.STDOUT); start()
        st, _, raw, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=bearer)
        check("asset bytes survive restart", st == 200 and raw == epub, f"status={st}")
        st, _, _, _, detr = req(p, "GET", f"/api/v1/imports/{sid2}", headers=cookie_h)
        check("staged/approved import survives restart", st == 200 and detr.get("state") == "approved" and detr.get("asset_id") == appr2.get("asset_id"), str(detr)[:120])
        # disk blob checks
        blobdir = os.path.join(tmp, "blobs")
        blob_file = os.path.join(blobdir, "sha256", sha_epub[:2], sha_epub[2:4], sha_epub)
        uploads_left = os.listdir(os.path.join(blobdir, "uploads")) if os.path.isdir(os.path.join(blobdir, "uploads")) else []
        check("content-addressed blob exists; upload temp files cleaned", os.path.isfile(blob_file) and len(uploads_left) == 0, f"blob={os.path.isfile(blob_file)} uploads_left={uploads_left}")
        # edit work metadata -> revision bump, FTS search, catalog change
        st, _, _, text, wed = req(p, "PATCH", f"/api/v1/works/{work_id}", {"title": "The Quiet River Revised", "authors": ["Ursula K. Le Guin", "Second Author"], "subtitle": "A novel"}, headers=web)
        check("PATCH work updates title/authors/subtitle + revision", st == 200 and wed.get("title") == "The Quiet River Revised" and wed.get("authors") == ["Ursula K. Le Guin", "Second Author"] and wed.get("subtitle") == "A novel" and wed.get("revision") == 3, f"status={st} {text[:220]}")
        st, _, _, _, searched = req(p, "GET", "/api/v1/works?q=Revised", headers=cookie_h)
        check("FTS search finds edited title", st == 200 and any(w["id"] == work_id and w["title"] == "The Quiet River Revised" for w in searched.get("items", [])), str(searched)[:200])
        st, _, _, _, dete = req(p, "GET", f"/api/v1/works/{work_id}", headers=cookie_h)
        check("edited work detail keeps editions/assets", st == 200 and len(dete.get("editions", [])) == 2 and dete["editions"][0]["copies"][0]["assets"][0]["id"] == asset_id, str(dete)[:200])
        st, _, _, _, catp = req(p, "GET", "/api/v1/sync/catalog?after=0&limit=500", headers=bearer)
        check("catalog sync has revision 3 upsert", st == 200 and any(c["id"] == work_id and c["op"] == "upsert" and c["revision"] == 3 and c["data"]["title"] == "The Quiet River Revised" for c in catp.get("changes", [])), str(catp)[:220])
        st, _, _, _, _ = req(p, "PATCH", f"/api/v1/works/{work_id}", {}, headers=web)
        check("PATCH work empty body -> 422", st == 422, f"status={st}")

        # soft delete work -> hidden, asset 404, catalog delete event
        st, _, _, _, _ = req(p, "DELETE", f"/api/v1/works/{work_id}", headers=web)
        check("delete work -> 204", st == 204, f"status={st}")
        st, _, _, _, _ = req(p, "GET", f"/api/v1/works/{work_id}", headers=cookie_h)
        check("deleted work detail -> 404", st == 404, f"status={st}")
        st, _, _, _, _ = req(p, "GET", f"/api/v1/assets/{asset_id}/file", headers=bearer)
        check("deleted work asset file -> 404", st == 404, f"status={st}")
        st, _, _, _, catd = req(p, "GET", "/api/v1/sync/catalog?after=0&limit=500", headers=bearer)
        check("catalog sync emits delete for deleted work", st == 200 and any(c["id"] == work_id and c["op"] == "delete" and c["data"] is None for c in catd.get("changes", [])), str(catd)[:200])
        log = open(db + ".log", "rb").read().decode("utf-8", "replace")
        check("server log has no secrets", "redspine-pass-123" not in log and tok not in log)
    finally:
        srv.terminate()
        try: srv.wait(timeout=5)
        except Exception: srv.kill()
        lf.close(); shutil.rmtree(tmp, ignore_errors=True)
    lines.append(f"INGEST_LIVE_TESTS passed={passed} failed={failed}")
    report = "\n".join(lines) + "\n"; print(report)
    out = os.path.join(os.path.dirname(__file__), "evidence"); os.makedirs(out, exist_ok=True); open(os.path.join(out, "ingest-live.log"), "w").write(report)
    sys.exit(0 if failed == 0 else 1)

if __name__ == "__main__": main()
