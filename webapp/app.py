"""TARRADCO BOM – internal web page (no AI, no API).

Run:  python webapp/app.py            (then open http://<this-PC-IP>:8000 from any PC on the LAN)

What it does
- Tender archive: create a tender, upload its files (PDF, DWG, DXF, XLSX, images, ZIP/RAR).
- Machine-read every PDF table (parts lists, cut lists, title blocks) -> tables.xlsx.
- Parts table: the engineer fills or edits it, or imports a parts file (JSON from Claude, or the Excel template).
- STOP & ASK gate: open questions / unclear items / empty header fields block the build.
- Build: nesting on stock sizes (MaxRects), exact 6/12 m bar cutting, caps -> plate sheets,
  weights per rule 01, and the TARRADCO Standard BOM Form filled (formulas kept).
- "Package for Claude": one ZIP of the tender to send in the Claude chat; the parts file that
  comes back is imported with one button (hybrid mode).
"""
from __future__ import annotations

import io
import json
import re
import shutil
import socket
import sys
import zipfile
import subprocess
import os
from datetime import date
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file, send_from_directory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from tarradco import bom, bomform, caps, cad  # noqa: E402
from tarradco import reference as ref  # noqa: E402

DATA = ROOT / "data" / "tenders"
DATA.mkdir(parents=True, exist_ok=True)
STATIC = Path(__file__).resolve().parent / "static"

PROFILES = ["PLATE", "SECTION", "PIPE", "CAP", "ROUND_BAR", "FLAT_BAR", "BOUGHT", "CONSUMABLE", "PROCESS", "WELD"]
ITEM_FIELDS = ["id", "profile", "description", "material", "t_mm", "width_mm", "length_mm", "qty",
               "section", "nps", "schedule", "d_mm", "b_mm", "unit_kg", "unit", "cut_method",
               "source", "status", "notes", "sheet"]
NUM_FIELDS = {"t_mm", "width_mm", "length_mm", "qty", "d_mm", "b_mm", "unit_kg"}
HEADER_FIELDS = ["client", "location", "rfq_no", "item_no", "description", "qty", "drawing_no",
                 "revision", "date", "code"]

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024


# ----------------------------------------------------------------- helpers
def slugify(s: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", s.strip(), flags=re.UNICODE).strip("_")
    return s[:60] or "tender"


def tdir(tid: str) -> Path:
    if not re.fullmatch(r"[\w\-]+", tid, flags=re.UNICODE):
        abort(400)
    p = DATA / tid
    if not p.exists():
        abort(404)
    return p


def load_tender(tid: str) -> dict:
    return json.loads((tdir(tid) / "tender.json").read_text(encoding="utf-8"))


def save_tender(tid: str, data: dict) -> None:
    (tdir(tid) / "tender.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def clean_item(it: dict) -> dict:
    out = {}
    for k in ITEM_FIELDS:
        v = it.get(k)
        if v in (None, ""):
            continue
        if k in NUM_FIELDS:
            try:
                v = float(v)
                if v.is_integer():
                    v = int(v)
            except (TypeError, ValueError):
                continue
        out[k] = v if k in NUM_FIELDS else str(v).strip()
    sh = it.get("sheet")                     # forced stock sheet, e.g. [2000, 6000] or "2000x6000"
    if sh not in (None, "", []):
        try:
            nums = sh if isinstance(sh, (list, tuple)) else re.split(r"[x×*, ]+", str(sh).strip())
            w, l = (int(float(n)) for n in nums if str(n).strip())
            out["sheet"] = [w, l]
        except (TypeError, ValueError):
            pass
    for k in ("edge_mm", "stock_mm"):
        if it.get(k) not in (None, ""):
            try:
                out[k] = float(it[k])
            except (TypeError, ValueError):
                pass
    out.setdefault("status", "clear")
    if "profile" in out:
        out["profile"] = out["profile"].upper()
    if out.get("profile") == "SECTION" and "section" in out:
        out["section"] = ref.norm_section(out["section"])
    return out


def to_parts(t: dict) -> dict:
    """Tender record -> engine parts dict."""
    return {"tender": t.get("tender", {}), "settings": t.get("settings", {}),
            "open_questions": t.get("open_questions", []),
            "items": [clean_item(i) for i in t.get("items", []) if i.get("profile")]}


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


# ================================================================= users & login (13/12/2026)
# Users live in data/users.json (password HASHES only – werkzeug scrypt/pbkdf2). First visit with no users
# opens the setup screen to create the admin. Admin: manage users, delete tenders. Engineers: everything else.
import secrets as _secrets
import time as _time
from datetime import datetime as _dt, timedelta as _td
from functools import wraps as _wraps
from flask import redirect as _redirect, session as _session
from werkzeug.security import check_password_hash as _chk, generate_password_hash as _hash

USERS_FILE = ROOT / "data" / "users.json"
_key_file = ROOT / "data" / "secret.key"
if not _key_file.exists():
    _key_file.write_text(_secrets.token_hex(32))
app.secret_key = _key_file.read_text().strip()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=_td(hours=12))
_FAILS: dict = {}          # ip -> [count, first_fail_time]


def _users() -> dict:
    return json.loads(USERS_FILE.read_text(encoding="utf-8")) if USERS_FILE.exists() else {}


def _save_users(u: dict) -> None:
    USERS_FILE.write_text(json.dumps(u, ensure_ascii=False, indent=2), encoding="utf-8")


def current_user():
    name = _session.get("user")
    u = _users().get(name) if name else None
    return (name, u) if u and u.get("active", True) else (None, None)


def _valid_pw(pw: str):
    if len(pw or "") < 6:
        return "الباسورد لازم 6 حروف أو أرقام على الأقل"
    return None


OPEN_PATHS = ("/login", "/api/login", "/api/setup", "/api/setup_needed", "/static/login.html",
              "/static/logo.jpg", "/favicon.ico")


@app.before_request
def _require_login():
    path = request.path
    if path in OPEN_PATHS:
        return None
    name, u = current_user()
    if name:
        _session.permanent = True
        return None
    if path.startswith("/api/"):
        return jsonify({"error": "لازم تسجّل دخول", "login": True}), 401
    return _redirect("/login")


def admin_only(f):
    @_wraps(f)
    def w(*a, **k):
        name, u = current_user()
        if not u or u.get("role") != "admin":
            return jsonify({"error": "العملية دي للمدير بس"}), 403
        return f(*a, **k)
    return w


def log_event(tid: str, action: str, detail: str = "") -> None:
    """Who did what and when – data/tenders/<id>/history.jsonl"""
    try:
        name, u = current_user()
        rec = {"time": _dt.now().strftime("%Y-%m-%d %H:%M:%S"), "user": name, "name": (u or {}).get("name", ""),
               "action": action, "detail": detail}
        with open(DATA / tid / "history.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


@app.get("/login")
def login_page():
    return send_from_directory(STATIC, "login.html")


@app.get("/api/setup_needed")
def setup_needed():
    return jsonify({"setup": not _users()})


@app.post("/api/setup")
def setup():
    if _users():
        return jsonify({"error": "المدير اتعمل قبل كده"}), 400
    b = request.get_json(force=True)
    user, pw, name = (b.get("user") or "").strip().lower(), b.get("password") or "", (b.get("name") or "").strip()
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", user):
        return jsonify({"error": "اسم المستخدم: حروف إنجليزي صغيرة وأرقام (3 لـ 30)"}), 400
    if _valid_pw(pw):
        return jsonify({"error": _valid_pw(pw)}), 400
    _save_users({user: {"name": name or user, "role": "admin", "pw": _hash(pw), "active": True,
                        "created": _dt.now().strftime("%Y-%m-%d %H:%M")}})
    _session.clear(); _session["user"] = user; _session.permanent = True
    return jsonify({"ok": True})


@app.post("/api/login")
def login():
    ip = request.remote_addr or "?"
    n, t0 = _FAILS.get(ip, [0, 0])
    if n >= 5 and _time.time() - t0 < 60:
        return jsonify({"error": "محاولات كتير غلط – استنى دقيقة وحاول تاني"}), 429
    b = request.get_json(force=True)
    user, pw = (b.get("user") or "").strip().lower(), b.get("password") or ""
    u = _users().get(user)
    if not u or not u.get("active", True) or not _chk(u["pw"], pw):
        _FAILS[ip] = [n + 1 if _time.time() - t0 < 60 else 1, t0 if n and _time.time() - t0 < 60 else _time.time()]
        return jsonify({"error": "اسم المستخدم أو الباسورد غلط"}), 401
    _FAILS.pop(ip, None)
    _session.clear(); _session["user"] = user; _session.permanent = True
    return jsonify({"ok": True, "name": u.get("name"), "role": u.get("role")})


@app.post("/api/logout")
def logout():
    _session.clear()
    return jsonify({"ok": True})


@app.get("/api/me")
def me():
    name, u = current_user()
    return jsonify({"user": name, "name": u.get("name"), "role": u.get("role")})


@app.post("/api/me/password")
def change_my_password():
    name, u = current_user()
    b = request.get_json(force=True)
    if not _chk(u["pw"], b.get("old") or ""):
        return jsonify({"error": "الباسورد القديم غلط"}), 400
    if _valid_pw(b.get("new")):
        return jsonify({"error": _valid_pw(b.get("new"))}), 400
    us = _users(); us[name]["pw"] = _hash(b["new"]); _save_users(us)
    return jsonify({"ok": True})


@app.get("/api/users")
@admin_only
def list_users():
    return jsonify([{"user": k, "name": v.get("name"), "role": v.get("role"), "active": v.get("active", True),
                     "created": v.get("created", "")} for k, v in sorted(_users().items())])


@app.post("/api/users")
@admin_only
def add_user():
    b = request.get_json(force=True)
    user = (b.get("user") or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,30}", user):
        return jsonify({"error": "اسم المستخدم: حروف إنجليزي صغيرة وأرقام (3 لـ 30)"}), 400
    us = _users()
    if user in us:
        return jsonify({"error": "الاسم ده موجود"}), 400
    if _valid_pw(b.get("password")):
        return jsonify({"error": _valid_pw(b.get("password"))}), 400
    us[user] = {"name": (b.get("name") or user).strip(), "role": "admin" if b.get("role") == "admin" else "engineer",
                "pw": _hash(b["password"]), "active": True, "created": _dt.now().strftime("%Y-%m-%d %H:%M")}
    _save_users(us)
    return jsonify({"ok": True})


@app.put("/api/users/<user>")
@admin_only
def edit_user(user):
    us = _users()
    if user not in us:
        return jsonify({"error": "مش موجود"}), 404
    b = request.get_json(force=True)
    me_name, _ = current_user()
    if "active" in b:
        if user == me_name and not b["active"]:
            return jsonify({"error": "مينفعش توقف حسابك إنت"}), 400
        us[user]["active"] = bool(b["active"])
    if b.get("password"):
        if _valid_pw(b["password"]):
            return jsonify({"error": _valid_pw(b["password"])}), 400
        us[user]["pw"] = _hash(b["password"])
    if b.get("name"):
        us[user]["name"] = b["name"].strip()
    if b.get("role") in ("admin", "engineer"):
        if user == me_name and b["role"] != "admin":
            return jsonify({"error": "مينفعش تشيل صلاحية المدير من نفسك"}), 400
        us[user]["role"] = b["role"]
    _save_users(us)
    return jsonify({"ok": True})


@app.get("/api/tenders/<tid>/history")
def tender_history(tid):
    f = tdir(tid) / "history.jsonl"
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []
    return jsonify(rows[-200:][::-1])


# ----------------------------------------------------------------- pages
@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/static/<path:name>")
def static_files(name):
    return send_from_directory(STATIC, name)


# ----------------------------------------------------------------- reference
@app.get("/api/ref")
def api_ref():
    cap_list = sorted({(c.nps, c.schedule) for c in caps.cap_index()}, key=lambda x: (float(x[0]), x[1]))
    return jsonify({
        "profiles": PROFILES,
        "sections": list(ref.section_table().keys()),
        "plate_t": ref.plate_thicknesses(),
        "caps": [{"nps": n, "schedule": s} for n, s in cap_list],
        "header_fields": HEADER_FIELDS,
    })


# ----------------------------------------------------------------- tenders
@app.get("/api/tenders")
def list_tenders():
    out = []
    for p in sorted(DATA.iterdir(), reverse=True):
        f = p / "tender.json"
        if f.exists():
            t = json.loads(f.read_text(encoding="utf-8"))
            built = (p / "out" / "BOM_TARRADCO_Form.xlsx").exists()
            fdir = p / "files"
            nfiles = sum(1 for x in fdir.rglob("*") if x.is_file()) if fdir.exists() else 0
            openq = sum(1 for q in t.get("open_questions", []) if not str(q.get("answer", "")).strip())
            out.append({"id": p.name, "name": t.get("name", p.name), "client": t["tender"].get("client", ""),
                        "date": t["tender"].get("date", ""), "items": len(t.get("items", [])),
                        "files": nfiles, "open_q": openq, "built": built,
                        "stage": t.get("stage") or ("done" if built else "new"),
                        "updated": f.stat().st_mtime})
    out.sort(key=lambda x: -x["updated"])
    return jsonify(out)


@app.post("/api/tenders")
def create_tender():
    b = request.get_json(force=True)
    name = (b.get("name") or "").strip()
    if not name:
        return jsonify({"error": "اكتب اسم المناقصة"}), 400
    tid = f"{date.today():%Y-%m-%d}_{slugify(name)}"
    n, base = 2, tid
    while (DATA / tid).exists():
        tid, n = f"{base}_{n}", n + 1
    (DATA / tid / "files").mkdir(parents=True)
    hdr = {k: b.get(k, "") for k in HEADER_FIELDS}
    hdr["date"] = hdr.get("date") or f"{date.today():%d/%m/%Y}"
    cu, cuu = current_user()
    save_tender(tid, {"name": name, "tender": hdr, "settings": {"kerf_mm": 10, "edge_mm": 10},
                      "open_questions": [], "items": [], "created_by": (cuu or {}).get("name", cu),
                      "created_at": _dt.now().strftime("%Y-%m-%d %H:%M")})
    log_event(tid, "create", name)
    return jsonify({"id": tid})


@app.get("/api/tenders/<tid>")
def get_tender(tid):
    t = load_tender(tid)
    d = tdir(tid)
    t["files"] = _list_files(d / "files")
    t["outputs"] = sorted(f.name for f in (d / "out").iterdir()) if (d / "out").exists() else []
    t["id"] = tid
    return jsonify(t)


@app.put("/api/tenders/<tid>")
def put_tender(tid):
    b = request.get_json(force=True)
    t = load_tender(tid)
    for k in ("name", "tender", "settings", "open_questions", "items", "stage", "drawings"):
        if k in b:
            t[k] = b[k]
    name, u = current_user()
    t["updated_by"], t["updated_at"] = (u or {}).get("name", name), _dt.now().strftime("%Y-%m-%d %H:%M")
    save_tender(tid, t)
    log_event(tid, "save", f'{len(t.get("items", []))} items, stage {t.get("stage", "")}')
    return jsonify({"ok": True})


@app.delete("/api/tenders/<tid>")
@admin_only
def delete_tender(tid):
    shutil.rmtree(tdir(tid))
    return jsonify({"ok": True})


# ----------------------------------------------------------------- files
ARCHIVES = (".zip", ".rar", ".7z")


def _tools():
    """External extractors found on this PC (Windows first)."""
    import shutil as sh
    pf = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")]
    cands = [Path(b) / "7-Zip" / "7z.exe" for b in pf if b] + [Path(b) / "WinRAR" / "UnRAR.exe" for b in pf if b]
    found = [str(c) for c in cands if c.exists()]
    for n in ("7z", "7zz", "unrar", "bsdtar", "tar"):
        w = sh.which(n)
        if w:
            found.append(w)
    return found


def _unpack(arc: Path, dest: Path) -> str | None:
    """Extract arc into dest. Returns None on success, else the reason."""
    dest.mkdir(parents=True, exist_ok=True)
    ext = arc.suffix.lower()
    if ext == ".zip":
        with zipfile.ZipFile(arc) as z:
            for m in z.infolist():
                rel = Path(m.filename.replace("\\", "/"))
                if m.is_dir() or ".." in rel.parts or rel.is_absolute():
                    continue
                t = dest / rel
                t.parent.mkdir(parents=True, exist_ok=True)
                with z.open(m) as a, open(t, "wb") as b:
                    shutil.copyfileobj(a, b)
        return None
    if ext == ".rar":
        try:  # pip package, no program needed
            from unrar.cffi import rarfile
            rf = rarfile.RarFile(str(arc))
            for info in rf.infolist():
                rel = Path(info.filename.replace("\\", "/"))
                if info.is_dir() or ".." in rel.parts or rel.is_absolute():
                    continue
                t = dest / rel
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_bytes(rf.read(info))
            return None
        except ImportError:
            pass
        except Exception as e:  # damaged / password / RAR feature not supported -> try a program
            last = str(e)
    if ext == ".7z":
        try:
            import py7zr
            with py7zr.SevenZipFile(arc) as z:
                z.extractall(dest)
            return None
        except ImportError:
            pass
    for tool in _tools():
        n = Path(tool).name.lower()
        if n.startswith("7z"):
            cmd = [tool, "x", "-y", f"-o{dest}", str(arc)]
        elif n.startswith("unrar"):
            if ext != ".rar":
                continue
            cmd = [tool, "x", "-o+", "-y", str(arc), str(dest) + os.sep]
        else:  # bsdtar / Windows 10-11 tar.exe (libarchive reads rar, 7z, zip)
            cmd = [tool, "-xf", str(arc), "-C", str(dest)]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=600)
            if r.returncode == 0 and any(dest.rglob("*")):
                return None
        except Exception:
            continue
    return ("No program on this PC can open " + ext + " files. Install 7-Zip (7-zip.org) "
            "and upload again, or upload the files themselves / a ZIP.")


def _list_files(d: Path):
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())


@app.post("/api/tenders/<tid>/files")
def upload(tid):
    d = tdir(tid) / "files"
    saved, problems = [], []
    queue = []
    for f in request.files.getlist("files"):
        name = Path(f.filename).name
        if not name:
            continue
        f.save(d / name)
        saved.append(name)
        if name.lower().endswith(ARCHIVES):
            queue.append(d / name)
    depth = 0
    while queue and depth < 3:            # archives inside archives
        nxt = []
        for arc in queue:
            dest = arc.parent / arc.stem
            before = set(dest.rglob("*")) if dest.exists() else set()
            why = _unpack(arc, dest)
            if why:
                problems.append(f"{arc.name}: {why}")
                continue
            new = [p for p in dest.rglob("*") if p.is_file() and p not in before]
            saved += [p.relative_to(d).as_posix() for p in new]
            nxt += [p for p in new if p.suffix.lower() in ARCHIVES]
        queue, depth = nxt, depth + 1
    log_event(tid, "upload", ", ".join(saved[:10]) + (" …" if len(saved) > 10 else ""))
    return jsonify({"saved": saved, "problems": problems})


@app.get("/api/tenders/<tid>/files/<path:name>")
def get_file(tid, name):
    return send_from_directory(tdir(tid) / "files", name)


@app.get("/api/tenders/<tid>/out/<path:name>")
def get_out(tid, name):
    return send_from_directory(tdir(tid) / "out", Path(name).name, as_attachment=True)


@app.delete("/api/tenders/<tid>/files/<path:name>")
def delete_file(tid, name):
    base = (tdir(tid) / "files").resolve()
    target = (base / name).resolve()
    if base not in target.parents:
        return jsonify({"error": "bad path"}), 400
    if target.is_dir():
        shutil.rmtree(target)
    elif target.exists():
        target.unlink()
        sub = target.parent / target.stem            # extracted folder of an archive
        if target.suffix.lower() in ARCHIVES and sub.is_dir():
            shutil.rmtree(sub)
    log_event(tid, "delete file", name)
    return jsonify({"ok": True})


# ----------------------------------------------------------------- live weight preview
REQUIRED = {"PLATE": ["t_mm", "width_mm", "length_mm", "qty"], "SECTION": ["section", "length_mm", "qty"],
            "PIPE": ["nps", "schedule", "length_mm", "qty"], "CAP": ["nps", "schedule", "qty"],
            "ROUND_BAR": ["d_mm", "length_mm", "qty"], "FLAT_BAR": ["b_mm", "t_mm", "length_mm", "qty"],
            "BOUGHT": ["description", "qty"], "PROCESS": ["description"], "WELD": ["description"], "CONSUMABLE": ["description", "qty"]}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


@app.post("/api/preview")
def preview():
    out = []
    for it in request.get_json(force=True).get("items", []):
        prof = (it.get("profile") or "").upper()
        missing = [k for k in REQUIRED.get(prof, ["profile"]) if not str(it.get(k, "")).strip()]
        kg, err = None, None
        q, L = _num(it.get("qty")) or 0, (_num(it.get("length_mm")) or 0) / 1000
        try:
            if _num(it.get("unit_kg")) is not None:
                kg = _num(it["unit_kg"]) * q
            elif missing:
                pass
            elif prof == "PLATE":
                kg = ref.plate_kg(_num(it["length_mm"]), _num(it["width_mm"]), _num(it["t_mm"])) * q
            elif prof == "SECTION":
                kg = ref.section_kg_m(it["section"]) * L * q
            elif prof == "PIPE":
                kg = ref.pipe(it["nps"], it["schedule"]).kg_m * L * q
            elif prof == "ROUND_BAR":
                kg = ref.round_bar_kg_m(_num(it["d_mm"])) * L * q
            elif prof == "FLAT_BAR":
                kg = ref.flat_bar_kg_m(_num(it["b_mm"]), _num(it["t_mm"])) * L * q
        except Exception as e:  # unknown section / NPS ...
            err = str(e)
        out.append({"kg": round(kg, 2) if kg is not None else None, "missing": missing, "error": err})
    return jsonify({"items": out})


# ----------------------------------------------------------------- machine read tables
@app.post("/api/tenders/<tid>/extract")
def extract(tid):
    from tarradco.drawing import pdf_tables
    d = tdir(tid)
    out = d / "out"
    out.mkdir(exist_ok=True)
    result = []
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for pdf in sorted(p for p in (d / "files").rglob("*") if p.is_file() and p.suffix.lower() == ".pdf"):
        try:
            tables = pdf_tables(str(pdf))
        except Exception as e:  # scanned page without OCR, damaged file ...
            result.append({"file": pdf.relative_to(d / "files").as_posix(), "error": str(e)})
            continue
        for t in tables:
            ws = wb.create_sheet(f"{pdf.stem[:18]}_p{t['page']}_t{t['n']}"[:31])
            ws.append([f"{pdf.name} – page {t['page']} – {t['source']}"])
            for r in t["rows"]:
                ws.append(r)
            result.append({"file": pdf.relative_to(d / "files").as_posix(), "page": t["page"], "n": t["n"], "source": t["source"],
                           "rows": t["rows"][:60]})
    if not wb.sheetnames:
        wb.create_sheet("none").append(["No tables found"])
    wb.save(out / "tables.xlsx")
    return jsonify({"tables": result, "xlsx": "tables.xlsx"})


# ----------------------------------------------------------------- import parts (hybrid)
def _xlsx_items(fp) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(fp, data_only=True)
    ws = wb["Parts"] if "Parts" in wb.sheetnames else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hdr_i = next(i for i, r in enumerate(rows) if r and "profile" in [str(c).strip().lower() for c in r if c])
    hdr = [str(c).strip().lower() if c else "" for c in rows[hdr_i]]
    items = []
    for r in rows[hdr_i + 1:]:
        if not r or not any(r):
            continue
        it = {hdr[j]: r[j] for j in range(min(len(hdr), len(r))) if hdr[j] and r[j] not in (None, "")}
        if it.get("profile"):
            items.append(it)
    return items


def _xlsx_header_questions(fp):
    """Optional sheets in the Excel from Claude: 'Header' (field | value) and
    'Questions' (id | question_ar | default | answer)."""
    import openpyxl
    fp.seek(0)
    wb = openpyxl.load_workbook(fp, data_only=True)
    hdr, qs = {}, []
    if "Header" in wb.sheetnames:
        for r in wb["Header"].iter_rows(min_row=2, values_only=True):
            if r and r[0] in HEADER_FIELDS and r[1] not in (None, ""):
                hdr[r[0]] = str(r[1])
    if "Questions" in wb.sheetnames:
        for r in wb["Questions"].iter_rows(min_row=2, values_only=True):
            if r and r[0] and len(r) > 1 and r[1]:
                qs.append({"id": str(r[0]), "question_ar": str(r[1]),
                           "default": str(r[2] or "") if len(r) > 2 else "",
                           "answer": str(r[3] or "") if len(r) > 3 else ""})
    return hdr, qs


@app.post("/api/tenders/<tid>/import")
def import_parts(tid):
    f = request.files.get("file")
    mode = request.form.get("mode", "replace")
    if not f:
        return jsonify({"error": "اختار ملف"}), 400
    t = load_tender(tid)
    name = f.filename.lower()
    if name.endswith(".json"):
        p = json.load(f.stream)
        items = p.get("items", [])
        if p.get("tender"):
            # fill only the header fields the engineer left empty – never overwrite his entries
            t["tender"].update({k: v for k, v in p["tender"].items()
                                if v not in (None, "") and not str(t["tender"].get(k, "")).strip()})
        if p.get("open_questions"):
            t["open_questions"] = p["open_questions"]
        if p.get("settings"):
            t["settings"].update(p["settings"])
    elif name.endswith((".xlsx", ".xlsm")):
        data = io.BytesIO(f.read())
        items = _xlsx_items(data)
        hdr, qs = _xlsx_header_questions(data)
        t["tender"].update({k: v for k, v in hdr.items() if not str(t["tender"].get(k, "")).strip()})
        if qs:
            t["open_questions"] = qs
    else:
        return jsonify({"error": "الملف لازم يكون JSON أو Excel"}), 400
    items = [{k: v for k, v in it.items()} for it in items]
    t["items"] = (t.get("items", []) if mode == "append" else []) + items
    save_tender(tid, t)
    log_event(tid, "import", f"{f.filename} – {len(items)} items ({mode})")
    return jsonify({"imported": len(items)})


@app.get("/api/parts_template.xlsx")
def parts_template():
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Parts"
    ws.append(ITEM_FIELDS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E78")
    ws.append(["1", "PLATE", "Base plate", "S275JR", 12, 400, 800, 4, "", "", "", "", "", "", "", "LASER", "Sheet 1 / Det A", "clear", ""])
    ws.append(["2", "SECTION", "Main beam", "S275JR", "", "", 3200, 4, "IPE 200", "", "", "", "", "", "", "", "Sheet 1", "clear", ""])
    ws.append(["3", "PIPE", "Nozzle neck", "A106 Gr.B", "", "", 250, 6, "", "3", "40", "", "", "", "", "", "Sheet 2", "clear", ""])
    ws.append(["4", "CAP", "End cap", "P265GH", "", "", "", 8, "", "3", "160", "", "", "", "", "", "Sheet 2", "clear", ""])
    ws.append(["5", "ROUND_BAR", "Handle", "S275JR", "", "", 600, 2, "", "", "", 16, "", "", "", "", "Sheet 3", "clear", ""])
    ws.append(["6", "BOUGHT", "Flange 3\" PN16 WN", "A105", "", "", "", 6, "", "", "", "", "", 3.6, "pcs", "", "Sheet 2", "clear", ""])
    ws2 = wb.create_sheet("How to fill")
    for line in [
        "One row per drawing item. profile: PLATE, SECTION, PIPE, CAP, ROUND_BAR, FLAT_BAR, BOUGHT, CONSUMABLE, PROCESS.",
        "PLATE: t_mm, width_mm, length_mm (flat / developed size), qty, cut_method LASER / PLASMA / OXY.",
        "SECTION: section exactly as the form reference (e.g. IPE 200, UPN 200, L 100X100X10), length_mm, qty.",
        "PIPE: nps (e.g. 3), schedule (40, 80, STD, XS ...), length_mm, qty.  CAP: nps, schedule, qty -> bought as PLATE sheets (caps rule).",
        "ROUND_BAR: d_mm, length_mm.  FLAT_BAR: b_mm, t_mm, length_mm.  BOUGHT: unit_kg and unit required.  CONSUMABLE (bolts, gaskets, electrodes): description + qty – highlighted, no weight/price.",
        "status: clear / unclear / estimate.  Anything not 'clear' blocks the BOM (STOP & ASK).",
    ]:
        ws2.append([line])
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return send_file(bio, download_name="TARRADCO_Parts_Template.xlsx", as_attachment=True)


# ----------------------------------------------------------------- package for Claude
@app.get("/api/tenders/<tid>/package")
def package(tid):
    d = tdir(tid)
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(d / "tender.json", "tender.json")
        fd = d / "files"
        for f in sorted(fd.rglob("*")):
            if not f.is_file():
                continue
            if f.suffix.lower() in ARCHIVES and (f.parent / f.stem).is_dir():
                continue  # already extracted next to it – don't send twice
            z.write(f, "files/" + f.relative_to(fd).as_posix())
        if (d / "out" / "tables.xlsx").exists():
            z.write(d / "out" / "tables.xlsx", "tables.xlsx")
        z.writestr("READ_ME_FOR_CLAUDE.txt",
                   "TARRADCO tender package. Read every file, follow the project rules, ask the open questions in Arabic,\n"
                   "and return the parts as parts.json (schema: tender, settings, open_questions, items) for import.\n"
                   "For an AutoCAD drawing request return drawing.json (schemas/drawing.schema.json); never guess a dimension.\n")
    bio.seek(0)
    return send_file(bio, download_name=f"{tid}_for_Claude.zip", as_attachment=True)


# ----------------------------------------------------------------- draw in AutoCAD
@app.get("/api/cad/ref")
def cad_ref():
    return jsonify({"part_types": cad.PART_TYPES, "issues": cad.ISSUES, "signature": cad.SIGNATURE})


@app.post("/api/tenders/<tid>/drawings/<int:idx>/build")
def build_drawing(tid, idx):
    """Drawing request -> DXF + LSP + SVG preview in out/. STOP & ASK if anything required is missing."""
    t = load_tender(tid)
    drawings = t.get("drawings") or []
    if not 0 <= idx < len(drawings):
        abort(404)
    try:
        res = cad.make_all(drawings[idx], tdir(tid) / "out")
    except cad.StopAndAsk as e:
        return jsonify({"stop": True, "problems": e.problems}), 409
    except Exception as e:  # never hide an error behind a drawing
        return jsonify({"stop": True, "problems": [f"{type(e).__name__}: {e}"]}), 409
    return jsonify(res)


@app.post("/api/tenders/<tid>/drawings/import")
def import_drawings(tid):
    """drawing.json from the Claude chat (hybrid). One request or {"drawings": [...]}."""
    f = request.files.get("file")
    if not f or not f.filename.lower().endswith(".json"):
        return jsonify({"error": "الملف لازم يكون drawing.json"}), 400
    try:
        p = json.load(f.stream)
    except ValueError:
        return jsonify({"error": "الملف مش JSON سليم"}), 400
    new = p.get("drawings") if isinstance(p, dict) and "drawings" in p else (p if isinstance(p, list) else [p])
    new = [d for d in new if isinstance(d, dict) and d.get("part_type")]
    if not new:
        return jsonify({"error": "مفيش رسومات في الملف (part_type ناقص)"}), 400
    t = load_tender(tid)
    t["drawings"] = (t.get("drawings") or []) + new
    save_tender(tid, t)
    return jsonify({"imported": len(new)})


# ----------------------------------------------------------------- build
@app.post("/api/tenders/<tid>/build")
def build(tid):
    t = load_tender(tid)
    parts = to_parts(t)
    try:
        bom.gate(parts)
    except bom.StopAndAsk as e:
        return jsonify({"stop": True, "problems": str(e).split("\n- ")[1:]}), 409
    try:
        rows = bom.build_rows(parts)
    except bom.StopAndAsk as e:
        return jsonify({"stop": True, "problems": [str(e)]}), 409
    except Exception as e:  # size not in the reference tables etc. -> must be asked, never guessed
        return jsonify({"stop": True, "problems": [f"{type(e).__name__}: {e}"]}), 409
    out = tdir(tid) / "out"
    out.mkdir(exist_ok=True)
    form = out / "BOM_TARRADCO_Form.xlsx"
    report = bomform.fill_form(parts, rows, form)
    check = None
    try:
        check = bomform.excel_check(form, report["total_row"], report["grand_total_row"])
    except Exception:
        check = None
    (out / "bom.json").write_text(json.dumps({"rows": rows, "report": report}, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    total = round(sum(r.get("total_kg", 0) for r in rows), 1)
    log_event(tid, "build BOM", f"{total} kg, {len(rows)} lines")
    return jsonify({"rows": rows, "report": report, "excel_check": check, "total_kg": total,
                    "file": form.name})


if __name__ == "__main__":
    port = 8000
    print(f"\n  TARRADCO BOM is running.\n  On this PC:      http://127.0.0.1:{port}\n  From other PCs:  http://{lan_ip()}:{port}\n")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
