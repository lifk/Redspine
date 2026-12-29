#!/usr/bin/env python3
"""Live ingest pipeline test: resumable upload -> analysis (EPUB/PDF) -> staged import -> approve -> asset -> sync."""
import argparse, base64, hashlib, http.client, io, json, os, shutil, subprocess, sys, tempfile, time, zipfile
import tempfile

def req(port, method, path, body=None, headers=None, timeout=20, wait_async=True):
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
    if wait_async and method == "POST" and path.endswith("/complete") and r.status == 201 and js and js.get("state") == "awaiting_analysis":
        sid = js.get("staged_import_id", "")
        deadline = time.time() + 12
        while sid and time.time() < deadline:
            st2, _, _, _, det = req(port, "GET", f"/api/v1/imports/{sid}", headers=headers, wait_async=False)
            if st2 == 200 and det and det.get("state") and det.get("state") != "awaiting_analysis":
                js["state"] = det["state"]
                js["error_code"] = det.get("error_code")
                js["work_id"] = det.get("work_id") or ""
                if det.get("job_id"):
                    js["job_id"] = det["job_id"]
                text = json.dumps(js)
                raw = text.encode()
                break
            time.sleep(0.12)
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

COVER_PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAALQAAAEECAIAAAAOEomkAAADPUlEQVR42u3dMU7CcBjG4c+mB2DzDO4mHsWFgxAPYDwIi97ExBnO4OYRHEgaUypQUon0fZ5JTXFof/mA9l+42bwtC4a0VbVebe0IepYvd233k91BZzcv2t7v0E2KdvCvhM+MgTjMDzOj/4L08BYEzoxf4zA/zIxDcZgf4TPjSBzmR/LM2GnsHcSBOBAH4kAciANxUPNZ7HOij6/PwxvcL27tUJMDcSAOEAfiQByIA3EgDsSBOBAH4gBxIA7EgTgQB+JAHIgDcSAOEAfiQByIA3EgDsSBOBAH4kAcIA7EgTgQB+JAHIgDcSAOxAHiQByIA3EgDsSBOKiQ73ib1tP7q73/d54fHk0OPK0gDsSBOBAH4kAcIA7EgTgQB+JAHIiDsp6j/uWihPm52FIYkwNxIA7EgTgQB+JAHIgDcVBOn1fyeWJMDsSBOBAH4kAciANxIA7EAeJAHIgDcSAOynoOtzqaHIgDcSAOEAfiQByIA3EgDsSBOBAH4kAcIA7EgTgQB+JAHIiDcmvCdVu+3J2y2Xq1NTlAHIgDcSAOxIE4EAfiQByIA8SBOBAH4qjLXq8ftWVZz5GTRe8haQs7GmVc5rHimHMZgX00ytBHehy9I7pebU9/AbG/cUgfTWYZZ/yTwD4aZegjNI4JywjsI+gF6VRnKXLOdjTennjzUjlnSH87WmcfxaMP7DaY2VBx4Q1xIA7EgTgQB+JAHIgDcSAOEAeVfOGtu/p1dDHH2R81OfkyEZPjWhdwVOryDqvPywKO0DgmX9UX8oSSMjkm7COqjJSnlUn6SCsj6Ebq9Wr78+iO6mN/45A1xlafe3sijr+5b0Uc+gj94pXED2/ZHeNRLzsyv48n99rKqLvsy4U3EAfiQByIA3EgDsSBOBAH4gBxIA7EQVnPUe5HMjkQB+JAHIgDcSAOEAfiQByIA3EgDsSBOBAH4gBxUNe7TDDnI6TrH69ZNDkQB+JAHIgDceCtrHvRTA7EgTgQB4gDcSAOxIE4EAfiQByIA3FAnXHJ/n5xa3+ZHCAOxIE4EAfiQByIg5rXSbDAz0HgpDjcVkRrZjAiDjOD4TjMDIbjMDMYjsPMYDgOM4N9N5u3pb3AoG8dCbZNvACetgAAAABJRU5ErkJggg==")
COVER_JPEG = base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA4KCw0LCQ4NDA0QDw4RFiQXFhQUFiwgIRokNC43NjMuMjI6QVNGOj1OPjIySGJJTlZYXV5dOEVmbWVabFNbXVn/2wBDAQ8QEBYTFioXFypZOzI7WVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVlZWVn/wAARCABUADwDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDDoopa9I80SlopaChKWiikMKWiigY2ilopmQUUUtIoKKKWgYUUUtIYyloopmQUtFFIoKWiigYUUtFIY2iilpmQlLRS0FCUtFFIYUtFFBQ2ilooMQoopaCgopaKQwoopaChlLRRTMgooopDFooooKFooooGf//Z")

def build_epub_with_cover(title="Cover Book", author="Cover Author", cover=None, body="A book with an embedded cover image."):
    cover = cover if cover is not None else COVER_PNG
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zi = zipfile.ZipInfo("mimetype"); zi.compress_type = zipfile.ZIP_STORED; z.writestr(zi, "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf", f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">urn:uuid:33333333-3333-3333-3333-333333333333</dc:identifier><dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:language>en</dc:language></metadata><manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/><item id="cov" href="cover.png" media-type="image/png" properties="cover-image"/></manifest><spine><itemref idref="ch1"/></spine></package>')
        z.writestr("OEBPS/ch1.xhtml", f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title></head><body><h1>{title}</h1><p>{body}</p></body></html>')
        z.writestr("OEBPS/cover.png", cover)
    return buf.getvalue()

def build_pdf_with_cover(jpeg=None):
    jpeg = jpeg if jpeg is not None else COVER_JPEG
    content = b"q 180 0 0 260 0 0 cm /Im0 Do Q\n"
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 180 260] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /XObject /Subtype /Image /Width 60 /Height 84 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length " + str(len(jpeg)).encode() + b" >>\nstream\n" + jpeg + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"endstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for o in objs:
        offsets.append(len(out)); out.extend(o)
    xref = len(out)
    out.extend(f"xref\n0 {len(objs)+1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(out)

def upload_complete(p, data, filename, bearer, complete_body=None, wait_async=True):
    sha = hashlib.sha256(data).hexdigest()
    st, _, _, text, up = req(p, "POST", "/api/v1/uploads", {"filename": filename, "byte_size": len(data), "sha256": sha}, headers=bearer)
    if st != 201 or up.get("existing_asset") is not None:
        return st, {"error": "create upload failed", "text": text}
    uid = up["upload_id"]
    h = dict(bearer); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(data)-1}/{len(data)}"
    st, _, _, text, _ = req(p, "PUT", f"/api/v1/uploads/{uid}", data, headers=h)
    if st != 200:
        return st, {"error": "chunk failed", "text": text}
    body = b"" if complete_body is None else complete_body
    st, _, _, text, comp = req(p, "POST", f"/api/v1/uploads/{uid}/complete", body, headers=bearer, wait_async=wait_async)
    return st, comp

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server")); ap.add_argument("--port", type=int, default=18089)
    a = ap.parse_args(); root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    tmp = tempfile.mkdtemp(prefix="redspine-ingest-live-"); db = os.path.join(tmp, "redspine.db"); p = a.port
    inbox_dir = os.path.join(tmp, "inbox"); os.makedirs(inbox_dir, exist_ok=True)
    env = dict(os.environ, REDSPINE_DB=db, REDSPINE_WEB_DIR=os.path.join(root, "packages", "web", "web"),
               REDSPINE_INBOX_DIR=inbox_dir, REDSPINE_INBOX_SETTLE_MS="150")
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
        check("asset full GET streams chunked without Content-Length", st == 200 and hd.get("transfer-encoding") == "chunked" and "content-length" not in hd, f"hd={hd}")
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
        # Embedded covers extracted during EPUB/PDF analysis and attached on approval.
        cov_epub = build_epub_with_cover()
        st, comp = upload_complete(p, cov_epub, "cover_book.epub", bearer)
        ce_id = (comp or {}).get("staged_import_id", "")
        check("EPUB with embedded cover completes needs_review", st == 201 and (comp or {}).get("state") == "needs_review" and ce_id, str(comp)[:160])
        st, _, _, text, app_ce = req(p, "POST", f"/api/v1/imports/{ce_id}/approve", {"mode": "new"}, headers=web)
        check("approve EPUB with embedded cover", st == 200 and (app_ce or {}).get("work_id"), f"status={st} {text[:180]}")
        ce_work = (app_ce or {}).get("work_id", "")
        st, _, _, _, ce_det = req(p, "GET", f"/api/v1/works/{ce_work}", headers=cookie_h)
        check("embedded EPUB cover attached to approved work", st == 200 and ce_det.get("cover_image_id") and ce_det.get("cover_url") == f"/api/v1/images/{ce_det.get('cover_image_id')}/cover", str(ce_det)[:240])
        st, hd, raw, _, _ = req(p, "GET", ce_det.get("cover_url", "/missing"), headers=cookie_h)
        check("embedded EPUB cover bytes served exactly", st == 200 and hd.get("content-type") == "image/png" and raw == COVER_PNG, f"status={st} type={hd.get('content-type')} len={len(raw)}")

        cov_pdf = build_pdf_with_cover()
        st, comp = upload_complete(p, cov_pdf, "cover_page.pdf", bearer)
        cp_id = (comp or {}).get("staged_import_id", "")
        check("PDF with embedded JPEG cover completes needs_review", st == 201 and (comp or {}).get("state") == "needs_review" and cp_id, str(comp)[:160])
        st, _, _, _, _ = req(p, "PATCH", f"/api/v1/imports/{cp_id}", {"authors": ["PDF Cover Author"]}, headers=web)
        st, _, _, text, app_cp = req(p, "POST", f"/api/v1/imports/{cp_id}/approve", {"mode": "new"}, headers=web)
        check("approve PDF with embedded cover", st == 200 and (app_cp or {}).get("work_id"), f"status={st} {text[:180]}")
        cp_work = (app_cp or {}).get("work_id", "")
        st, _, _, _, cp_det = req(p, "GET", f"/api/v1/works/{cp_work}", headers=cookie_h)
        check("embedded PDF cover attached to approved work", st == 200 and cp_det.get("cover_image_id") and cp_det.get("cover_url") == f"/api/v1/images/{cp_det.get('cover_image_id')}/cover", str(cp_det)[:240])
        st, hd, raw, _, _ = req(p, "GET", cp_det.get("cover_url", "/missing"), headers=cookie_h)
        check("embedded PDF cover bytes served exactly", st == 200 and hd.get("content-type") == "image/jpeg" and raw == COVER_JPEG, f"status={st} type={hd.get('content-type')} len={len(raw)}")

        # User cover upload replaces an existing cover with raw image bytes.
        old_cover_id = ce_det.get("cover_image_id", "")
        st, _, _, text, upl = req(p, "POST", f"/api/v1/works/{ce_work}/cover/upload", COVER_JPEG, headers={**web, "Content-Type": "image/jpeg"})
        check("cover upload replaces cover with uploaded JPEG", st == 200 and (upl or {}).get("cover_image_id") and upl.get("cover_image_id") != old_cover_id and upl.get("cover_url") == f"/api/v1/images/{upl.get('cover_image_id')}/cover", f"status={st} {text[:200]}")
        st, hd, raw, _, _ = req(p, "GET", upl.get("cover_url", "/missing"), headers=cookie_h)
        check("uploaded cover bytes served exactly", st == 200 and hd.get("content-type") == "image/jpeg" and raw == COVER_JPEG, f"status={st} type={hd.get('content-type')} len={len(raw)}")
        st, _, _, text, badu = req(p, "POST", f"/api/v1/works/{ce_work}/cover/upload", b"not an image", headers={**web, "Content-Type": "image/png"})
        check("cover upload rejects non-image bytes 422", st == 422 and (badu or {}).get("code") == "cover_invalid_image", f"status={st} {text[:160]}")
        no_csrf = {"Cookie": cookie}
        st, _, _, _, _ = req(p, "POST", f"/api/v1/works/{ce_work}/cover/upload", COVER_PNG, headers={**no_csrf, "Content-Type": "image/png"})
        check("cover upload without CSRF -> 403", st == 403, f"status={st}")
        st, _, _, _, _ = req(p, "POST", "/api/v1/works/missing-cover-work/cover/upload", COVER_PNG, headers={**web, "Content-Type": "image/png"})
        check("cover upload unknown work -> 404", st == 404, f"status={st}")

        # Physical copy management: add a copy, edit ownership/condition/location/notes.
        st, _, _, text, copy_add = req(p, "POST", f"/api/v1/works/{ce_work}/copies", {"binding": "paperback", "location": "Shelf B", "condition": "like_new"}, headers=web)
        phys = None
        for ed in (copy_add or {}).get("editions", []):
            if ed.get("binding") == "paperback":
                for c in ed.get("copies", []):
                    if c.get("kind") == "physical":
                        phys = c; break
        check("add physical copy creates physical edition/copy", st == 201 and phys is not None and phys.get("ownership_status") == "owned" and phys.get("condition") == "like_new" and phys.get("location") == "Shelf B", f"status={st} {text[:200]}")
        copy_id = (phys or {}).get("id", "")
        st, _, _, text, copy_pat = req(p, "PATCH", f"/api/v1/copies/{copy_id}", {"ownership_status": "lent", "condition": "fair", "location": "", "notes": "Borrowed by Sam", "lent_to": "Sam"}, headers=web)
        pc = None
        for ed in (copy_pat or {}).get("editions", []):
            for c in ed.get("copies", []):
                if c.get("id") == copy_id:
                    pc = c
        check("PATCH copy updates ownership/condition/clears location/notes", st == 200 and pc is not None and pc.get("ownership_status") == "lent" and pc.get("condition") == "fair" and pc.get("location") is None and pc.get("notes") == "Borrowed by Sam" and pc.get("lent_to") == "Sam", f"status={st} {text[:200]}")
        st, _, _, text, copy_ret = req(p, "PATCH", f"/api/v1/copies/{copy_id}", {"ownership_status": "owned", "location": "Desk"}, headers=web)
        rc = None
        for ed in (copy_ret or {}).get("editions", []):
            for c in ed.get("copies", []):
                if c.get("id") == copy_id:
                    rc = c
        check("PATCH copy away from lent clears lent_to and sets location", st == 200 and rc is not None and rc.get("ownership_status") == "owned" and rc.get("lent_to") is None and rc.get("location") == "Desk", f"status={st} {text[:200]}")
        st, _, _, _, badcopy = req(p, "PATCH", f"/api/v1/copies/{copy_id}", {"ownership_status": "stolen"}, headers=web)
        check("PATCH copy invalid ownership -> 422", st == 422, f"status={st}")
        st, _, _, _, _ = req(p, "PATCH", f"/api/v1/copies/{copy_id}", {"condition": "good"}, headers={"Cookie": cookie, "Content-Type": "application/json"})
        check("PATCH copy without CSRF -> 403", st == 403, f"status={st}")
        st, _, _, _, _ = req(p, "PATCH", "/api/v1/copies/missing-copy-id", {"condition": "good"}, headers=web)
        check("PATCH unknown copy -> 404", st == 404, f"status={st}")
        st, _, _, _, _ = req(p, "POST", f"/api/v1/works/{ce_work}/copies", {"binding": "scroll"}, headers=web)
        check("add copy invalid binding -> 422", st == 422, f"status={st}")

        # Background ingest pipeline: async complete -> queued job -> auto-approve complete EPUB.
        auto_epub = build_epub_with_cover("Auto Approved", "Auto Author", body="A complete EPUB eligible for auto-approve.")
        st, comp = upload_complete(p, auto_epub, "auto_approved.epub", bearer, complete_body={"auto_approve": True}, wait_async=False)
        auto_sid = (comp or {}).get("staged_import_id", "")
        auto_job_id = (comp or {}).get("job_id", "")
        check("complete returns awaiting_analysis with ingest job id", st == 201 and (comp or {}).get("state") == "awaiting_analysis" and (comp or {}).get("job_id") and auto_sid, str(comp)[:220])
        st, _, _, _, adet = req(p, "GET", f"/api/v1/imports/{auto_sid}", headers=cookie_h)
        check("import detail exposes analysis job state while awaiting", st == 200 and adet.get("state") in ("awaiting_analysis", "needs_review", "approved") and adet.get("job_id") == auto_job_id and adet.get("job_state") in ("queued", "running", "waiting_retry", "succeeded"), str(adet)[:260])
        st, _, _, text, runres = req(p, "POST", "/api/v1/jobs/run", b"", headers=web)
        check("jobs/run processes durable ingest queue (200)", st == 200 and isinstance(runres.get("processed"), int), f"status={st} {text[:160]}")
        auto_final = None
        for _ in range(80):
            st, _, _, _, adet = req(p, "GET", f"/api/v1/imports/{auto_sid}", headers=cookie_h)
            if adet.get("state") != "awaiting_analysis":
                auto_final = adet; break
            time.sleep(0.15)
        check("background ingest auto-approves complete EPUB with embedded metadata", auto_final is not None and auto_final.get("state") == "approved" and auto_final.get("work_id") and auto_final.get("job_state") == "succeeded", str(auto_final)[:320])
        auto_work = (auto_final or {}).get("work_id", "")
        st, _, _, _, awd = req(p, "GET", f"/api/v1/works/{auto_work}", headers=cookie_h)
        check("auto-approved work visible with title/author/embedded cover", st == 200 and awd.get("title") == "Auto Approved" and awd.get("authors") == ["Auto Author"] and awd.get("cover_url") and awd.get("cover_image_id"), str(awd)[:260])
        st, hd, raw, _, _ = req(p, "GET", awd.get("cover_url", "/missing"), headers=cookie_h)
        check("auto-approved embedded cover bytes served", st == 200 and hd.get("content-type") == "image/png" and raw == COVER_PNG, f"status={st} len={len(raw)}")
        st, _, _, _, jobs_resp = req(p, "GET", "/api/v1/jobs?state=succeeded&limit=20", headers=cookie_h)
        ingest_jobs = [j for j in (jobs_resp or {}).get("items", []) if j.get("kind") == "ingest.analyze"]
        check("jobs API lists succeeded ingest.analyze job", st == 200 and any(j.get("id") == auto_job_id for j in ingest_jobs), str(jobs_resp)[:260])

        # Same title+author with different bytes must not auto-approve again (conservative duplicate guard).
        dup_epub = build_epub_with_cover("Auto Approved", "Auto Author", body="Same title and author but different file bytes.")
        st, comp2 = upload_complete(p, dup_epub, "auto_duplicate_title.epub", bearer, complete_body={"auto_approve": True}, wait_async=True)
        check("auto-approve skips duplicate title/author and lands in needs_review", st == 201 and (comp2 or {}).get("state") == "needs_review", str(comp2)[:220])

        # Watched inbox folder: drop a book, wait for automatic staged import + analysis, approve it.
        inbox_book = build_epub_with_cover("Inbox Imported", "Inbox Author", body="Dropped into the watched inbox.")
        open(os.path.join(inbox_dir, "inbox_book.epub"), "wb").write(inbox_book)
        open(os.path.join(inbox_dir, "junk.txt"), "wb").write(b"not a book")
        inbox_moved = None
        for _ in range(60):
            st, _, _, _, ilst = req(p, "GET", "/api/v1/imports?state=needs_review", headers=cookie_h)
            if st == 200:
                for it in (ilst or {}).get("items", []):
                    if it.get("filename") == "inbox_book.epub":
                        inbox_moved = it; break
            if inbox_moved is not None:
                break
            time.sleep(0.15)
        check("watched inbox stages and analyzes dropped EPUB", inbox_moved is not None and inbox_moved.get("title") == "Inbox Imported" and inbox_moved.get("format") == "epub", str(inbox_moved)[:260])
        processed_dir = os.path.join(inbox_dir, ".processed")
        rejected_dir = os.path.join(inbox_dir, ".rejected")
        check("watched inbox moves handled and unsupported files aside",
              os.path.isdir(processed_dir) and any("inbox_book.epub" in n for n in os.listdir(processed_dir))
              and os.path.isdir(rejected_dir) and any("junk.txt" in n for n in os.listdir(rejected_dir)),
              f"processed={os.listdir(processed_dir) if os.path.isdir(processed_dir) else []} rejected={os.listdir(rejected_dir) if os.path.isdir(rejected_dir) else []}")
        inbox_id = (inbox_moved or {}).get("id", "")
        st, _, _, text, inbox_appr = req(p, "POST", f"/api/v1/imports/{inbox_id}/approve", {"mode": "new"}, headers=web)
        check("approve watched-inbox import creates work", st == 200 and (inbox_appr or {}).get("work_id"), f"status={st} {text[:180]}")

        # Catalog + reading-progress export endpoints (JSON and CSV).
        st, _, _, _, _ = req(p, "GET", "/api/v1/export?format=json", wait_async=False)
        check("export requires authentication", st == 401, f"status={st}")
        st, ehd, raw_exp, _, ej = req(p, "GET", "/api/v1/export?format=json", headers=cookie_h)
        works_exp = (ej or {}).get("works", []) if isinstance(ej, dict) else []
        iw = next((w for w in works_exp if w.get("title") == "Inbox Imported"), None)
        check("JSON catalog export includes works and reading fields", st == 200 and "application/json" in ehd.get("content-type", "") and "attachment" in ehd.get("content-disposition", "") and iw and iw.get("authors") == ["Inbox Author"] and "covered_units" in iw and "progression_milli" in iw, f"status={st} n={len(works_exp)} iw={iw}")
        st, chd, craw, ctext, _ = req(p, "GET", "/api/v1/export?format=csv", headers=cookie_h)
        clines = ctext.splitlines()
        check("CSV catalog export has header and exported work row", st == 200 and "text/csv" in chd.get("content-type", "") and len(clines) >= 2 and clines[0].startswith("id,title,authors,") and any("Inbox Imported" in line for line in clines), f"status={st} lines={len(clines)}")
        st, _, _, _, _ = req(p, "GET", "/api/v1/export?format=xml", headers=cookie_h, wait_async=False)
        check("export invalid format -> 422", st == 422, f"status={st}")

        # Duplicate Center similarity groups + merge API.
        st, _, _, _, d1 = req(p, "POST", "/api/v1/works", {"title": "The Duplicate Book!", "authors": ["Dup Author"], "publisher": "Press", "isbn13": "9780143127550"}, headers=web)
        st2, _, _, _, d2 = req(p, "POST", "/api/v1/works", {"title": "the duplicate book", "authors": ["Dup Author"], "publisher": "Press"}, headers=web)
        dup1 = (d1 or {}).get("id", ""); dup2 = (d2 or {}).get("id", "")
        check("create duplicate candidate works", st == 201 and st2 == 201 and dup1 and dup2, f"st={st}/{st2}")
        st, _, _, _, dres = req(p, "GET", "/api/v1/duplicates", headers=cookie_h)
        dgroups = (dres or {}).get("groups", []) if isinstance(dres, dict) else []
        dgroup = next((g for g in dgroups if any(w.get("id") == dup1 for w in g.get("works", [])) and any(w.get("id") == dup2 for w in g.get("works", []))), None)
        check("duplicate center groups similar works", st == 200 and dgroup is not None and dgroup.get("reason") in ("isbn", "title_author") and len(dgroup.get("works", [])) >= 2, str(dgroups)[:260])
        st, _, _, _, _ = req(p, "POST", f"/api/v1/works/{dup1}/merge", {"duplicate_work_id": dup2}, headers=cookie_h)
        check("merge without CSRF -> 403", st == 403, f"status={st}")
        st, _, _, text, merged = req(p, "POST", f"/api/v1/works/{dup1}/merge", {"duplicate_work_id": dup2}, headers=web)
        check("merge duplicate work into survivor", st == 200 and (merged or {}).get("survivor_id") == dup1 and (merged or {}).get("merged_id") == dup2 and int((merged or {}).get("moved_editions", 0)) >= 1, f"status={st} {text[:240]}")
        st, _, _, _, gone = req(p, "GET", f"/api/v1/works/{dup2}", headers=cookie_h)
        check("merged duplicate work is no longer readable", st == 404, f"status={st}")
        st, _, _, _, surv = req(p, "GET", f"/api/v1/works/{dup1}", headers=cookie_h)
        check("survivor keeps merged editions and deduped authors", st == 200 and len((surv or {}).get("editions", [])) >= 2 and (surv or {}).get("authors") == ["Dup Author"], str(surv)[:260])
        st, _, _, _, dres2 = req(p, "GET", "/api/v1/duplicates", headers=cookie_h)
        dgroups2 = (dres2 or {}).get("groups", []) if isinstance(dres2, dict) else []
        still = any(any(w.get("id") in (dup1, dup2) for w in g.get("works", [])) and len(g.get("works", [])) >= 2 for g in dgroups2)
        check("merged works leave duplicate center", st == 200 and not still, str(dgroups2)[:220])
        # Genre and tag admin (list/create/rename/merge/delete).
        st, _, _, _, ga = req(p, "POST", "/api/v1/genres", {"name": "Genre A"}, headers=web)
        st2, _, _, _, gb = req(p, "POST", "/api/v1/genres", {"name": "Genre B"}, headers=web)
        ga_id = (ga or {}).get("id", ""); gb_id = (gb or {}).get("id", "")
        check("create genres with slug", st == 201 and st2 == 201 and ga_id and gb_id and (ga or {}).get("slug") == "genre-a", f"st={st}/{st2} {str(ga)[:120]}")
        st_dup, _, _, _, _ = req(p, "POST", "/api/v1/genres", {"name": "genre a"}, headers=web)
        check("duplicate genre conflict 409", st_dup == 409, f"status={st_dup}")
        st, _, _, _, gr = req(p, "POST", "/api/v1/works", {"title": "Taxonomy Book", "authors": ["Tax Author"], "genres": ["Genre A", "Genre B"]}, headers=web)
        tax_work = (gr or {}).get("id", "")
        st_del, _, _, _, _ = req(p, "DELETE", f"/api/v1/genres/{ga_id}", headers=cookie_h)
        check("genre delete requires CSRF", st_del == 403 or st_del == 405, f"status={st_del}")
        st, _, _, _, _ = req(p, "DELETE", f"/api/v1/genres/{ga_id}", headers=web)
        check("in-use genre delete rejected 409", st == 409, f"status={st}")
        st, _, _, _, gp = req(p, "PATCH", f"/api/v1/genres/{gb_id}", {"name": "Genre B2"}, headers=web)
        check("rename genre", st == 200 and (gp or {}).get("slug") == "genre-b2", f"status={st} {str(gp)[:120]}")
        st, _, _, _, gm = req(p, "POST", f"/api/v1/genres/{ga_id}/merge", {"target_id": gb_id}, headers=web)
        check("merge genre moves work links", st == 200 and (gm or {}).get("id") == gb_id and (gm or {}).get("work_count", 0) >= 1, f"status={st} {str(gm)[:160]}")
        st, _, _, _, wd_tax = req(p, "GET", f"/api/v1/works/{tax_work}", headers=cookie_h)
        tax_genres = (wd_tax or {}).get("genres", [])
        check("surviving genre applies to merged work", st == 200 and "Genre B2" in tax_genres and "Genre A" not in tax_genres, str(tax_genres))
        st, _, _, _, _ = req(p, "DELETE", f"/api/v1/genres/{ga_id}", headers=web)
        check("merged source genre is gone", st == 404 or st == 204, f"status={st}")
        st, _, _, _, gnew = req(p, "POST", "/api/v1/genres", {"name": "Unused Genre"}, headers=web)
        gnew_id = (gnew or {}).get("id", "")
        st, _, _, _, _ = req(p, "DELETE", f"/api/v1/genres/{gnew_id}", headers=web)
        check("unused genre deletes 204", st == 204, f"status={st}")
        st, _, _, _, ta = req(p, "POST", "/api/v1/tags", {"name": "Tag One"}, headers=web)
        st2, _, _, _, tb = req(p, "POST", "/api/v1/tags", {"name": "Tag Two"}, headers=web)
        ta_id = (ta or {}).get("id", ""); tb_id = (tb or {}).get("id", "")
        check("create tags", st == 201 and st2 == 201 and ta_id and tb_id and (ta or {}).get("normalized") == "tag one", f"st={st}/{st2}")
        st_dup, _, _, _, _ = req(p, "POST", "/api/v1/tags", {"name": " tag one "}, headers=web)
        check("duplicate tag conflict 409", st_dup == 409, f"status={st_dup}")
        st, _, _, _, tp = req(p, "PATCH", f"/api/v1/tags/{tb_id}", {"name": "Tag Renamed"}, headers=web)
        check("rename tag", st == 200 and (tp or {}).get("normalized") == "tag renamed", f"status={st} {str(tp)[:120]}")
        st, _, _, _, tm = req(p, "POST", f"/api/v1/tags/{ta_id}/merge", {"target_id": tb_id}, headers=web)
        check("merge tag into target", st == 200 and (tm or {}).get("id") == tb_id, f"status={st}")
        st, _, _, _, tl = req(p, "GET", "/api/v1/tags", headers=cookie_h)
        tnames = [x.get("name") for x in (tl or {}).get("items", [])]
        check("tag list reflects rename/merge", st == 200 and "Tag Renamed" in tnames and "Tag One" not in tnames, str(tnames))
        st, _, _, _, _ = req(p, "DELETE", f"/api/v1/tags/{tb_id}", headers=web)
        check("unused tag deletes 204", st == 204, f"status={st}")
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
