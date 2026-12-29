# IntentFlow 아키텍처

> 현재 구현 구조다. 요청·응답 형식은 [EDGE_CLOUD_CONTRACT.md](EDGE_CLOUD_CONTRACT.md), 운영 방법은 [OPERATIONAL_RUNBOOK.md](OPERATIONAL_RUNBOOK.md)가 기준이다.

## 1. 역할 분담

| | Edge (`car-voice-router`, 비공개 저장소) | Cloud (`intentflow`, 이 저장소) |
|---|---|---|
| 하는 일 | 음성 인식, 1차 분류, 재확인, **차량 명령 실행**, 음성 합성 | Edge가 처리하지 못한 발화의 해석과 검증 |
| 하지 않는 일 | 오디오를 밖으로 보내기 | 차량 명령 실행, 재확인 대기 상태 저장 |
| 입력 | 운전자 음성 | Edge STT가 만든 텍스트 |
| 분류 대상 | 차량 intent 6종 + `unknown` | 위 6종과 `fan_set`·`defrost_set` 액션 + 정보 질문 |

Edge는 결과가 `unknown`이거나, 점수가 낮거나(`low_confidence`), 명령이 둘 이상일 때(`complex`)만 Cloud를 부른다.

Edge 쪽 수치와 구성은 이 저장소에서 다시 재지 않은 **인용**이다.

| 항목 | 값 | 출처 |
|---|---|---|
| 기기 | Galaxy S23 Ultra | 계약 §7.1 |
| NLU p50, 단독 v2 | 220.1ms (n=30, 토큰화 제외) | 계약 §7.1 |
| NLU p50, 통합 v3 | 418.1ms (n=10, 토큰화 포함) | 계약 §7.1 |
| 런타임 구성 | ExecuTorch INT8, sherpa-onnx(Whisper-tiny, VITS) | 이슈 #20. 이 저장소에서는 확인할 수 없음 |

v2와 v3는 측정 조건이 달라 바로 비교할 수 없다.

## 2. Cloud 엔드포인트

| 엔드포인트 | 인증 | 용도 | 코드 |
|---|---|---|---|
| `GET /health` | 없음 | 프로세스 생존 확인. 고정값이며 Weaviate·LLM 상태는 보지 않음 | `orchestrator/app.py` |
| `GET /config` | 없음 | 비밀이 아닌 설정 값 | `orchestrator/app.py` |
| `GET /metrics` | 없음 | Prometheus 지표 | `orchestrator/app.py`, `orchestrator/monitoring/edge_metrics.py` |
| `POST /v1/edge/query` | Bearer | Edge 전용 텍스트 질의. 계약 §3~§5 | `orchestrator/router_edge.py` |
| `POST /v1/tools/execute` | Bearer, 쓰기는 `Idempotency-Key` | 모의 차량 Tool. 학습·검증용 | `orchestrator/router_tools.py` |
| `POST /voice/infer` | `VOICE_API_KEYS` 설정 시 Bearer | 기존 오디오 파이프라인(STT → 임베딩 → 검색 → LLM → TTS). 기본 로컬 웹 테스트 페이지용 | `orchestrator/router_voice.py` |

STT, 임베딩, 벡터 DB, TTS는 처음 쓸 때 생성된다. 그래서 모델이나 Weaviate가 없어도 앱은 뜨고, 대신 첫 요청이 느리다.

## 3. `POST /v1/edge/query` 요청 흐름

```text
[Edge] PTT -> STT -> 로컬 분류 -- 확실한 6종 --> 로컬 실행
                        |
                        | unknown / low_confidence / complex  (Bearer, X-Trace-Id, deadline_ms)
                        v
[Cloud] 인증 -> 요청 스키마 검증
          |
          v
   1겹  위험 명령·인젝션 차단 ------> BLOCKED  (검색·LLM을 부르지 않음)
        모호 발화("추워") ----------> 되묻기   (검색·LLM을 부르지 않음)
          |
          v
        임베딩 -> Weaviate 검색       (complex는 건너뜀)
          |  일치하는 저장 인텐트가 없으면
          v
        LLM (기본 Ollama)            JSON으로 액션을 제안만 함
          |
          v
        미디어/내비 혼동 보정          edge_disambiguation.correct()
          |
          v
   2겹  허용 목록·슬롯·등급·확인       vehicle_tools.authorize()
          |
          v
        발화와 맞지 않으면 되묻기      edge_disambiguation.question_action()
          |
          v
   3겹  길이·완료 표현 제한, 액션 문구는 서버가 작성
          |
          v
        응답 스키마 검증 -> 응답
                        |
                        v
[Edge] CONFIRM_ACTION이면 10초 안의 "응"/"네"를 확인 -> 실행 -> TTS
```

실패했을 때:

| 상황 | 응답 |
|---|---|
| LLM만 실패·시간 초과 | 200, `source: "default"`, `degraded: true`. 정보 답변은 제한 시간까지 끝난 문장이 있으면 그것만 답한다 |
| 검색만 실패 | LLM 답변, `degraded: true` |
| 검색과 LLM 모두 실패 | 503 `UNAVAILABLE` |
| `deadline_ms` 초과 | 504 `DEADLINE_EXCEEDED` |

Edge가 상황별로 할 말과 재시도 금지 규칙은 계약 §5.2에 있다. 시간 예산(LLM 상한 ONLINE 1200ms, DEGRADED는 LLM을 부르지 않음)은 계약 §7.2의 **목표값**이다.

## 4. 3겹 가드레일

| 겹 | 규칙 | 코드 |
|---|---|---|
| 1. 입력 | 요청 스키마 | `edge_contract.EdgeQueryRequest` |
| | 주행 제어·문·잠금 명령, 프롬프트 인젝션 차단 | `edge_policy.is_blocked_utterance()` |
| | 모호 발화 되묻기 | `edge_policy.clarify_ambiguous()` |
| 2. 실행 권한 | 허용 목록, 슬롯, 등급, 확인. 두 `/v1` 엔드포인트가 함께 사용 | `vehicle_tools.authorize()` |
| | 여러 제안 처리와 등급별 답변 | `edge_policy.decide()` |
| | 중복 실행 방지(모의 실행기만) | `idempotency.IdempotencyStore` |
| 3. 출력 | 완료 표현 거부, 200자 제한 | `edge_policy.parse_llm_output()`, `claims_completion()`, `read()` |
| | 액션 문구를 서버가 작성 | `edge_policy._describe()` |

1겹은 정규식이라 놓치는 표현이 있을 수 있다. 그래도 2겹의 허용 목록에 없는 액션은 나가지 않는다. 자세한 규칙은 [PHASE2_GUARDRAILS.md](PHASE2_GUARDRAILS.md)에 있다.

## 5. 리스크 등급

| 등급 | 대상 | 응답 |
|---|---|---|
| `READ` | 정보 답변, 되묻기 | `action: null`. 되물을 때는 `follow_up: clarify` |
| `SAFE_ACTION` | `aircon_set`, `media_play`, `seat_heat`, `radio_tune`, `fan_set`, `defrost_set` | 바로 실행할 수 있는 액션 |
| `CONFIRM_ACTION` | `nav_destination`, `phone_call`, 또는 힌트가 이 등급인 액션 | `follow_up: confirm`, 10초(`FOLLOW_UP_EXPIRES_IN_S`) |
| `BLOCKED` | 주행·잠금 제어, 규칙 우회, 허용 목록 밖 액션 | `action: null`. 확인으로도 풀 수 없음 |

- 최종 등급은 Edge 힌트와 액션의 최소 등급 중 높은 쪽이다. 힌트로 낮출 수 없다.
- 10초 안의 명시적 긍정만 실행이다. 부정, 무응답, 불명확한 답은 취소다. 판정은 Edge가 한다.
- 명령이 둘 이상이면 하나씩 말해 달라고 되묻는다. 목록 밖 액션이 섞여 있으면 `BLOCKED`다.
- "추워", "더워"처럼 여러 조작에 해당하는 말은 추측하지 않고 되묻는다.

## 6. Mock Tool

`POST /v1/tools/execute`는 메모리 안의 모의 차량 상태만 바꾼다. 실제 차량과 연결되지 않는다.

| Tool | 종류 | 최소 등급 | 확인 | `Idempotency-Key` |
|---|---|---|---|---|
| `aircon_set`, `media_play`, `seat_heat`, `radio_tune`, `fan_set`, `defrost_set` | 쓰기 | `SAFE_ACTION` | 힌트가 `CONFIRM_ACTION`일 때만 | 필수 |
| `nav_destination`, `phone_call` | 쓰기 | `CONFIRM_ACTION` | 필수 | 필수 |
| `vehicle_status`, `weather_now`, `schedule_now` | 읽기 | `READ` | 불필요 | 불필요 |

같은 세션에서 같은 키로 같은 요청이 오면 한 번만 적용하고 저장한 결과를 돌려준다. 같은 키로 다른 요청이 오면 409 `IDEMPOTENCY_CONFLICT`다. 키는 `TOOL_IDEMPOTENCY_TTL_S`(기본 300초) 뒤 만료된다.

## 7. 관측성

```text
요청 --+-> 스팬 (trace_context.start_span) ----> JSON 로그: orchestrator.trace
       +-> 감사 이벤트 (audit_event) ----------> JSON 로그: security.audit
       +-> 지표 (edge_metrics) -> GET /metrics -> Prometheus -+-> Grafana
                                                              +-> Alertmanager -> Slack 또는 텔레그램
```

- 로그는 stdout과 `logs/orchestrator.log`에 JSON으로 남는다.
- 스팬은 OTEL 호환 형식이다: trace 32자리 hex, span 16자리 hex. `trace_id`는 응답의 `X-Trace-Id`와 같아 Edge 로그와 이을 수 있다. 한 대화는 `session_id`로 묶는다. 외부 OTLP 전송은 없다.
- Prometheus는 `host.docker.internal:8000/metrics`를 수집한다(`monitoring/prometheus/prometheus.yml`).
- Grafana 대시보드 4종은 모두 자동 등록되고, 대시보드와 알림 규칙은 앱이 내보내는 지표만 조회한다(`test_monitoring_metrics.py`가 검사한다). 알림 임계값은 실제 트래픽을 재기 전의 잠정값이다. 지표 목록과 근거는 [METRICS_GUIDE.md](monitoring/METRICS_GUIDE.md)에 있다.
- Alertmanager는 `.env`에 따라 텔레그램, Slack, 전송 없음 중 하나로 뜬다. 텔레그램 전환 방법은 [런북 5절](OPERATIONAL_RUNBOOK.md#5-모니터링)에 있고, 실제 토큰으로는 아직 확인하지 않았다.

스팬과 지표의 이름·속성은 [PHASE3_EVAL_REPORT.md](PHASE3_EVAL_REPORT.md) 6절에 있다.

## 8. 설정 환경변수

`.env.sample`에 있는 것:

| 변수 | `.env.sample` 값 | 용도 | 비밀 |
|---|---|---|---|
| `VDB_HOST`, `VDB_PORT`, `VDB_COLLECTION` | `http://weaviate`, `8080`, `intents` | Weaviate 연결 | |
| `INTENT_TOPK`, `INTENT_THRESH` | `5`, `0.85` | 검색 개수와 일치 기준 | |
| `STT_BACKEND`, `WHISPER_MODEL`, `STT_COMPUTE` | `faster-whisper`, `large-v3`, `int8_float16` | `/voice/infer`의 음성 인식 | |
| `EMB_MODEL_PATH`, `EMB_DIM` | `/models/bge-small-ko.onnx`, `768` | 임베딩에 쓰지 않음. `EMB_DIM`은 `/config` 표시용 | |
| `LLM_PROVIDER`, `LLM_MODEL` | `ollama`, `qwen2.5:3b-instruct` | LLM 공급자와 모델 | |
| `LLM_MAX_TOKENS`, `LLM_TEMPERATURE` | `512`, `0.2` | LLM 생성 옵션 | |
| `LLM_BASE_URL` | `http://host.docker.internal:11434` | Ollama 주소. 없으면 `http://localhost:11434`이며, 컨테이너 안에서 `localhost`는 컨테이너 자신이다 | |
| `LLM_TIMEOUT` | `5.0` | `/voice/infer`의 LLM 제한 시간(초) | |
| `TTS_BACKEND`, `PIPER_URL`, `PIPER_MODEL` | `piper`, … | 검증만 하고 쓰지 않음. 합성은 gTTS | |
| `API_HOST`, `API_PORT` | `0.0.0.0`, `8000` | `/config` 표시용. 실제 포트는 uvicorn 실행 인자가 정함 | |
| `EDGE_API_KEYS` | 비어 있음 | `/v1` 엔드포인트의 기기별 키. **비어 있으면 모두 401** | **예** |
| `VOICE_API_KEYS` | 비어 있음 | `/voice/infer`의 선택적 Bearer 키. 비어 있으면 로컬 웹 데모용으로 인증을 요구하지 않음 | **예** |
| `TOOL_IDEMPOTENCY_TTL_S` | `300` | `Idempotency-Key` 유효 시간(초) | |
| `ALERT_WEBHOOK_URL` | 비어 있음 | Alertmanager의 Slack 웹훅 | **예** |
| `ALERT_TELEGRAM_BOT_TOKEN`, `ALERT_TELEGRAM_CHAT_ID` | 비어 있음 | 둘 다 있으면 Slack 대신 텔레그램으로 알린다 | **예** |

`.env.sample`에 없지만 코드가 읽는 것 중 운영에 필요한 것:

| 변수 | 기본값 | 용도 | 비밀 |
|---|---|---|---|
| `LLM_API_KEY` | 비어 있음 | 유료 공급자용. 이 프로젝트에서는 쓰지 않음 | **예** |
| `EMB_MODEL_NAME` | `jhgan/ko-sroberta-multitask` | 실제로 쓰는 임베딩 모델 | |
| `FALLBACK_ENABLED`, `FALLBACK_THRESH` | `true`, `0.50` | LLM 폴백 사용 여부와 `/voice/infer`의 하한 | |
| `LOG_LEVEL`, `LOG_FORMAT`, `LOG_FILE` | `INFO`, `json`, `logs/orchestrator.log` | 로그 | |
| `LLM_CLI_PERSONAL_USE` 등 | - | [LLM_SUBSCRIPTION_CLI.md](LLM_SUBSCRIPTION_CLI.md) 참고 | |

## 9. 신뢰 경계와 개인정보

- **오디오**: Edge 경로에서는 차량 밖으로 나가지 않는다. Cloud는 텍스트만 받는다.
- **실행**: Cloud는 액션을 제안할 뿐 실행하지 않는다. Edge도 응답을 다시 검증한다.
- **LLM**: 신뢰하지 않는다. 제안은 서버 검증을 통과해야 하고, 액션 문구는 서버가 쓴다.
- **인증**: `EDGE_API_KEYS`가 비어 있으면 전부 거절한다. 키는 SHA-256 다이제스트로 바꿔 상수 시간으로 비교한다. `.env`는 git에서 제외된다.
- **로그**: `/v1` 엔드포인트의 로그·스팬·감사 이벤트·지표에는 발화, 답변, 토큰, 슬롯 값(목적지, 통화 대상 등)을 넣지 않는다.
- **음성 API**: `/voice/infer`도 발화 원문을 로그에 남기지 않고 예외 원문을 500 응답에 싣지 않는다. 다만 `VOICE_API_KEYS` 기본값은 로컬 웹 데모 호환을 위해 비어 있으며, 외부 노출 전 키나 프록시 접근 제어가 필요하다.
- `/health`, `/config`, `/metrics`에도 인증이 없다. 외부에 노출할 때는 프록시에서 막는다.

## 10. 한계

- API는 단일 프로세스다. 모의 상태, 멱등 키, 지표는 프로세스 메모리에 있어 재시작하면 사라지고 워커 간에 공유되지 않는다.
- 요청 수 제한(429)은 계약에만 있고 구현하지 않았다.
- 대화 기록이 없다. 되묻기에 대한 답도 새 요청으로 해석한다.
- 남은 과제는 [RETROSPECTIVE_PHASE0_4.md](RETROSPECTIVE_PHASE0_4.md)에 정리했다.
