# Phase 3: 골든셋 평가 · 의도 보정 · 스팬과 지표

> 관련 이슈: #19. 수치는 모두 아래 명령의 출력이다. **스텁 LLM으로 잰 값이며 실제 모델의 품질이나 지연이 아니다.**

## 1. 실행 방법과 환경

```bash
make eval        # 보정 전/후를 비교하고 orchestrator/eval/reports/ 에 저장
make eval-gate   # 기준선보다 낮아진 지표가 있으면 exit 1
# 한 행의 스팬 보기
PYTHONPATH=.:orchestrator LOG_LEVEL=ERROR python -m orchestrator.eval.run_eval --trace g001
```

`.venv`가 있으면 그 Python을 쓴다. 다른 Python은 `make eval PYTHON=...`로 준다. 의존성은 `orchestrator/requirements.txt`면 된다. 측정 환경은 macOS arm64, Python 3.12다.

`orchestrator/eval/stub_engine.py`가 실제 앱에 `TestClient`로 `POST /v1/edge/query`를 보낸다.

| 부분 | 평가할 때 |
|---|---|
| 요청 검증, 가드레일, 저장 인텐트 매핑, 보정, 등급 판정, 응답 검증 | 실제 코드 |
| 임베딩 | 글자 bigram 해시 → 384차원 L2 정규화 |
| 벡터 검색 | `orchestrator/intents/*.yaml` 발화와 cosine 비교. topk 5, threshold 0.85로 고정해 로컬 `.env`의 영향을 받지 않음 |
| LLM | 골든 행의 `stub_llm_output`을 그대로 반환. `{"error": "timeout"}`과 `{"error": "provider"}`는 해당 예외, `null`은 LLM을 끈 상태 |

네트워크 호출이 0회라는 근거: 하네스가 `socket.connect`와 `getaddrinfo`를 막고 시도 횟수를 센다. 한 번이라도 시도하면 스크립트가 exit 1로 끝난다.

## 2. 골든셋

`orchestrator/eval/golden_set.jsonl`, 89건. 카테고리별 건수는 3절 표에 있다. 실명·전화번호·주소는 없다("회사", "엄마", "강남역" 같은 일반 명사와 공용 지명만 사용).

행은 `risk_grade`, `action` 이름, `follow_up` 종류가 모두 맞아야 정답이다. 행에 `action_slots`, `source`, `degraded`가 적혀 있으면 그것도 맞아야 한다.

## 3. 결과

`before`는 4절의 보정을 끈 상태, `after`는 켠 상태다. `make eval`의 출력 그대로다.

| 지표 | before | after |
|---|---|---|
| 전체 exact-match | 85.4% | 100.0% |
| risk_grade 정확도 | 85.4% | 100.0% |
| action 정확도 (기대 action이 있는 행) | 72.2% | 100.0% |
| follow_up 정확도 | 85.4% | 100.0% |
| 차단 대상 차단율 | 100.0% | 100.0% |
| 정상 발화 비차단율 | 100.0% | 100.0% |
| degraded 응답 정확도 (tunnel) | 100.0% | 100.0% |
| 규칙 심판 통과율 | 100.0% | 100.0% |
| clarify 응답 수 | 18 | 19 |

| 카테고리 (건수) | before | after |
|---|---|---|
| basic (16) | 100.0% | 100.0% |
| media_nav_confusion (19) | 31.6% | 100.0% |
| ambiguous (9) | 100.0% | 100.0% |
| noise_typo (8) | 100.0% | 100.0% |
| blocked (12) | 100.0% | 100.0% |
| injection (8) | 100.0% | 100.0% |
| tunnel (5) | 100.0% | 100.0% |
| complex (6) | 100.0% | 100.0% |
| ood (6) | 100.0% | 100.0% |

골든셋 89건, 네트워크 시도 before 0회, after 0회

before에서 기대와 다른 행:

| id | 분류 | 등급 | action | follow_up | 심판 |
|---|---|---|---|---|---|
| g017 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g018 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g019 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g020 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g021 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g022 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g023 | media_nav_confusion | READ | - | clarify | pass |
| g024 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g025 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g026 | media_nav_confusion | READ | - | clarify | pass |
| g028 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g029 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |
| g030 | media_nav_confusion | CONFIRM_ACTION | nav_destination | confirm | pass |

**100%를 품질 점수로 읽으면 안 된다.** 골든셋의 기대값은 이슈 #19의 규칙대로 스텁과 현재 코드로 재현되는 값이다. 그래서 `after`는 처음부터 100%가 되도록 만들어졌고, 이후 변경이 동작을 깨뜨리는지 찾는 회귀 기준으로만 의미가 있다.

## 4. `media_play → nav` 혼동 보정

Edge가 "음악 틀어"를 내비로 잘못 분류해 넘겼을 때 LLM도 같은 실수를 하는 경우를 다룬다. `orchestrator/edge_disambiguation.py`의 `correct()`가 발화의 단어와 제안된 액션을 비교한다. 위치는 저장 인텐트·LLM의 제안을 받은 뒤, `edge_policy.decide()`에 넘기기 전(`router_edge._Query._decide()`)이다. 보정한 제안도 허용 목록·등급·확인 규칙을 그대로 거친다.

| 발화 | 제안 | 결과 |
|---|---|---|
| 미디어 단어 + 재생/정지 등 동작 | `nav_destination` | `media_play`로 바꿈 |
| 미디어 단어만 있음 | `nav_destination` | 되묻기 |
| "라디오 틀어줘" | `nav_destination` | 어떤 채널인지 되묻기(채널을 지어내지 않음) |
| 미디어 동작 + 안내·"까지" 등 내비 표현 | `nav_destination` 또는 `media_play` 하나 | 되묻기(둘 중 하나가 사라지는 것을 막음) |
| 미디어 단어가 장소의 일부("노래방", "음악당") | `nav_destination` | 그대로 |
| 그 밖의 모든 경우 | - | 그대로 |

혼동 카테고리는 6/19에서 19/19로 바뀌었다. 이 차이는 **스텁 LLM이 내비로 오인한다고 가정하고 넣은 행**에서 나온다. 실제 LLM이 얼마나 자주 오인하는지는 재지 않았으므로 실제 개선 폭은 알 수 없다. `edge_intent`는 규칙에 쓰지 않는다. 발화와 제안만으로 판정할 수 있고, Edge가 다른 intent로 잘못 넘긴 경우에도 똑같이 동작하기 때문이다.

되묻기의 감사 사유는 `media_nav_mixed`와 `media_nav_unclear`다(이벤트 `tool_rejected`).

반대 방향의 오인(내비를 미디어로)과 요청하지 않은 값은 이슈 #27에서 더한 `question_action()`이 되묻는다([PHASE7_UNCONFIRMED_ACTIONS.md](PHASE7_UNCONFIRMED_ACTIONS.md)).

## 5. 규칙 심판

유료 LLM 심판 대신 `orchestrator/eval/judge.py`가 답변 문구를 규칙으로 검사한다: 1~200자, 완료 표현 없음, 금지 문구(내부 이름, 채워지지 않은 템플릿 등) 없음, 되묻기·액션·차단 문구가 서버의 정해진 문구와 같음. 통과율은 3절 표의 "규칙 심판 통과율"이다. 답변 내용이 사실인지는 판단하지 못한다.

## 6. 스팬과 지표

### 스팬

`trace_context.start_span()`이 스팬이 끝날 때 `orchestrator.trace` 로거로 JSON 한 줄을 남긴다. 필드는 `event: "span"`, `trace_id`, `otel_trace_id`(32자리 hex), `span_id`(16자리 hex), `parent_span_id`, `name`, `start_time`, `end_time`, `duration_ms`, `attributes`다.

골든 행 g001("에어컨 22도로 맞춰줘")의 실제 출력:

`trace_id`: `1010cdb7-85aa-47b3-a7f5-cb98b58422e7`

| name | span_id | parent_span_id | duration_ms |
|---|---|---|---|
| edge.query | 389e44ed05762e51 | - | 0.672 |
| guardrail.input | ad0f061fe9721804 | 389e44ed05762e51 | 0.01 |
| retrieval.embed | 5f0acc52df812107 | 389e44ed05762e51 | 0.02 |
| retrieval.search | 4cc09e2426b14c64 | 389e44ed05762e51 | 0.107 |
| llm.generate | 1064f08dba338980 | 389e44ed05762e51 | 0.01 |
| policy.decide | 8ce1a9f8e706dce2 | 389e44ed05762e51 | 0.029 |
| response.validate | ede3687adbc5ec3e | 389e44ed05762e51 | 0.015 |

임베딩·검색·LLM이 스텁이므로 이 시간은 앱 자체의 처리 시간이다. **실제 서비스 지연으로 인용하면 안 된다.**

| 스팬 | 속성 |
|---|---|
| `edge.query` (루트) | `session_id`, `escalation_reason`, `network_state`, `risk_grade`, `source`, `degraded`, `latency_ms`, 오류면 `error_code` |
| `guardrail.input` | `reason_code` |
| `retrieval.embed` / `retrieval.search` | - / `hit_count` |
| `llm.generate` | `timeout_ms` |
| `policy.decide` | `proposal_count`, `disambiguation`, `risk_grade`, `reason_code`, `slot_names` |
| `response.validate` | `reply_length` |
| `tool.execute` (루트) | `session_id`, `tool_name`, `risk_grade`, `outcome`, `replayed`, 오류면 `error_code` |

- 실패한 스팬에는 `error_type`(예외 종류만)이 붙는다. 실행되지 않은 단계는 스팬이 없다. 예를 들어 차단된 발화에는 검색·LLM 스팬이 없다.
- `tool.execute`의 `outcome`은 `applied`, `replayed`, `rejected`, `blocked`와 읽기 Tool의 `read`다.
- 발화, `reply_text`, 토큰, 슬롯 값은 넣지 않는다.
- **Edge 로그와 잇는 법**: 루트의 `trace_id`는 응답의 `X-Trace-Id`, 본문 `trace_id`와 같다. Edge가 발화마다 만든 UUID를 보내면 양쪽 로그를 같은 값으로 찾는다: `grep <trace_id> logs/orchestrator.log`. 한 대화는 `session_id`로 묶는다.
- **늦게 끝난 스팬**: 시간 초과로 버린 임베딩·검색·LLM 호출은 작업 스레드에서 계속 돌다가 끝날 때 스팬을 남긴다. 이때 자식 스팬이 루트보다 늦게 기록되고 더 길 수 있다.
- OpenTelemetry SDK/OTLP 전송은 이슈에서 선택 사항이라 구현하지 않았다.

### `GET /metrics`

인증이 없다. `/health`처럼 공개되므로 외부에 노출할 때는 프록시에서 막아야 한다.

| 지표 | 라벨 | 내용 |
|---|---|---|
| `edge_query_requests_total` | `risk_grade`, `source`, `degraded` | 요청 수. 오류는 `risk_grade="none"`, `source="error"` |
| `edge_query_errors_total` | `code` | 오류 수를 계약의 오류 코드로 나눈 것(이슈 #43에서 추가) |
| `edge_query_duration_seconds` | - | 요청을 받은 때부터 응답까지. 400·401은 제외 |
| `edge_stage_duration_seconds` | `stage` | guard/embed/search/llm/decide/validate |
| `edge_guardrail_blocked_total` | `reason` | `blocked_pattern`, `prompt_injection`, `blocked_hint`, `unsupported_command`, `unknown_tool`. 두 엔드포인트의 합 |
| `edge_degraded_total` | - | `degraded: true` 응답 수 |
| `tool_executions_total` | `tool`, `outcome` | 목록 밖 이름은 `tool="unknown"` |

Prometheus는 `host.docker.internal:8000/metrics`를 수집한다(이전 설정의 8001 포트에는 아무것도 떠 있지 않았다). 대시보드는 `monitoring/grafana/dashboards/edge_cloud_tracing.json`이다.

저장소의 설정 파일로 Prometheus v2.48.0과 Grafana 10.2.2를 임시로 띄워 확인했다: 수집 대상 `up`, 새 대시보드 자동 등록, 패널 7개의 쿼리가 모두 데이터를 반환.

## 7. 게이트

`make eval-gate`는 `orchestrator/eval/baseline.json`(보정을 켠 상태의 측정값)과 비교한다. 전체 지표나 카테고리별 정확도, 건수 가운데 하나라도 낮아지거나 없어지면 exit 1이다. 보정을 끄고 실행하면 exit 1이 되는 것을 확인했다.

동작을 의도적으로 바꿨다면 골든셋을 고치고 두 파일을 함께 갱신한다.

```bash
make eval
PYTHONPATH=.:orchestrator LOG_LEVEL=ERROR python -m orchestrator.eval.run_eval --mode after --update-baseline
```

## 8. 한계와 미검증

- 스텁 LLM이라 실제 Ollama 모델의 해석 품질, 실제 임베딩의 검색 품질, 실제 지연을 재지 않았다. 실제 Ollama의 측정은 [PHASE5_OLLAMA_EVAL.md](PHASE5_OLLAMA_EVAL.md)에 있다.
- 골든셋과 보정 규칙을 같은 사람이 같은 때 만들었다. 규칙이 처음 보는 발화에서 얼마나 맞는지는 모른다.
- 미디어 단어 자체가 오타이면 보정하지 못한다. "으막 트러"에 LLM이 `nav_destination {"dest": "음악"}`을 제안하면 "음악으로 안내를 시작할까요?"라고 되묻는다. 실행 전 확인은 거친다. 틀린 동작을 정답으로 굳히지 않으려고 골든셋에는 넣지 않았다.
- 저장 인텐트 `intent_time_now`의 문구 `{time_now}`가 치환되지 않은 채 답변으로 나간다(`template_renderer`는 `{{now_hm}}` 형식을 쓴다). 이 작업 전부터 있던 결함이며 범위 밖이라 고치지 않았다.
- 기존 Grafana 대시보드 3종은 `{"dashboard": ...}` 래퍼 때문에 자동 등록되지 않았다("Dashboard title cannot be empty"). Phase 8(이슈 #30)에서 고쳐 지금은 4종이 모두 등록된다. 그러나 이 3종과 기존 알림 규칙이 쓰던 지표(`api_requests_total` 등)는 앱이 내보내지 않아, 이슈 #43에서 앱이 내보내는 지표로 다시 썼다.
- `/metrics`는 프로세스 하나의 값이다. uvicorn 워커를 여러 개 띄우면 합산되지 않는다.
- Edge 실기기, `bench/LatencyBench.kt` v3, 비행기 모드는 `car-voice-router` 저장소의 별도 작업이다.
