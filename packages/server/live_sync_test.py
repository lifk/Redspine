#!/usr/bin/env python3
"""Live M2 sync contract test against the real Blood server binary.

Covers: device pairing, Bearer sync push/pull, durable dedupe/rejections, conflict copy,
pagination + 410 cursor, status, snapshot + ETag/304, catalog sync, epoch mismatch,
validation/limits, revoked device, and state persistence across a real process restart.

Usage: python3 packages/server/live_sync_test.py --binary /tmp/redspine-server --port 18083
"""
import argparse
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

PASS = 0
FAIL = 0
LOG = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        LOG.append(f"PASS {name}" + (f" [{detail}]" if detail else ""))
    else:
        FAIL += 1
        LOG.append(f"FAIL {name}" + (f" [{detail}]" if detail else ""))


def req(port, method, path, body=None, headers=None, timeout=10):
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


def start_server(binary, port, db, web_dir):
    env = dict(os.environ)
    env["REDSPINE_DB"] = db
    env["REDSPINE_WEB_DIR"] = web_dir
    logf = open(db + ".server.log", "ab")
    p = subprocess.Popen([binary, "--port", str(port)], env=env, stdout=logf, stderr=subprocess.STDOUT)
    if not wait_health(port):
        p.terminate()
        raise RuntimeError("server did not become healthy; log: " + open(db + ".server.log", "rb").read().decode("utf-8", "replace")[-2000:])
    return p, logf


def stop_server(p, logf):
    p.terminate()
    try:
        p.wait(timeout=5)
    except Exception:
        p.kill()
    logf.close()


def cookie_from(headers):
    sc = headers.get("set-cookie", "")
    return sc.split(";", 1)[0]


def hlc(ms, dev, counter=0):
    return f"{ms}-{counter:04x}-{dev[:8]}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server"))
    ap.add_argument("--port", type=int, default=18083)
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    web_dir = os.path.join(repo, "packages", "web", "web")
    tmp = tempfile.mkdtemp(prefix="redspine-sync-live-")
    db = os.path.join(tmp, "redspine.db")
    port = args.port
    srv, logf = start_server(args.binary, port, db, web_dir)
    try:
        base_ms = int(time.time() * 1000)
        # ---- setup + login + work + pairing ----
        st, _, _, _, js = req(port, "GET", "/api/v1/setup/status")
        check("setup status uninitialized", st == 200 and js.get("initialized") is False)
        st, _, _, _, js = req(port, "POST", "/api/v1/setup", {"username": "luis", "password": "redspine-pass-123", "library_name": "Luis Library"})
        check("setup creates owner", st == 201 and js["user"]["role"] == "owner", f"status={st}")
        st, hdrs, _, _, js = req(port, "POST", "/api/v1/auth/web-login", {"username": "luis", "password": "redspine-pass-123"})
        check("web login", st == 200 and js.get("csrf_token"), f"status={st}")
        cookie = cookie_from(hdrs)
        csrf = js["csrf_token"]
        web = {"Cookie": cookie, "X-CSRF-Token": csrf}

        def pair(name):
            st, _, _, _, code = req(port, "POST", "/api/v1/devices/pairing-codes", {}, headers=web)
            if st != 200:
                raise RuntimeError(f"pairing code failed {st} {code}")
            st, _, _, _, pr = req(port, "POST", "/api/v1/auth/pair", {"code": code["code"], "device": {"name": name, "platform": "android", "app_version": "0.2.0"}})
            if st != 200:
                raise RuntimeError(f"pair failed {st} {pr}")
            return pr["token"], pr["device_id"]

        tok1, dev1 = pair("Phone A")
        tok2, dev2 = pair("Phone B")
        check("two devices paired", tok1.startswith("sng_") and tok2.startswith("sng_") and dev1 != dev2, f"dev1={dev1} dev2={dev2}")

        # Real ingest pipeline: upload the mini EPUB, patch author, approve as a new work + asset.
        epub_path = os.path.join(repo, "spikes", "s1-s2-reader", "fixtures", "mini.epub")
        epub = open(epub_path, "rb").read()
        st, _, _, _, up = req(port, "POST", "/api/v1/uploads", {"filename": "mini.epub", "byte_size": len(epub)}, headers=web)
        check("upload create for sync asset", st == 201 and up.get("upload_id"), f"status={st} {up}")
        uid = up["upload_id"]
        h = dict(web); h["Content-Type"] = "application/octet-stream"; h["Content-Range"] = f"bytes 0-{len(epub)-1}/{len(epub)}"
        st, _, _, _, _ = req(port, "PUT", f"/api/v1/uploads/{uid}", epub, headers=h)
        check("upload EPUB bytes", st == 200, f"status={st}")
        st, _, _, _, comp = req(port, "POST", f"/api/v1/uploads/{uid}/complete", b"", headers=web)
        sid = comp.get("staged_import_id", "") if isinstance(comp, dict) else ""
        det = None
        for _ in range(80):
            st2, _, _, _, det = req(port, "GET", f"/api/v1/imports/{sid}", headers={"Cookie": cookie})
            if st2 == 200 and det and det.get("state") != "awaiting_analysis":
                break
            time.sleep(0.1)
        check("upload EPUB analyzed (needs_review, 704 units)", st == 201 and comp.get("state") == "awaiting_analysis" and det.get("state") == "needs_review" and st2 == 200 and det.get("title") == "The Quiet River" and det.get("coord_total") == 704, f"{comp} {det}")
        st, _, _, _, pat = req(port, "PATCH", f"/api/v1/imports/{sid}", {"authors": ["Ursula K. Le Guin"]}, headers=web)
        check("patch import author", st == 200 and pat.get("authors") == ["Ursula K. Le Guin"], f"status={st}")
        st, _, _, _, appr = req(port, "POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"}, headers=web)
        check("approve upload -> work + asset", st == 200 and appr.get("work_id") and appr.get("asset_id"), f"status={st} {appr}")
        work_id = appr.get("work_id", "")
        asset_id = appr.get("asset_id", "")
        base_ms = int(time.time() * 1000)

        def op(op_id, dev, typ, payload, extra=None, counter=0, base=0, at_ms=None):
            o = {"op_id": op_id, "type": typ, "hlc": hlc(at_ms if at_ms is not None else base_ms + 100, dev, counter), "base_seq": base, "payload": payload}
            if extra:
                o.update(extra)
            return o

        def push(token, dev, epoch, ops, raw_body=None, headers=None, expect=200, content_type="application/json"):
            body = raw_body if raw_body is not None else json.dumps({"device_id": dev, "log_epoch": epoch, "ops": ops})
            h = {"Authorization": f"Bearer {token}", "Content-Type": content_type}
            if headers:
                h.update(headers)
            return req(port, "POST", "/api/v1/sync/ops", body, headers=h)

        def bearer(token):
            return {"Authorization": f"Bearer {token}"}

        # Status obtains current epoch.
        st, _, _, _, status0 = req(port, "GET", "/api/v1/sync/status", headers=bearer(tok1))
        check("sync status unauthenticated 401", req(port, "GET", "/api/v1/sync/status")[0] == 401)
        check("sync status empty", st == 200 and status0["personal_seq"] == 0 and status0["min_retained_seq"] == 1 and len(status0["log_epoch"]) > 10, str(status0))
        epoch = status0["log_epoch"]
        # Web cookie can read sync endpoints too.
        st_web, _, _, _, status_web = req(port, "GET", "/api/v1/sync/status", headers={"Cookie": cookie})
        check("sync status via web cookie", st_web == 200 and status_web["log_epoch"] == epoch)

        # ---- Device 1 initial batch (7 ops) ----
        ops1 = [
            op("op-pos-1", dev1, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow", "page": 1, "global_offset": 10, "progression_milli": 100}, "reason": "page_turn", "progression": 1, "total_progression": 10}, {"asset_id": asset_id}, 1),
            op("op-ev-1", dev1, "read.evidence", {"asset_id": asset_id, "ranges": [[0, 20]], "source": "page_view", "session_id": "sess-1", "layout_fingerprint": "lay-1"}, {"asset_id": asset_id, "session_id": "sess-1"}, 2),
            op("op-mask-1", dev1, "read.mask", {"asset_id": asset_id, "ranges": [[5, 10]], "whole": False, "kind": "unread"}, {"asset_id": asset_id}, 3),
            op("op-ann-1", dev1, "annotation.create", {"annotation_id": "ann-1", "asset_id": asset_id, "kind": "highlight", "anchor": "a1", "range": [2, 8], "quote": "The left hand", "note": "first note", "style": "yellow", "chapter_title": "1", "conflict_of": ""}, {"asset_id": asset_id, "annotation_id": "ann-1"}, 4),
            op("op-col-1", dev1, "collection.upsert", {"collection_id": "col-1", "name": "Favorites", "description": "keep", "sort_order": 1}, {"collection_id": "col-1"}, 5),
            op("op-item-1", dev1, "collection.item.set", {"collection_id": "col-1", "work_id": work_id, "present": True, "position": 1}, {"collection_id": "col-1"}, 6),
            op("op-rs-1", dev1, "reading_state.patch", {"asset_id": asset_id, "fields": {"status": "reading", "rating": 4, "notes": "great"}}, {"asset_id": asset_id}, 7),
            op("op-sess-1", dev1, "session.record", {"session_id": "sess-1", "asset_id": asset_id, "started_at": base_ms - 5000, "ended_at": base_ms, "active_ms": 4000, "units_seen": 20, "layout_fingerprint": "lay-1", "start_tz_offset_minutes": 60, "end_tz_offset_minutes": 60}, {"asset_id": asset_id, "session_id": "sess-1"}, 8),
        ]
        st, _, _, text, js = push(tok1, dev1, epoch, ops1)
        check("push d1 batch accepted", st == 200 and len(js.get("accepted", [])) == len(ops1) and not js.get("rejected") and js["server_seq"] == len(ops1), f"status={st} body={text[:300]}")
        seq_after_1 = js["server_seq"]
        accepted1 = {a["op_id"]: a["seq"] for a in js["accepted"]}

        # Retry -> all duplicates, same seqs, no new seq.
        st, _, _, text, js = push(tok1, dev1, epoch, ops1)
        check("duplicate retry returns duplicates", st == 200 and len(js.get("duplicates", [])) == len(ops1) and not js.get("accepted") and js["server_seq"] == seq_after_1, text[:300])
        # Same op_id with different payload -> rejected op_id_conflict.
        bad_dup = [op("op-pos-1", dev1, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow", "page": 2, "global_offset": 99, "progression_milli": 900}, "reason": "jump", "progression": 9, "total_progression": 10}, {"asset_id": asset_id}, 9)]
        st, _, _, text, js = push(tok1, dev1, epoch, bad_dup)
        check("same op_id different payload rejected", st == 200 and any(r["code"] == "op_id_conflict" for r in js.get("rejected", [])) and js["server_seq"] == seq_after_1, text[:300])

        # ---- Device 2 evidence + position ----
        ops2 = [
            op("op-pos-2", dev2, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow", "page": 1, "global_offset": 25, "progression_milli": 250}, "reason": "page_turn", "progression": 2, "total_progression": 10}, {"asset_id": asset_id}, 1),
            op("op-ev-2", dev2, "read.evidence", {"asset_id": asset_id, "ranges": [[20, 30]], "source": "page_view", "session_id": "sess-2", "layout_fingerprint": "lay-2"}, {"asset_id": asset_id}, 2),
        ]
        st, _, _, text, js = push(tok2, dev2, epoch, ops2)
        check("push d2 batch accepted", st == 200 and len(js.get("accepted", [])) == 2 and js["server_seq"] == seq_after_1 + 2, text[:300])
        seq_after_2 = js["server_seq"]

        # ---- Conflict copy: d1 creates ann-c, d2 deletes, d1 patches with base_seq 0 ----
        st, _, _, _, js = push(tok1, dev1, epoch, [op("op-ann-c-create", dev1, "annotation.create", {"annotation_id": "ann-c", "asset_id": asset_id, "kind": "note", "anchor": "a9", "quote": "", "note": "original", "style": "", "chapter_title": "", "conflict_of": ""}, {"asset_id": asset_id, "annotation_id": "ann-c"}, 10)])
        check("create conflict target annotation", st == 200 and len(js.get("accepted", [])) == 1, str(js)[:200])
        st, _, _, _, js = push(tok2, dev2, epoch, [op("op-ann-c-delete", dev2, "annotation.delete", {"annotation_id": "ann-c", "base_seq": 0}, {"annotation_id": "ann-c"}, 11)])
        check("delete annotation on d2", st == 200 and len(js.get("accepted", [])) == 1, str(js)[:200])
        st, _, _, text, js = push(tok1, dev1, epoch, [op("op-ann-c-patch", dev1, "annotation.patch", {"annotation_id": "ann-c", "fields": {"note": "late edit"}, "base_seq": 0}, {"annotation_id": "ann-c"}, 12, 0)])
        conflict_ok = st == 200 and len(js.get("accepted", [])) == 1 and len(js.get("conflict_copies", [])) == 1 and js["conflict_copies"][0]["conflict_of"] == "ann-c"
        check("concurrent edit-vs-delete creates conflict copy", conflict_ok and js["server_seq"] == seq_after_2 + 4, text[:400])
        conflict_ann_id = js["conflict_copies"][0]["annotation_id"] if conflict_ok else ""
        seq_after_conflict = js["server_seq"]

        # ---- Status ----
        st, _, _, _, status = req(port, "GET", "/api/v1/sync/status", headers=bearer(tok1))
        check("status reflects seq", st == 200 and status["personal_seq"] == seq_after_conflict and status["catalog_seq"] >= 1 and status["min_retained_seq"] == 1 and status["log_epoch"] == epoch and status["server_time"].endswith("Z") and status["server_hlc"], str(status))

        # ---- Pull pagination, filtering, 410 ----
        got = []
        cursor = 0
        pages = 0
        while True:
            st, _, _, text, js = req(port, "GET", f"/api/v1/sync/ops?after={cursor}&limit=3", headers=bearer(tok1))
            check(f"pull page {pages} 200", st == 200, text[:200])
            if st != 200:
                break
            pages += 1
            got += [o["seq"] for o in js["ops"]]
            if not js["has_more"]:
                cursor = js["next_cursor"]
                break
            cursor = js["next_cursor"]
        check("pagination yields contiguous ops 1..seq", got == list(range(1, seq_after_conflict + 1)), f"{got}")
        st, _, _, _, js = req(port, "GET", f"/api/v1/sync/ops?after={seq_after_conflict}", headers=bearer(tok1))
        check("empty pull stays at cursor", st == 200 and js["ops"] == [] and js["next_cursor"] == seq_after_conflict and js["has_more"] is False, str(js)[:200])
        st, _, _, text, js = req(port, "GET", f"/api/v1/sync/ops?after={seq_after_conflict + 50}", headers=bearer(tok1))
        check("pull after beyond seq -> 410 cursor_expired", st == 410 and js.get("code") == "cursor_expired", f"status={st} {text[:200]}")
        st, _, _, _, js = req(port, "GET", "/api/v1/sync/ops?after=0&limit=100&types=read.evidence", headers=bearer(tok1))
        check("pull type filter read.evidence", st == 200 and len(js["ops"]) == 2 and all(o["type"] == "read.evidence" for o in js["ops"]), str([o["type"] for o in js.get("ops", [])]))

        # ---- Snapshot + ETag ----
        st, hdrs, _, text, snap = req(port, "GET", "/api/v1/sync/snapshot", headers=bearer(tok1))
        etag = hdrs.get("etag")
        ok = st == 200 and snap["snapshot_seq"] == seq_after_conflict and snap["log_epoch"] == epoch and etag and snap["catalog"]["works"] and snap["assets"]
        check("snapshot envelope + catalog + assets + etag", bool(ok), f"status={st} etag={etag} text={text[:200]}")
        snap_asset = next((a for a in snap.get("assets", []) if a.get("asset_id") == asset_id), None) if isinstance(snap, dict) else None
        check("snapshot asset is the uploaded EPUB (704 units, epub_text_v1)", snap_asset is not None and snap_asset.get("coord_total") == 704 and snap_asset.get("coord_version") == "epub_text_v1" and snap_asset.get("deleted") is False, str(snap_asset))
        personal = snap.get("personal", {}) if isinstance(snap, dict) else {}
        anns = {a["annotation_id"]: a for a in personal.get("annotations", [])}
        rstates = {r["asset_id"]: r for r in personal.get("read_state", [])}
        positions = personal.get("positions", [])
        colls = personal.get("collections", [])
        rstates_ok = asset_id in rstates and rstates[asset_id]["covered_units"] == 25 and rstates[asset_id]["ranges"] == [[0, 5], [10, 30]] and rstates[asset_id]["masks"] and rstates[asset_id]["contiguous_frontier_end"] == 5 and rstates[asset_id]["furthest_read_end"] == 30
        check("snapshot personal read_state/masks", rstates_ok, str(rstates.get(asset_id, {}))[:300])
        check("snapshot personal positions for both devices", len(positions) >= 2 and {p["device_id"] for p in positions} >= {dev1, dev2}, str(positions)[:300])
        check("snapshot annotations include deleted original + conflict copy", anns.get("ann-1", {}).get("note") == "first note" and anns.get("ann-c", {}).get("deleted") is True and conflict_ann_id in anns and anns[conflict_ann_id].get("conflict_of") == "ann-c" and anns[conflict_ann_id].get("deleted") is False and any(c["annotation_id"] == conflict_ann_id for c in personal.get("annotation_conflicts", [])), str(anns)[:500])
        check("snapshot collections/reading/sessions", any(c["id"] == "col-1" and any(it["work_id"] == work_id for it in c["items"]) for c in colls) and personal.get("reading_states") and personal.get("sessions") and personal.get("daily_stats") is not None, str(colls)[:200])
        st, _, _, _, rstats = req(port, "GET", "/api/v1/reading/stats", headers=bearer(tok1))
        check("reading stats derives totals, days and months from synced sessions",
              st == 200 and rstats.get("total_sessions") == 1 and rstats.get("total_active_ms") == 4000
              and rstats.get("total_units") == 20 and rstats.get("books_reading") == 1
              and rstats.get("annotations", 0) >= 1 and len(rstats.get("days", [])) >= 1
              and len(rstats.get("months", [])) >= 1 and "current_streak_days" in rstats,
              f"status={st} stats={str(rstats)[:260]}")
        st_unauth, _, _, _, _ = req(port, "GET", "/api/v1/reading/stats")
        check("reading stats requires auth", st_unauth == 401, f"status={st_unauth}")
        st, hdrs, raw, _, _ = req(port, "GET", "/api/v1/sync/snapshot", headers={"Authorization": f"Bearer {tok1}", "If-None-Match": etag or ""})
        check("snapshot If-None-Match -> 304 empty", st == 304 and raw == b"", f"status={st} len={len(raw)}")

        # ---- Derived work reading view ----
        st, _, _, text, rd = req(port, "GET", f"/api/v1/works/{work_id}/reading", headers=bearer(tok1))
        ra = next((a for a in rd.get("assets", []) if a.get("asset_id") == asset_id), None) if isinstance(rd, dict) else None
        rstate = next((r for r in rd.get("reading_states", []) if r.get("asset_id") == asset_id), None) if isinstance(rd, dict) else None
        ranns = {a["annotation_id"]: a for a in rd.get("annotations", [])} if isinstance(rd, dict) else {}
        ok = (st == 200 and ra is not None and ra.get("coord_total") == 704 and ra.get("covered_units") == 25
              and ra.get("ranges") == [{"start": 0, "end": 5}, {"start": 10, "end": 30}] and len(ra.get("positions", [])) == 2
              and rstate is not None and rstate.get("status") == "reading" and rstate.get("rating") == 4
              and ranns.get("ann-1", {}).get("note") == "first note" and ranns.get("ann-c", {}).get("deleted") is True
              and conflict_ann_id in ranns and ranns[conflict_ann_id].get("conflict_of") == "ann-c")
        check("work reading view: derived coverage, positions, reading state, annotations", ok, f"status={st} {text[:300]}")

        # ---- Annotations + reading overview derived views ----
        st, _, _, text, anns = req(port, "GET", f"/api/v1/annotations?work_id={work_id}", headers=bearer(tok1))
        aid = {a["annotation_id"]: a for a in anns.get("items", [])} if isinstance(anns, dict) else {}
        check("annotations view returns current + conflict copy, hides deleted", st == 200 and "ann-1" in aid and conflict_ann_id in aid and "ann-c" not in aid and aid[conflict_ann_id].get("conflict_of") == "ann-c", f"status={st} {text[:240]}")
        st, _, _, _, anns2 = req(port, "GET", f"/api/v1/annotations?asset_id={asset_id}&kind=highlight", headers=bearer(tok1))
        check("annotations view kind/asset filter", st == 200 and len(anns2.get("items", [])) >= 1 and all(a["kind"] == "highlight" and a["asset_id"] == asset_id for a in anns2["items"]), str(anns2)[:200])
        st, _, _, text, ov = req(port, "GET", "/api/v1/reading/overview", headers=bearer(tok1))
        ent = next((e for e in ov.get("entries", []) if e.get("work_id") == work_id), None) if isinstance(ov, dict) else None
        ok = st == 200 and ent is not None and ent.get("title") == "The Quiet River" and ent.get("covered_units") == 25 and ent.get("status") == "reading" and ent.get("annotation_count") == 2 and ent.get("resume_global_offset") is not None and ov["counts"]["with_progress"] >= 1
        check("reading overview lists work progress/resume/annotation count", ok, f"status={st} {text[:300]}")

        # ---- Catalog sync ----
        st, _, _, text, cat = req(port, "GET", "/api/v1/sync/catalog?after=0", headers=bearer(tok1))
        ch = cat.get("changes", []) if isinstance(cat, dict) else []
        check("catalog sync returns work change", st == 200 and any(c["id"] == work_id and c["op"] == "upsert" and c["data"]["title"] == "The Quiet River" for c in ch) and cat["next_cursor"] >= 1, text[:300])
        st, _, _, _, cat2 = req(port, "GET", f"/api/v1/sync/catalog?after={cat['next_cursor']}", headers=bearer(tok1))
        check("catalog sync empty after latest", st == 200 and cat2["changes"] == [] and cat2["has_more"] is False)

        # ---- Epoch mismatch ----
        old_epoch = "00000000-0000-7000-8000-00000000dead"
        st, _, _, text, js = push(tok1, dev1, old_epoch, [op("op-epoch-1", dev1, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow", "page": 1, "global_offset": 15, "progression_milli": 150}, "reason": "open", "progression": 2, "total_progression": 10}, {"asset_id": asset_id}, 20)])
        check("push old epoch -> 409 epoch_mismatch", st == 409 and js.get("code") == "epoch_mismatch" and js.get("error_code") == "epoch_mismatch" and js.get("log_epoch") == epoch, f"status={st} {text[:300]}")
        st, _, _, _, status_after_epoch = req(port, "GET", "/api/v1/sync/status", headers=bearer(tok1))
        check("epoch mismatch did not advance seq", status_after_epoch["personal_seq"] == seq_after_conflict)
        st, _, _, text, js = push(tok1, dev1, epoch, [op("op-epoch-1", dev1, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow", "page": 1, "global_offset": 15, "progression_milli": 150}, "reason": "open", "progression": 2, "total_progression": 10}, {"asset_id": asset_id}, 20)])
        check("re-push with current epoch accepted", st == 200 and len(js.get("accepted", [])) == 1 and js["server_seq"] == seq_after_conflict + 1, text[:300])
        seq_after_epoch_ok = js["server_seq"]

        # ---- Validation / limits ----
        bad_range = [op("op-bad-range", dev1, "read.evidence", {"asset_id": asset_id, "ranges": [[700, 705]], "source": "page_view"}, {"asset_id": asset_id}, 21)]
        st, _, _, text, js = push(tok1, dev1, epoch, bad_range)
        check("invalid evidence range rejected not clamped", st == 200 and any(r["op_id"] == "op-bad-range" and r["code"] == "range_out_of_bounds" for r in js.get("rejected", [])) and status_seq(port, tok1) == seq_after_epoch_ok, text[:300])
        unknown_asset = [op("op-bad-asset", dev1, "position.update", {"asset_id": "missing-asset", "locator": {"kind": "epub_flow", "page": 1, "global_offset": 0, "progression_milli": 0}, "reason": "open", "progression": 0, "total_progression": 10}, {"asset_id": "missing-asset"}, 22)]
        st, _, _, text, js = push(tok1, dev1, epoch, unknown_asset)
        check("unknown asset rejected", st == 200 and any(r["op_id"] == "op-bad-asset" and r["code"] == "asset_not_found" for r in js.get("rejected", [])), text[:300])
        st, hdrs, _, text, js = push(tok1, dev1, epoch, [], raw_body="{bad json")
        check("malformed push JSON -> 400 problem+json", st == 400 and "application/problem+json" in hdrs.get("content-type", "") and (js or {}).get("code") == "malformed_json", f"status={st} {text[:200]}")
        unknown_req_ops = [dict(op("op-unk", dev1, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow"}, "reason": "open"}, {"asset_id": asset_id}, 23), bogus=1)]
        st, _, _, text, js = push(tok1, dev1, epoch, unknown_req_ops)
        check("unknown op field -> 422", st == 422 and js.get("code") == "unknown_field", f"status={st} {text[:200]}")
        st, _, _, text, js = push(tok1, dev1, epoch, ops1, content_type="text/plain")
        check("wrong content type -> 415", st == 415, f"status={st}")
        st, _, _, text, js = push(tok1, dev2, epoch, [])
        check("body device mismatch -> 403", st == 403 and js.get("code") == "device_mismatch", f"status={st} {text[:200]}")
        st, _, _, text, _ = req(port, "POST", "/api/v1/sync/ops", json.dumps({"device_id": dev1, "log_epoch": epoch, "ops": []}), headers={"Content-Type": "application/json"})
        check("push without bearer -> 401", st == 401, f"status={st}")
        big_ops = [op(f"op-big-{i}", dev1, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow", "page": 1, "global_offset": 0, "progression_milli": 0}, "reason": "open", "progression": 0, "total_progression": 10}, {"asset_id": asset_id}, 30) for i in range(501)]
        st, _, _, text, js = push(tok1, dev1, epoch, big_ops)
        check("501 ops -> 413 batch_too_large", st == 413 and js.get("code") == "batch_too_large", f"status={st} {text[:200]}")

        # ---- Revoke device 2 ----
        st, _, _, _, _ = req(port, "DELETE", f"/api/v1/devices/{dev2}", headers=web)
        check("delete d2 via web", st == 204, f"status={st}")
        st, _, _, _, _ = req(port, "GET", "/api/v1/sync/status", headers=bearer(tok2))
        check("revoked device bearer -> 401", st == 401, f"status={st}")
        st, _, _, _, _ = push(tok2, dev2, epoch, [])
        check("revoked device push -> 401", st == 401, f"status={st}")

        # ---- Sync compaction / archive ----
        seq_pre_compact = status_seq(port, tok1)
        st, _, _, text, ar0 = req(port, "GET", "/api/v1/sync/archive", headers=bearer(tok1))
        check("archive stats before compaction", st == 200 and ar0["personal_seq"] == seq_pre_compact and ar0["snapshot_seq"] == 0 and ar0["min_retained_seq"] == 1 and ar0["active_ops"] == seq_pre_compact and ar0["archived_ops"] == 0 and ar0["archived_min_seq"] == 0 and ar0["items"] == [] and ar0["log_epoch"] == epoch, f"status={st} {text[:300]}")
        st_bc, hdrs_bc, _, _, snap_before_compact = req(port, "GET", "/api/v1/sync/snapshot", headers=bearer(tok1))
        etag_before_compact = hdrs_bc.get("etag")
        st, _, _, _, _ = req(port, "POST", "/api/v1/sync/compact", {})
        check("compact without auth -> 401", st == 401, f"status={st}")
        st, _, _, _, _ = req(port, "POST", "/api/v1/sync/compact", {}, headers={"Cookie": cookie, "Content-Type": "application/json"})
        check("compact web without CSRF -> 403", st == 403, f"status={st}")
        st, _, _, text, comp = req(port, "POST", "/api/v1/sync/compact", {}, headers=web)
        ok = (st == 200 and comp.get("status") == "ok" and comp.get("snapshot_seq") == seq_pre_compact
              and comp.get("min_retained_seq") == seq_pre_compact + 1 and comp.get("personal_seq") == seq_pre_compact
              and comp.get("catalog_seq", 0) >= 1 and comp.get("archived_this_run") == seq_pre_compact
              and comp.get("active_ops") == 0 and comp.get("archived_ops") == seq_pre_compact
              and comp.get("archived_bytes", 0) > 0 and comp.get("state_json_bytes", 0) > 2 and comp.get("log_epoch") == epoch)
        check("web compact archives active ops into snapshot baseline", ok, f"status={st} {text[:400]}")
        st, _, _, _, status_c = req(port, "GET", "/api/v1/sync/status", headers=bearer(tok1))
        check("status reports compacted archive metadata", st == 200 and status_c["personal_seq"] == seq_pre_compact and status_c["snapshot_seq"] == seq_pre_compact and status_c["min_retained_seq"] == seq_pre_compact + 1 and status_c["active_ops"] == 0 and status_c["archived_ops"] == seq_pre_compact and status_c["log_epoch"] == epoch, str(status_c)[:300])
        st, _, _, text, p410 = req(port, "GET", "/api/v1/sync/ops?after=0", headers=bearer(tok1))
        check("old cursor after compaction -> 410 cursor_expired", st == 410 and p410.get("code") == "cursor_expired" and p410.get("snapshot_seq") == seq_pre_compact and p410.get("min_retained_seq") == seq_pre_compact + 1 and p410.get("log_epoch") == epoch, f"status={st} {text[:300]}")
        st, _, _, _, p_at = req(port, "GET", f"/api/v1/sync/ops?after={seq_pre_compact}", headers=bearer(tok1))
        check("pull at compacted cursor succeeds empty", st == 200 and p_at["ops"] == [] and p_at["next_cursor"] == seq_pre_compact and p_at["min_retained_seq"] == seq_pre_compact + 1, str(p_at)[:200])
        st, _, _, text, ar1 = req(port, "GET", "/api/v1/sync/archive?after=0&limit=5", headers=bearer(tok1))
        aitems = ar1.get("items", []) if isinstance(ar1, dict) else []
        check("archive list pages archived ops", st == 200 and len(aitems) == 5 and [x["seq"] for x in aitems] == [1, 2, 3, 4, 5] and aitems[0]["op_id"] == "op-pos-1" and aitems[0]["type"] == "position.update" and "op-pos-1" in aitems[0]["payload_json"] and aitems[0]["archived_at"] and ar1["has_more"] is True and ar1["next_cursor"] == 5 and ar1["archived_ops"] == seq_pre_compact and ar1["archived_min_seq"] == 1 and ar1["archived_max_seq"] == seq_pre_compact, f"status={st} {text[:400]}")
        st, _, _, text, ar2 = req(port, "GET", f"/api/v1/sync/archive?after={ar1['next_cursor']}&limit=200", headers=bearer(tok1))
        check("archive list remainder has all ops", st == 200 and ar2["has_more"] is False and len(ar2["items"]) == seq_pre_compact - 5 and ar2["items"][-1]["seq"] == seq_pre_compact and ar2["next_cursor"] == seq_pre_compact, f"status={st} {text[:200]}")
        st, hdrs, _, _, snap_after_compact = req(port, "GET", "/api/v1/sync/snapshot", headers=bearer(tok1))
        check("snapshot state unchanged after compaction", st == 200 and snap_after_compact["personal"] == snap_before_compact["personal"] and snap_after_compact["snapshot_seq"] == seq_pre_compact and snap_after_compact["min_retained_seq"] == seq_pre_compact + 1 and hdrs.get("etag") == etag_before_compact, f"etag {etag_before_compact} -> {hdrs.get('etag')}")
        st, _, _, text, js = push(tok1, dev1, epoch, ops1)
        check("dedupe of archived ops survives compaction", st == 200 and len(js.get("duplicates", [])) == len(ops1) and not js.get("accepted") and js["server_seq"] == seq_pre_compact, text[:300])
        st, _, _, text, js = req(port, "POST", "/api/v1/sync/compact", {"through_seq": seq_pre_compact + 50}, headers=web)
        check("compact beyond personal_seq -> 422", st == 422 and (js or {}).get("code") == "validation_failed", f"status={st} {text[:200]}")
        st, _, _, text, js = req(port, "POST", "/api/v1/sync/compact", "{bad", headers={**web, "Content-Type": "application/json"})
        check("compact malformed JSON -> 400", st == 400 and (js or {}).get("code") == "malformed_json", f"status={st} {text[:200]}")
        # Post-compaction pushes: new active ops at seq+1/seq+2, then partial compaction by bearer.
        post1 = [op("op-post-1", dev1, "position.update", {"asset_id": asset_id, "locator": {"kind": "epub_flow", "page": 2, "global_offset": 40, "progression_milli": 400}, "reason": "jump", "progression": 4, "total_progression": 10}, {"asset_id": asset_id}, 61)]
        post2 = [op("op-post-2", dev1, "annotation.create", {"annotation_id": "ann-post", "asset_id": asset_id, "kind": "note", "anchor": "a-post", "range": [30, 40], "quote": "post", "note": "after compact", "style": "green", "chapter_title": "1", "conflict_of": ""}, {"asset_id": asset_id, "annotation_id": "ann-post"}, 62)]
        st, _, _, text, js = push(tok1, dev1, epoch, post1)
        check("push after compaction accepted at seq+1", st == 200 and len(js.get("accepted", [])) == 1 and js["server_seq"] == seq_pre_compact + 1, text[:300])
        st, _, _, text, js = push(tok1, dev1, epoch, post2)
        check("second post-compaction push at seq+2", st == 200 and len(js.get("accepted", [])) == 1 and js["server_seq"] == seq_pre_compact + 2, text[:300])
        st, _, _, text, comp2 = req(port, "POST", "/api/v1/sync/compact", {"through_seq": seq_pre_compact + 1}, headers=bearer(tok1))
        check("partial compaction via device bearer", st == 200 and comp2["snapshot_seq"] == seq_pre_compact + 1 and comp2["min_retained_seq"] == seq_pre_compact + 2 and comp2["archived_this_run"] == 1 and comp2["active_ops"] == 1 and comp2["archived_ops"] == seq_pre_compact + 1, f"status={st} {text[:300]}")
        st, _, _, _, p_partial_old = req(port, "GET", f"/api/v1/sync/ops?after={seq_pre_compact}", headers=bearer(tok1))
        check("cursor before partial snapshot -> 410", st == 410 and p_partial_old.get("code") == "cursor_expired" and p_partial_old.get("snapshot_seq") == seq_pre_compact + 1 and p_partial_old.get("min_retained_seq") == seq_pre_compact + 2, str(p_partial_old)[:200])
        st, _, _, text, p_partial_ok = req(port, "GET", f"/api/v1/sync/ops?after={seq_pre_compact + 1}", headers=bearer(tok1))
        check("pull suffix after partial compaction", st == 200 and len(p_partial_ok["ops"]) == 1 and p_partial_ok["ops"][0]["seq"] == seq_pre_compact + 2 and p_partial_ok["ops"][0]["op_id"] == "op-post-2", f"status={st} {text[:200]}")
        st, _, _, _, status_p = req(port, "GET", "/api/v1/sync/status", headers=bearer(tok1))
        check("status after partial compaction", status_p["personal_seq"] == seq_pre_compact + 2 and status_p["snapshot_seq"] == seq_pre_compact + 1 and status_p["min_retained_seq"] == seq_pre_compact + 2 and status_p["active_ops"] == 1 and status_p["archived_ops"] == seq_pre_compact + 1 and status_p["log_epoch"] == epoch, str(status_p)[:300])
        st, _, _, text, js = req(port, "POST", "/api/v1/sync/compact", {"through_seq": 1}, headers=web)
        check("compact before snapshot_seq -> 422", st == 422 and (js or {}).get("code") == "validation_failed", f"status={st} {text[:200]}")

        # ---- Restart persistence ----
        seq_before_restart = status_seq(port, tok1)
        st, hdrs, _, _, snap_before = req(port, "GET", "/api/v1/sync/snapshot", headers=bearer(tok1))
        etag_before = hdrs.get("etag")
        stop_server(srv, logf)
        srv, logf = start_server(args.binary, port, db, web_dir)
        st, _, _, _, status_after = req(port, "GET", "/api/v1/sync/status", headers=bearer(tok1))
        check("token + seq survive restart", st == 200 and status_after["personal_seq"] == seq_before_restart and status_after["log_epoch"] == epoch, str(status_after))
        check("compaction metadata survives restart", status_after.get("snapshot_seq") == seq_pre_compact + 1 and status_after.get("min_retained_seq") == seq_pre_compact + 2 and status_after.get("active_ops") == 1 and status_after.get("archived_ops") == seq_pre_compact + 1, str(status_after))
        st, hdrs, _, text, snap_after = req(port, "GET", "/api/v1/sync/snapshot", headers=bearer(tok1))
        check("snapshot ETag/state survive restart", st == 200 and hdrs.get("etag") == etag_before and snap_after["personal"] == snap_before["personal"], f"etag {etag_before} -> {hdrs.get('etag')}")
        # Push after restart -> next seq, persisted; snapshot sees it.
        st, _, _, text, js = push(tok1, dev1, epoch, [op("op-ann-2", dev1, "annotation.create", {"annotation_id": "ann-2", "asset_id": asset_id, "kind": "highlight", "anchor": "a2", "range": [10, 15], "quote": "second", "note": "after restart", "style": "blue", "chapter_title": "1", "conflict_of": ""}, {"asset_id": asset_id, "annotation_id": "ann-2"}, 40)])
        check("push after restart accepted at next seq", st == 200 and len(js.get("accepted", [])) == 1 and js["server_seq"] == seq_before_restart + 1, text[:300])
        st, hdrs, _, _, snap2 = req(port, "GET", "/api/v1/sync/snapshot", headers=bearer(tok1))
        anns2 = {a["annotation_id"]: a for a in snap2["personal"]["annotations"]}
        check("post-restart snapshot has old + new annotations + conflict copy", "ann-1" in anns2 and "ann-2" in anns2 and conflict_ann_id in anns2 and anns2["ann-2"]["note"] == "after restart", str(list(anns2))[:200])
        st, _, _, _, pull = req(port, "GET", f"/api/v1/sync/ops?after={seq_before_restart}", headers=bearer(tok1))
        check("pull after restart sees new op", st == 200 and len(pull["ops"]) == 1 and pull["ops"][0]["op_id"] == "op-ann-2", str(pull)[:200])
        st, _, _, _, js = push(tok1, dev1, epoch, ops1)
        check("dedupe survives restart", st == 200 and len(js.get("duplicates", [])) == len(ops1) and not js.get("accepted"), str(js)[:200])

        # Server log must not contain passwords/tokens.
        log_text = open(db + ".server.log", "rb").read().decode("utf-8", "replace")
        check("server log has no secrets", "redspine-pass-123" not in log_text and tok1 not in log_text and "first note" not in log_text)

    finally:
        stop_server(srv, logf)
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)
    LOG.append(f"SUMMARY: {PASS} passed, {FAIL} failed")
    print("\n".join(LOG))
    sys.exit(0 if FAIL == 0 else 1)


def status_seq(port, tok):
    st, _, _, _, js = req(port, "GET", "/api/v1/sync/status", headers={"Authorization": f"Bearer {tok}"})
    return js.get("personal_seq") if st == 200 else -1


if __name__ == "__main__":
    main()