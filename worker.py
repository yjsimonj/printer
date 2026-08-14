"""집 프린터 worker — 옛날 폰에서 계속 돌면서 새 인쇄건을 받아 프린터로 보냄.

준비:
  echo 'https://yjsimonj-printer.hf.space/' > ~/.worker_url
  echo '웹로그인비밀번호' > ~/.worker_pass
실행:
  python3 worker.py
"""
import os, time, json, subprocess
from pathlib import Path
from gradio_client import Client

URL = Path(os.path.expanduser("~/.worker_url")).read_text().strip()
PASSWORD = Path(os.path.expanduser("~/.worker_pass")).read_text().strip()
PRINTER = os.environ.get("PRINTER", "home")

client = Client(URL, auth=("home", PASSWORD), verbose=False)
print("worker started. polling:", URL)

while True:
    try:
        meta_str, filepath = client.predict(api_name="/worker_next")
        if not meta_str:
            time.sleep(8)
            continue
        meta = json.loads(meta_str)
        job = meta["job"]
        copies = str(meta.get("copies", "1"))
        mono = meta.get("mono")
        cmd = ["lp", "-d", PRINTER, "-n", copies]
        if mono:
            cmd += ["-o", "print-color-mode=monochrome"]
        cmd.append(filepath)
        r = subprocess.run(cmd, capture_output=True, text=True)
        print("job", job, "->", "OK" if r.returncode == 0 else "FAIL", (r.stdout + r.stderr).strip())
        client.predict(job, api_name="/worker_done")
    except Exception as e:
        print("error:", e)
        time.sleep(8)
