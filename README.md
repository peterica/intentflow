# IntentFlow

차량 음성 비서의 Cloud 쪽 해석기(학습/실험용). Edge가 처리하지 못한 발화를 해석해 검증된 액션을 제안하며, 실행은 Edge가 합니다. 기존 음성→의도→응답→음성 파이프라인도 포함합니다.

## Quickstart

1) `.env.sample` → `.env` 복사 후 `EDGE_API_KEYS` 설정 (비어 있으면 `/v1` 요청이 모두 401). 외부에서 `/voice/infer`를 쓰면 `VOICE_API_KEYS`도 설정
2) `docker compose up -d --build`  # Weaviate, Orchestrator 컨테이너 기동  
3) `curl http://localhost:8000/health`  
4) 인텐트 적재: [운영 런북](docs/OPERATIONAL_RUNBOOK.md) 1절 (`make reseed`. `make seed`는 목록만 출력하는 스텁)  

오프라인 평가 (모델·네트워크·유료 API 불필요):

```bash
make venv && make deps
make eval        # 골든셋 평가, 보정 전/후 비교
make eval-gate   # 기준선보다 낮아지면 exit 1
```

## API

| 엔드포인트 | 인증 | 설명 |
|---|---|---|
| `GET /health` | - | 프로세스 상태 |
| `GET /config` | - | 비밀이 아닌 설정 |
| `GET /metrics` | - | Prometheus 지표 |
| `POST /v1/edge/query` | Bearer | 차량 Edge 전용 텍스트 질의 ([계약](docs/EDGE_CLOUD_CONTRACT.md)) |
| `POST /v1/tools/execute` | Bearer + `Idempotency-Key` | 모의 차량 Tool 실행 ([스키마](docs/PHASE2_GUARDRAILS.md)) |
| `POST /voice/infer` | `VOICE_API_KEYS` 설정 시 Bearer | 오디오(Base64) → 텍스트/의도/응답/오디오(b64). 기본 로컬 웹 데모는 키 없이 동작 |

## 프로젝트 구조

```
intentflow/
├─ docs/                    # 문서
│  ├─ OPERATIONAL_RUNBOOK.md # 기동·검증·롤백
│  ├─ ARCHITECTURE.md      # 시스템 아키텍처
│  ├─ API_SPEC.md          # API 명세
│  ├─ monitoring/          # 지표 가이드
│  ├─ task_master/         # 초기 작업 계획 기록
│  └─ week_plans/
│     └─ week_01_core_pipeline.md
├─ orchestrator/           # FastAPI 백엔드
├─ web/                    # 프론트엔드 데모
├─ intents/                # 의도 정의 및 임포트
└─ docker-compose.yml      # 컨테이너 설정
```

## 개발 계획

### 🎯 현재 상태
- **완료**: Edge–Cloud 계약(Phase 0), 앱·Docker 기동과 `POST /v1/edge/query`(Phase 1), 3겹 가드레일·모의 Tool(Phase 2), 골든셋 평가·스팬·`/metrics`(Phase 3), 문서 정리(Phase 4), 실제 Ollama 골든셋 [실측](docs/PHASE5_OLLAMA_EVAL.md)(Phase 5), 기본 모델 3B [결정](docs/PHASE6_MODEL_BUDGET.md)(Phase 6), 확인 없이 실행되는 오답 [감소](docs/PHASE7_UNCONFIRMED_ACTIONS.md)와 후속 [1](docs/PHASE7_MEDIA_CLARIFY.md), [2](docs/PHASE7_FOLLOWUPS.md)(Phase 7), Grafana 대시보드 등록 수정과 [CI](.github/workflows/ci.yml)(Phase 8), 처음 보는 36건의 3B [실측](orchestrator/eval/reports/phase9_independent_runs.md)(Phase 9), 안전 오답 2건과 지원하지 않는 복합 조작 [수정](docs/PHASE10_SAFETY_FIXES.md)(Phase 10), `/voice/infer` 옵션 인증·발화 로그 정리와 레거시 테스트 복구(Phase 12), 알림 규칙 CI 검증과 실제 임베딩·Weaviate·동시 부하 [실측](docs/PHASE13_LOAD_TEST.md)(Phase 13), Ollama 병렬 수 비교와 저장 인텐트 오매칭 [수정](docs/PHASE14_PARALLEL_AND_INTENTS.md)(Phase 14), LLM 지연 분해와 출력 축소 [실측](docs/PHASE15_LLM_LATENCY.md)(Phase 15)
- **Phase 11**: Grafana 대시보드·알림 규칙을 앱 지표에 연결하고 텔레그램 전환 템플릿을 추가했다([런북](docs/OPERATIONAL_RUNBOOK.md#5-모니터링)).
- **Phase 17**: 배포 전 점검(`make preflight`), 인텐트 재적재(`make reseed`), 장애 리허설 [절차](docs/PHASE17_DEPLOY_VERIFICATION.md)를 추가했다. 운영 서버에는 아직 실행하지 않았다.
- **Phase 18**: Edge–Cloud E2E 시뮬레이터(`make edge-e2e`)와 실기기 [체크리스트](docs/PHASE18_EDGE_E2E.md)를 추가했다. 실기기 시험은 아직 하지 않았다.
- **Phase 19**: 같은 세션의 후속 발화("조금 더 낮춰줘", "다음 곡", "아까 그거 취소해")를 직전 액션으로 [해석](docs/PHASE19_MULTITURN.md)한다. 문맥은 메모리에 60초만 둔다.
- **Phase 20**: 제한 시간을 넘긴 정보 답변에서 끝난 문장을 살리고, 바람 세기·성에 제거·일정 모의 Tool을 [추가](docs/PHASE20_TOOLS_AND_INFO_LATENCY.md)했다. 인텐트를 다시 적재해야 한다.
- **남은 것**: 3B의 남은 오답과 시간 초과, Edge 실기기, amd64 장비, 실제 트래픽에 맞춘 알림 임계값, 텔레그램 실제 전송 확인 ([목록](docs/BLOG_PHASE4_SUMMARY.md))
- 아래 로드맵과 성공 지표는 초기 계획의 기록이며 현재 운영 실측이 아닙니다.

### 📅 개발 로드맵

#### Week 01: 해피패스 완성 (A1~B6)
- Config Setup 완료
- STT Infer 구현 (Whisper)
- Embedding 서비스 구현
- Vector Search 구현 (Weaviate)
- Template Render 구현
- TTS Synthesize 구현 (gTTS)
- Orchestrate API 완성

#### Week 02: 백업/튜닝 (C1~C2)
- LLM Fallback 구현
- Parameter Tuning 실험

#### Week 03: 모니터링 강화
- 성능 모니터링 구현
- 메트릭 수집 및 대시보드

#### Week 04: Intent 설계 완성 (D1~D2)
- Intent Define (YAML 규격)
- Intent Test (회귀테스트)

### 📊 성공 지표
- `/voice/infer` 응답 시간 p95 ≤ 1500ms
- Intent 매칭 정확도 ≥ 85%
- LLM 폴백률 ≤ 30%
- `/health` uptime ≥ 99.9%

### 🛠️ 개발 환경 준비사항
1. **모델 파일**: `models/` 디렉토리에 Whisper 모델 배치
2. **환경 설정**: `.env.sample` → `.env` 복사 및 설정

## 개발 환경 설정

```bash
# 가상환경 생성 및 의존성 설치
make venv && make deps

# 로컬 개발 서버 실행
make run

# 웹 테스트 인터페이스 실행
make web
# 브라우저에서 http://localhost:5500 접속
```

**웹 인터페이스 주요 기능**:
- 🎤 브라우저에서 직접 음성 녹음
- 📁 오디오 파일 업로드 테스트
- 📊 Intent 후보 및 스코어 확인
- 🔊 TTS 응답 즉시 재생
- 📝 테스트 히스토리 관리
- 🌓 다크 모드 지원

## Docker 환경

IntentFlow는 완전한 Docker 환경을 지원합니다. 상세한 가이드는 [DOCKER_SETUP.md](docs/DOCKER_SETUP.md)를 참고하세요.

```bash
# 모든 서비스 시작 (Weaviate, Orchestrator)
make up

# 서비스 상태 확인
docker compose ps

# 로그 확인
docker compose logs -f orchestrator

# Health check
curl http://localhost:8000/health

# 컨테이너 중지
make down
```

**주요 서비스**:
- **Weaviate**: 벡터 데이터베이스 (port 8080)
- **Orchestrator**: 메인 애플리케이션 (port 8000)

**개발 워크플로우**:
```bash
# 옵션 1: 하이브리드 (권장)
make up    # 의존 서비스만 Docker로
make run   # Orchestrator는 로컬에서 (빠른 개발)

# 옵션 2: 완전 컨테이너
docker compose up -d  # 모든 서비스 컨테이너로
```

## 문서 가이드

- **개발 사이클**: [DEVELOPMENT_CYCLE.md](docs/DEVELOPMENT_CYCLE.md) ⭐ 시작하기
- **슬래시 명령어**: [COMMAND_README.md](.claude/commands/COMMAND_README.md)
- **Docker 환경**: [DOCKER_SETUP.md](docs/DOCKER_SETUP.md) 🐳 컨테이너 가이드
- **웹 테스트 인터페이스**: [web/README.md](web/README.md) 🌐 웹 UI 가이드
- **초기 개발 계획 기록**: [DEVELOPMENT_CYCLE.md](docs/DEVELOPMENT_CYCLE.md)
- **작업 흐름**: [task_flow.md](docs/task_master/task_flow.md)
- **시스템 아키텍처**: [ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **운영 런북**: [OPERATIONAL_RUNBOOK.md](docs/OPERATIONAL_RUNBOOK.md)
- **Edge–Cloud 계약**: [EDGE_CLOUD_CONTRACT.md](docs/EDGE_CLOUD_CONTRACT.md)
- **가드레일과 모의 Tool**: [PHASE2_GUARDRAILS.md](docs/PHASE2_GUARDRAILS.md)
- **평가 보고서**: [PHASE3_EVAL_REPORT.md](docs/PHASE3_EVAL_REPORT.md)
- **Phase 0~4 회고**: [RETROSPECTIVE_PHASE0_4.md](docs/RETROSPECTIVE_PHASE0_4.md)
- **Phase 5~8 회고와 Phase 9 실측**: [PHASE5_TO_8_SUMMARY.md](docs/PHASE5_TO_8_SUMMARY.md)
- **핵심 지표 요약**: [BLOG_PHASE4_SUMMARY.md](docs/BLOG_PHASE4_SUMMARY.md)
- **API 명세**: [API_SPEC.md](docs/API_SPEC.md)
