import os, time, hmac, json, re, secrets
from pathlib import Path
import gradio as gr
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, Response

PASSWORD = os.environ.get("PASSWORD", "")
WORKER_TOKEN = os.environ.get("WORKER_TOKEN", "")
QUEUE = Path("/tmp/printqueue")
QUEUE.mkdir(parents=True, exist_ok=True)
ALLOWED = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_BYTES = 40 * 1024 * 1024
JOB_RE = re.compile(r"^[0-9]+_[a-f0-9]+$")

app = FastAPI()


# ---------- worker API (the home phone polls these) ----------
def worker_ok(token):
    return bool(WORKER_TOKEN) and hmac.compare_digest(token or "", WORKER_TOKEN)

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


# ---------- worker script download (phone fetches this) ----------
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


# ---------- Gradio UI (password-gated) ----------
def submit(path, copies, mono):
    if not path:
        return "❌ 파일을 선택하세요."
    ext = os.path.splitext(path)[1].lower()
    if ext not in ALLOWED:
        return f"❌ {ext or '이'} 형식은 안 돼요. PDF·사진(JPG/PNG)만 됩니다."
    data = Path(path).read_bytes()
    if len(data) > MAX_BYTES:
        return "❌ 파일이 너무 커요 (40MB 이하)."
    try:
        c = int(copies)
    except Exception:
        c = 1
    c = str(c) if 1 <= c <= 20 else "1"
    job = f"{int(time.time())}_{secrets.token_hex(4)}"
    (QUEUE / f"{job}.data").write_bytes(data)
    (QUEUE / f"{job}.json").write_text(json.dumps(
        {"job": job, "filename": os.path.basename(path), "ext": ext, "copies": c, "mono": bool(mono)}))
    return f"✅ 보냈어요: {os.path.basename(path)} ({c}장). 집 프린터에서 곧 나와요."


with gr.Blocks(title="집 프린터") as demo:
    gr.Markdown("# 🖨️ 집 프린터\nPDF · 사진(JPG/PNG)을 올리고 인쇄하세요.\n\n한글/워드 파일은 **PDF로 저장해서** 올려주세요.")
    file_in = gr.File(label="파일 선택", file_types=[".pdf", ".jpg", ".jpeg", ".png"], type="filepath")
    with gr.Row():
        copies_in = gr.Number(label="매수", value=1, precision=0, minimum=1, maximum=20)
        mono_in = gr.Checkbox(label="흑백으로 인쇄", value=False)
    btn = gr.Button("인쇄 보내기", variant="primary")
    out = gr.Markdown()
    btn.click(submit, [file_in, copies_in, mono_in], out)


def check_auth(username, password):
    return bool(PASSWORD) and hmac.compare_digest(password or "", PASSWORD)


app = gr.mount_gradio_app(app, demo, path="/", auth=check_auth)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 7860)))
