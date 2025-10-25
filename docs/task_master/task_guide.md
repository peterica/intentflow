# Task Guide – 수행 및 관리 가이드

## 🎯 목적
이 문서는 IntentFlow의 모든 Task 수행자가 따라야 할 표준 절차와 규칙을 정의합니다.  
(참조 문서: `ARCHITECTURE.md`, `API_SPEC.md`, `TUNING_GUIDE.md`, `INTENT_DESIGN.md`, `task_flow.md`)

---

## 1️⃣ Task 수행 원칙

| 항목 | 원칙 |
|------|------|
| **1. 구조 기반 수행** | 모든 작업은 `task_flow.md`의 ID(A1~D2)에 기반해야 함 |
| **2. 독립 테스트 가능** | 각 Task는 단일 테스트 케이스로 검증 가능해야 함 |
| **3. 결과 중심 기술** | Task 정의는 ‘행동 + 결과’ 형식으로 작성 (예: “STT 모듈 구현 및 정확도 85% 이상 달성”) |
| **4. DOD(Definition of Done)** | 완료 기준은 항상 문서화 및 테스트 통과로 명확히 표현 |
| **5. 재현성 보장** | 모든 환경 변수(`.env.sample`)와 의존 패키지를 명시 |

---

## 2️⃣ Task 종류별 수행 가이드

### 🧩 Core Pipeline
| Task | 수행 가이드 | 참고 문서 |
|------|-------------|------------|
| **A1 /health** | 단일 GET API, 응답 `{ok:true}` 확인 | [`API_SPEC.md`](../API_SPEC.md) |
| **A2 Config Setup** | `.env`, `config.yaml` 생성, 키/토큰은 로컬 전용 | - |
| **B1 STT Infer** | Whisper 모델로 음성→텍스트 변환. `WHISPER_MODEL`, `STT_COMPUTE` 변수 확인 | [`TUNING_GUIDE.md`](../TUNING_GUIDE.md) |
| **B2 Embedding** | 입력 텍스트 임베딩 처리. Nan, 빈문자 처리 포함 | [`ARCHITECTURE.md`](../ARCHITECTURE.md) |
| **B3 Vector Search** | `INTENT_TOPK`, `INTENT_THRESH` 기반 검색 | [`TUNING_GUIDE.md`](../TUNING_GUIDE.md) |
| **B4 Template Render** | `reply_template` 변수 치환 (`{{now_hm}}`, `{{now_date}}`) | [`INTENT_DESIGN.md`](../INTENT_DESIGN.md) |
| **B5 TTS Synthesize** | 텍스트→오디오 변환, 클리핑 방지 및 base64 인코딩 | [`API_SPEC.md`](../API_SPEC.md) |
| **B6 Orchestrate API** | `/voice/infer` 통합, end-to-end 호출 검증 | [`ARCHITECTURE.md`](../ARCHITECTURE.md) |

### 🧠 Advanced / Tuning
| Task | 수행 가이드 | 참고 문서 |
|------|-------------|------------|
| **C1 LLM Fallback** | 스코어 < `INTENT_THRESH` 시 백업 추론. 톤 가이드 일관성 유지 | [`TUNING_GUIDE.md`](../TUNING_GUIDE.md) |
| **C2 Parameter Tuning** | 임계값, TopK 실험 후 매트릭스 작성 (`accuracy`, `coverage`, `p95`) | [`TUNING_GUIDE.md`](../TUNING_GUIDE.md) |

### 🧩 Intent / Design
| Task | 수행 가이드 | 참고 문서 |
|------|-------------|------------|
| **D1 Intent Define** | YAML 정의(`utterances`, `reply_template`, `action`) 작성 | [`INTENT_DESIGN.md`](../INTENT_DESIGN.md) |
| **D2 Intent Test** | 샘플 발화 5개 이상 테스트. 회귀 테스트 자동화 | [`INTENT_DESIGN.md`](../INTENT_DESIGN.md) |

---

## 3️⃣ 수행 단계

1. **Task 선정:**  
   `task_flow.md`에서 미완료(⏳/🔄) 상태 Task 선택  
2. **Week Plan 반영:**  
   해당 Task를 `week_plan_xx.md`에 추가  
3. **환경 구성:**  
   `.env`와 config 설정 (A2 참고)  
4. **구현 및 테스트:**  
   - 코드 작성  
   - 단일 실행으로 결과 확인  
   - 로컬 로그 기록  
5. **완료 판정:**  
   `dod` 충족 여부 + `/voice/infer` 테스트 통과  
6. **상태 업데이트:**  
   Task 상태 → ✅  
   로그 (`logs/task_log.md`)에 결과 기록  

---

## 4️⃣ 보고 규칙

| 구분 | 파일 | 내용 |
|------|------|------|
| 주간계획 | `/docs/task_master/week_plan_xx.md` | 목표, 일정, 담당자 |
| 작업로그 | `/docs/task_master/logs/` | 수행 기록, 성능 수치 |
| 성능요약 | `/docs/task_master/metrics/perf_summary.md` | p95, 정확도, 폴백률 |

---

## 5️⃣ 품질/성능 체크리스트

| 항목 | 목표 기준 |
|------|------------|
| `/voice/infer` p95 | ≤ 1500ms |
| 매칭 정확도 | ≥ 0.85 |
| 폴백률 | ≤ 30% |
| `/health` uptime | ≥ 99.9% |

---

## 6️⃣ 자동화 확장 포인트
- 향후 `task_flow.yaml` → 자동 Plan Generator
- Claude Agent가 `task_flow.md`를 읽고 `week_plan` 생성
- `make week_plan W=02` 식 CLI 명령으로 생성 가능

---

## 📅 변경이력
| 날짜 | 작성자 | 내용 |
|------|--------|------|
| 2025-10-25 | orchestrator | 초기 작성 |
| TBD | claude | week_plan 생성 로직 추가 |
