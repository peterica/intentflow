# IntentFlow – Task Flow Overview

## 🌟 목적

IntentFlow 프로젝트의 전체 기능(Task)과 의존성을 정의하는 구조 문서입니다.
모든 week_plan은 이 문서를 기준으로 작성됩니다.

---

## 🔩 Core Pipeline Tasks

| ID | 이름               | 설명                     | 상태 | 의존성   |
| -- | ---------------- | ---------------------- | -- | ----- |
| A1 | HealthCheck API  | `/health` 구현           | ✅  | -     |
| A2 | Config Setup     | .env/config 관리         | ✅  | -     |
| B1 | STT Infer        | 오디오 → 텍스트              | ✅  | A2    |
| B2 | Embedding        | 텍스트 → 벡터               | ✅  | B1    |
| B3 | Vector Search    | 벡터 → Intent 후보         | ✅  | B2    |
| B4 | Template Render  | reply_template 렌더링     | ✅  | B3    |
| B5 | TTS Synthesize   | 텍스트 → 오디오              | ✅  | B4    |
| B6 | Orchestrate API  | `/voice/infer` 전체 조합   | ✅  | B1~B5 |
| C1 | LLM Fallback     | 미매칭 시 백업 추론            | ✅  | B3    |
| C2 | Parameter Tuning | INTENT_THRESH, TOPK 실험 | ✅  | C1    |
| D1 | Intent Define    | YAML 규격, 발리데이터         | ✅  | B3    |
| D2 | Intent Test      | 발화 매칭 회귀테스트            | ✅  | D1    |
| E1 | Monitoring Setup | 메트릭 수집 및 대시보드         | ✅  | B6    |
| E2 | Logging System   | 구조화된 로깅 및 추적          | ✅  | E1    |
| F1 | Intent Library   | 실제 Intent 20+ 구축       | ✅  | D1    |
| F2 | Production Ready | 프로덕션 배포 준비            | ✅  | E2, F1|
| G1 | Docker Setup     | Docker 환경 구성 및 컨테이너화 | ✅  | F2    |
| G2 | Web Test Page    | 웹 기반 테스트 인터페이스      | ⏳  | G1    |

---

## ⚙️ Week Plan 생성 규칙

각 `week_plan_xx.md`는 다음 필드를 포함해야 합니다.

```yaml
week: 01
theme: "해피패스 완성"
objectives:
  - "STT→TTS 전체 파이프라인 완성"
  - "기본 `/voice/infer` 응답 성공"
tasks:
  - id: A1
    desc: HealthCheck API 구현
    owner: claude
    deliverables:
      - src/api/health.py
      - test_health.sh
    dod: |
      /health 호출 시 {"ok": true} 반환
      200 OK 상태코드
  - id: B1
    desc: STT 모듈 구현 (Whisper)
    owner: claude
    depends_on: [A2]
    dod: |
      base64 WAV 입력 → 정확한 텍스트 변환
schedule:
  start: 2025-10-27
  end: 2025-10-31
review:
  metrics:
    - "p95 < 1500ms"
    - "정확도 ≥ 0.85"
```

---

## 🧬 Task 상태 정의

| 상태 | 의미                 |
| -- | ------------------ |
| ⏳  | 예정 (Not started)   |
| 🔄 | 진행 중 (In progress) |
| ✅  | 완료 (Done)          |
| ⚠️ | 이슈 발생 (Blocked)    |

---

## 🧪 주간 보고용 요약 예시

| 주차      | 주제        | 완료 Task | 누적 진행률 |
| ------- | --------- | ------- | ------ |
| Week 01 | 해피패스 완성   | A1~B6   | 65%    |
| Week 02 | 백업/튜닝     | C1~C2   | 80%    |
| Week 03 | 모니터링      | B6 확장   | 90%    |
| Week 04 | Intent 설계 | D1~D2   | 100%   |

---

## 🧠 품질 기준

* `/voice/infer` p95 ≤ 1500ms
* Intent 매칭 정확도 ≥ 85%
* LLM 폴백률 ≤ 30%
* `/health` uptime ≥ 99.9%

---

## 📌 변경이력

| 날짜         | 변경자          | 내용              |
| ---------- | ------------ | --------------- |
| 2025-10-25 | orchestrator | 초기 Task Flow 작성 |
| 2025-10-25 | claude       | A2 (Config Setup) 완료 처리 |
| 2025-10-26 | claude       | B3 (Vector Search) 구현 완료, 테스트 대기 |
| 2025-10-26 | claude       | B5 (TTS Synthesize) 구현 완료 (gTTS 기반) |
| 2025-10-26 | claude       | B2 (Embedding) 구현 완료 (sentence-transformers 기반) |
| 2025-10-26 | claude       | B3 (Vector Search) 완료 처리, PR #2 병합 |
| 2025-10-26 | claude       | B2 (Embedding) 완료 처리, PR #4 병합 |
| 2025-10-26 | claude       | B1 (STT Infer) 완료 처리 (Whisper 기반) |
| 2025-10-26 | claude       | B4 (Template Render) 완료 처리 (97% 커버리지) |
| 2025-10-26 | claude       | B6 (Orchestrate API) 완료 - Week 01 Happy Path 완성 |
| 2025-10-26 | claude       | C1 (LLM Fallback) 완료 - OpenAI 통합 및 폴백 핸들러 구현 |
| 2025-10-26 | claude       | C2 (Parameter Tuning) 완료 - 그리드 서치 및 최적 파라미터 도출 |
| 2025-10-26 | claude       | D1 (Intent Define) 완료 - YAML 스키마 및 검증기 구현 |
| 2025-10-26 | claude       | D2 (Intent Test) 완료 - 회귀 및 통합 테스트 구현 |
| 2025-10-26 | claude       | E1 (Monitoring Setup) 완료 - Prometheus 메트릭, Grafana 대시보드, Alert 규칙, PR #7 병합 |
| 2025-10-26 | claude       | E2 (Logging System) 완료 - 구조화된 로깅, 분산 추적, 95% 커버리지, PR #6 병합 |
| 2025-10-26 | claude       | F1 (Intent Library) 완료 - 25개 Intent (7 카테고리, 127 발화), PR #8 병합 |
| 2025-10-26 | claude       | F2 (Production Ready) 완료 - 프로덕션 체크리스트, 배포 가이드, 운영 런북, 보안 평가, PR #8 병합 |
| 2025-10-26 | claude       | 🎉 IntentFlow 프로젝트 완료 - 16/16 작업 100% 달성, 프로덕션 준비 완료 |
| 2025-10-26 | claude       | G1 (Docker Setup) 추가 - Docker 환경 구성 및 컨테이너화 작업 시작 |
| 2025-10-26 | claude       | G2 (Web Test Page) 추가 - 웹 기반 테스트 인터페이스 구현 예정 |
