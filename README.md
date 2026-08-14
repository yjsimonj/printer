---
title: Home Print
emoji: 🖨️
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 6.24.0
app_file: app.py
pinned: false
---

# Home Print

집 프린터로 원격 인쇄하는 작은 웹앱 (Gradio + FastAPI).

- 웹페이지: 비밀번호 로그인(Gradio auth) 후 파일(PDF/이미지) 업로드 → 대기줄에 저장
- 집에 있는 옛날 폰(worker)이 `/api/next`를 주기적으로 물어봐서, 새 파일이 있으면 받아서 프린터로 인쇄

## 필요한 Secret (Space Settings → Variables and secrets)

- `PASSWORD` : 웹페이지 로그인 비밀번호 (아이디 칸은 아무거나, 비번만 확인)
- `WORKER_TOKEN` : 폰 worker 인증용 긴 랜덤 문자열 (웹 UI와 무관, 폰에만 넣음)

폰 worker 스크립트는 `https://<이-스페이스-주소>/worker.py` 에서 받을 수 있음.

Hardware: **CPU basic (free)** 로 실행. Docker/ZeroGPU 아님.
