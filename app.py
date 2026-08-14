import os, time, hmac, base64, hashlib, json, re, secrets, html
from pathlib import Path
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse, Response

PASSWORD = os.environ.get("PASSWORD", "")
WORKER_TOKEN = os.environ.get("WORKER_TOKEN", "")
SECRET = os.environ.get("SECRET_KEY") or hashlib.sha256((PASSWORD + "|" + WORKER_TOKEN).encode()).hexdigest()

QUEUE = Path("/tmp/printqueue")
QUEUE.mkdir(parents=True, exist_ok=True)
ALLOWED = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_BYTES = 40 * 1024 * 1024
JOB_RE = re.compile(r"^[0-9]+_[a-f0-9]+$")

app = FastAPI()
_fails = {}


# ---------- auth helpers ----------
def _sign(msg): return hmac.new(SECRET.encode(), msg.encode(), hashlib.sha256).hexdigest()

def make_cookie():
    msg = str(int(time.time()))
    return base64.urlsafe_b64encode(f"{msg}.{_sign(msg)}".encode()).decode()

def valid_cookie(c):
    try:
        raw = base64.urlsafe_b64decode(c.encode()).decode()
        msg, sig = raw.rsplit(".", 1)
        return hmac.compare_digest(sig, _sign(msg)) and (time.time() - int(msg) < 30 * 86400)
    except Exception:
        return False

def authed(request): return valid_cookie(request.cookies.get("auth", ""))

def client_ip(request):
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "?"

def blocked(a):
    n, t = _fails.get(a, (0, 0))
    return n >= 6 and (time.time() - t) < 300

def note_fail(a):
    n, t = _fails.get(a, (0, 0))
    if time.time() - t > 300:
        n = 0
    _fails[a] = (n + 1, time.time())

def worker_ok(token):
    return bool(WORKER_TOKEN) and hmac.compare_digest(token or "", WORKER_TOKEN)


# ---------- pages ----------
CSS = ("body{font-family:system-ui,sans-serif;max-width:480px;margin:0 auto;padding:24px;"
       "background:#0f172a;color:#e2e8f0}input,button{font-size:18px;padding:12px;width:100%;"
       "box-sizing:border-box;margin:8px 0;border-radius:10px;border:1px solid #334155;"
       "background:#1e293b;color:#e2e8f0}button{background:#2563eb;border:none;font-weight:700}"
       "h1{font-size:22px}.hint{color:#94a3b8;font-size:14px}.ok{color:#22c55e}.err{color:#f87171}"
       "label{font-size:15px;display:block;margin-top:8px}.row{display:flex;align-items:center;gap:8px}"
       ".row input{width:auto;margin:0}a{color:#93c5fd}")

def page(body, status=200):
    return HTMLResponse(
        "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>집 프린터</title><style>{CSS}</style>{body}", status_code=status)

def esc(s): return html.escape(s or "")

def qcount(): return len(list(QUEUE.glob("*.json")))

LOGIN = ("<h1>🖨️ 집 프린터</h1><form method=post action=/login>"
         "<input type=password name=pw placeholder=비밀번호 autofocus><button>들어가기</button></form>")

def upload_page(msg=""):
    return (f"<h1>🖨️ 파일 인쇄</h1>{msg}"
            "<form method=post action=/print enctype=multipart/form-data>"
            "<input type=file name=file accept='.pdf,.jpg,.jpeg,.png' required>"
            "<label>매수</label><input type=number name=copies value=1 min=1 max=20>"
            "<label class=row><input type=checkbox name=mono> 흑백으로 인쇄</label>"
            "<button>인쇄 보내기</button></form>"
            "<p class=hint>PDF · 사진(JPG/PNG)만 됩니다. 한글/워드는 PDF로 저장해서 올려주세요.</p>"
            f"<p class=hint>대기 중 인쇄: {qcount()}건 · <a href='/logout'>로그아웃</a></p>")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    if not authed(request):
        return page(LOGIN)
    return page(upload_page())

@app.post("/login")
def login(request: Request, pw: str = Form("")):
    a = client_ip(request)
    if blocked(a):
        return page("<h1 class=err>잠시 후 다시</h1><p>로그인 시도가 많아요. 5분 뒤 다시 시도하세요.</p>", 429)
    if PASSWORD and hmac.compare_digest(pw, PASSWORD):
        r = RedirectResponse("/", status_code=303)
        r.set_cookie("auth", make_cookie(), max_age=30 * 86400, httponly=True, samesite="lax", secure=True)
        return r
    note_fail(a)
    return page("<h1 class=err>비밀번호 틀림</h1><a href='/'>다시</a>", 401)

@app.get("/logout")
def logout():
    r = RedirectResponse("/", status_code=303)
    r.delete_cookie("auth")
    return r

@app.post("/print", response_class=HTMLResponse)
async def do_print(request: Request, file: UploadFile = File(...), copies: str = Form("1"), mono: str = Form(None)):
    if not authed(request):
        return RedirectResponse("/", status_code=303)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED:
        return page(upload_page(f"<p class=err>{esc(ext) or '이'} 형식은 안 돼요. PDF나 사진으로 올려주세요.</p>"))
    data = await file.read()
    if len(data) > MAX_BYTES:
        return page(upload_page("<p class=err>파일이 너무 커요 (40MB 이하).</p>"))
    c = copies if copies.isdigit() and 1 <= int(copies) <= 20 else "1"
    job = f"{int(time.time())}_{secrets.token_hex(4)}"
    (QUEUE / f"{job}.data").write_bytes(data)
    meta = {"job": job, "filename": file.filename, "ext": ext, "copies": c, "mono": bool(mono)}
    (QUEUE / f"{job}.json").write_text(json.dumps(meta))
    return page(upload_page(f"<p class=ok>✅ 보냈어요: {esc(file.filename)} ({c}장). 집 프린터에서 곧 나와요.</p>"))


# ---------- worker API (phone polls these) ----------
@app.get("/api/next")
def api_next(token: str = ""):
    if not worker_ok(token):
        raise HTTPException(403)
    metas = sorted(QUEUE.glob("*.json"))
    if not metas:
        return {"job": None}
    return json.loads(metas[0].read_text())

@app.get("/api/file/{job}")
def api_file(job: str, token: str = ""):
    if not worker_ok(token):
        raise HTTPException(403)
    if not JOB_RE.match(job):
        raise HTTPException(400)
    p = QUEUE / f"{job}.data"
    if not p.exists():
        raise HTTPException(404)
    return Response(p.read_bytes(), media_type="application/octet-stream")

@app.post("/api/done/{job}")
def api_done(job: str, token: str = ""):
    if not worker_ok(token):
        raise HTTPException(403)
    if not JOB_RE.match(job):
        raise HTTPException(400)
    for suf in (".json", ".data"):
        p = QUEUE / f"{job}{suf}"
        if p.exists():
            p.unlink()
    return {"ok": True}


# ---------- worker script download ----------
WORKER_CODE = r'''import os, time, json, tempfile, subprocess, urllib.request, urllib.parse
from pathlib import Path

URL = Path(os.path.expanduser("~/.worker_url")).read_text().strip().rstrip("/")
TOKEN = Path(os.path.expanduser("~/.worker_token")).read_text().strip()
PRINTER = os.environ.get("PRINTER", "home")
Q = urllib.parse.quote(TOKEN)
attempts = {}

def get(path):
    with urllib.request.urlopen(urllib.request.Request(URL + path), timeout=30) as r:
        return r.read()

def post(path):
    with urllib.request.urlopen(urllib.request.Request(URL + path, method="POST"), timeout=30) as r:
        return r.read()

print("worker started. polling:", URL)
while True:
    try:
        j = json.loads(get("/api/next?token=" + Q))
        job = j.get("job")
        if not job:
            time.sleep(8); continue
        ext = j.get("ext", ""); copies = str(j.get("copies", "1")); mono = j.get("mono")
        blob = get("/api/file/%s?token=%s" % (job, Q))
        tmp = os.path.join(tempfile.gettempdir(), "job_%s%s" % (job, ext))
        with open(tmp, "wb") as f:
            f.write(blob)
        cmd = ["lp", "-d", PRINTER, "-n", copies]
        if mono:
            cmd += ["-o", "print-color-mode=monochrome"]
        cmd.append(tmp)
        r = subprocess.run(cmd, capture_output=True, text=True)
        ok = r.returncode == 0
        print("job", job, "->", "OK" if ok else "FAIL", (r.stdout + r.stderr).strip())
        try:
            os.remove(tmp)
        except Exception:
            pass
        n = attempts.get(job, 0) + 1
        attempts[job] = n
        if ok or n >= 3:
            post("/api/done/%s?token=%s" % (job, Q))
            attempts.pop(job, None)
        else:
            time.sleep(4)
    except Exception as e:
        print("error:", e)
        time.sleep(8)
'''

@app.get("/worker.py", response_class=PlainTextResponse)
def worker_py():
    return WORKER_CODE
