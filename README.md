---
title: Home Print
emoji: 🖨️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# Home Print

집 프린터로 원격 인쇄하는 작은 웹앱.

- 웹페이지: 비밀번호 로그인 후 파일(PDF/이미지) 업로드 → 대기줄에 저장
- 집에 있는 옛날 폰(worker)이 주기적으로 물어봐서, 새 파일이 있으면 받아서 프린터로 인쇄

## 필요한 Secret (Space Settings → Variables and secrets)

- `PASSWORD` : 웹페이지 로그인 비밀번호
- `WORKER_TOKEN` : 폰 worker 인증용 긴 랜덤 문자열 (웹 UI와 무관, 폰에만 넣음)

폰 worker 스크립트는 `https://<이-스페이스-주소>/worker.py` 에서 받을 수 있음.
