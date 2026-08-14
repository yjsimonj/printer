import os, time, hmac, json, re, secrets, shutil
from pathlib import Path
import gradio as gr

PASSWORD = os.environ.get("PASSWORD", "")
QUEUE = Path("/tmp/printqueue")
QUEUE.mkdir(parents=True, exist_ok=True)
ALLOWED = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_BYTES = 40 * 1024 * 1024
JOB_RE = re.compile(r"^[0-9]+_[a-f0-9]+$")


# ---------- human upload ----------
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


# ---------- worker API (called by the home phone via gradio_client) ----------
def worker_next():
    metas = sorted(QUEUE.glob("*.json"))
    if not metas:
        return "", None
    meta = json.loads(metas[0].read_text())
    src = QUEUE / f"{meta['job']}.data"
    if not src.exists():
        metas[0].unlink(missing_ok=True)
        return "", None
    out = f"/tmp/out_{meta['job']}{meta['ext']}"
    shutil.copy(src, out)
    return json.dumps(meta), out


def worker_done(job):
    if not JOB_RE.match(job or ""):
        return "bad"
    for suf in (".json", ".data"):
        p = QUEUE / f"{job}{suf}"
        if p.exists():
            p.unlink()
    return "ok"


with gr.Blocks(title="집 프린터") as demo:
    gr.Markdown("# 🖨️ 집 프린터\nPDF · 사진(JPG/PNG)을 올리고 인쇄하세요.\n\n한글/워드 파일은 **PDF로 저장해서** 올려주세요.")
    file_in = gr.File(label="파일 선택", file_types=[".pdf", ".jpg", ".jpeg", ".png"], type="filepath")
    with gr.Row():
        copies_in = gr.Number(label="매수", value=1, precision=0, minimum=1, maximum=20)
        mono_in = gr.Checkbox(label="흑백으로 인쇄", value=False)
    btn = gr.Button("인쇄 보내기", variant="primary")
    out = gr.Markdown()
    btn.click(submit, [file_in, copies_in, mono_in], out)

    # hidden endpoints for the phone worker (not shown to humans)
    wn_meta = gr.Textbox(visible=False)
    wn_file = gr.File(visible=False)
    wn_btn = gr.Button(visible=False)
    wn_btn.click(worker_next, [], [wn_meta, wn_file], api_name="worker_next")

    wd_in = gr.Textbox(visible=False)
    wd_out = gr.Textbox(visible=False)
    wd_btn = gr.Button(visible=False)
    wd_btn.click(worker_done, [wd_in], [wd_out], api_name="worker_done")


def check_auth(username, password):
    return bool(PASSWORD) and hmac.compare_digest(password or "", PASSWORD)


if __name__ == "__main__":
    demo.launch(auth=check_auth)
