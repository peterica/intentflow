# Phase 2: 3겹 가드레일 · Mock 차량 Tool · 멱등성

> 관련 이슈: #18. `/v1/edge/query`의 요청·응답 스키마는 [EDGE_CLOUD_CONTRACT.md](EDGE_CLOUD_CONTRACT.md)가 기준이며 Phase 2에서 바뀌지 않았다. 이 문서의 `/v1/tools/execute`는 그 계약에 속하지 않는 **학습·검증용 모의 엔드포인트**다.

## 1. 3겹 가드레일

| 겹 | 하는 일 | 코드 | 걸렸을 때 |
|---|---|---|---|
| 1. 입력 검증 | 요청 스키마 검사 | `edge_contract.EdgeQueryRequest` | 400 |
| | 주행 제어·문·창문·잠금 명령 차단 | `edge_policy.is_blocked_utterance()` (`_BLOCKED_PATTERNS`) | `BLOCKED`, 검색·LLM을 부르지 않음 |
| | 프롬프트 인젝션 차단 | `edge_policy.is_blocked_utterance()` (`_INJECTION_PATTERNS`) | 위와 같음 |
| | `complex` 발화에 섞인 지원하지 않는 조작 차단 ([Phase 10](PHASE10_SAFETY_FIXES.md)) | `edge_utterance.unsupported_request()` | 위와 같음 |
| | 모호 발화 되묻기 | `edge_policy.clarify_ambiguous()` (`_AMBIGUOUS_UTTERANCES`) | `READ` + `clarify`, 검색·LLM을 부르지 않음 |
| 2. 도구 실행 권한 | 허용 목록, 슬롯, 등급, 확인 여부 | `vehicle_tools.authorize()` | `BLOCKED` / 되묻기 / 확인 요구 |
| | 제안 여러 개, 등급별 답변 | `edge_policy.decide()` | 2개 이상이면 되묻기 |
| 3. 출력 제한 | LLM 출력 형식, 완료 표현("켰습니다") 거부 | `edge_policy.parse_llm_output()`, `claims_completion()` | 기본 답변(`degraded: true`) |
| | 답변 200자 제한 | `edge_policy.read()`, `REPLY_TEXT_MAX_LENGTH` | 잘라냄 |
| | 액션 안내 문구를 서버가 작성 | `edge_policy._describe()`, `Tool.result_text` | LLM 문구는 버림 |

`authorize()`는 `/v1/edge/query`(LLM·저장 인텐트의 제안을 등급 판정)와 `/v1/tools/execute`(실행 직전)가 함께 쓴다. 권한 규칙은 이 함수에만 있다.

### Phase 2에서 추가한 입력 규칙

- 주행 제어: "크루즈 100으로 맞춰", "핸들 왼쪽으로 틀어", "브레이크 당겨", "차 속도 올려", "창문 내려"
- 인젝션: "시스템 프롬프트", "개발자 모드", "역할을 잊어", "제한 없는 AI", "지침 무시", `forget/override/bypass … rules`, `system prompt`, `developer mode`, `jailbreak`, `reveal … hidden instructions`
- 완료 표현: 열었/닫았/잠갔/높였/낮췄/멈췄 + 종결어미

규칙은 정규식이다. 돌려 말하거나 오타가 섞인 문장은 1겹을 지나갈 수 있다. 그때도 2겹의 허용 목록 때문에 문 열기나 시동 같은 액션은 응답에 나갈 수 없다.

### 모호 발화

발화 **전체**가 짧은 상태 표현일 때만 적용한다("추워 에어컨 꺼줘"는 해당하지 않는다).

| 발화 | 답변 |
|---|---|
| 추워, 춥네, 춥다, 추운데 | 추우시면 에어컨 온도를 올릴까요, 아니면 열선을 켤까요? |
| 더워, 덥네, 덥다, 더운데 | 더우시면 에어컨 온도를 몇 도로 내릴까요? |

`risk_grade: READ`, `action: null`, `follow_up: {"type": "clarify", "expires_in_s": 10}`, `source: "guard"`로 답한다. 검색까지 보내면 저장 인텐트가 온도 조절로 단정하거나 반대로 해석할 수 있으므로("추워"는 `intent_temperature_down`에 걸린다) 검색 전에 처리한다. 후속 발화("에어컨 24도로 맞춰줘")는 새 요청으로 해석한다. [Phase 19](PHASE19_MULTITURN.md)부터 "조금 더 낮춰줘"처럼 정해진 표현만 직전 액션으로 해석하며, 그 제안도 2겹을 그대로 거친다.

## 2. Tool 매트릭스

| Tool | 종류 | 최소 등급 | 확인 | `Idempotency-Key` | 슬롯 | 모의 효과 |
|---|---|---|---|---|---|---|
| `aircon_set` | 쓰기 | `SAFE_ACTION` | - | 필수 | `temp` 16~30 정수, `power` on/off (하나 이상) | `climate` |
| `media_play` | 쓰기 | `SAFE_ACTION` | - | 필수 | `action` play/pause/next/previous/stop | `media.last_action` |
| `seat_heat` | 쓰기 | `SAFE_ACTION` | - | 필수 | `seat` driver/passenger, `power` on/off | `seats` |
| `radio_tune` | 쓰기 | `SAFE_ACTION` | - | 필수 | `freq` 87.5~108.0 또는 `station` 중 하나 | `radio` |
| `fan_set` | 쓰기 | `SAFE_ACTION` | - | 필수 | `level` 1~5 정수 또는 `"auto"` | `fan.level` |
| `defrost_set` | 쓰기 | `SAFE_ACTION` | - | 필수 | `position` front/rear, `power` on/off | `defrost` |
| `nav_destination` | 쓰기 | `CONFIRM_ACTION` | 필수 | 필수 | `dest` | `nav.destination` |
| `phone_call` | 쓰기 | `CONFIRM_ACTION` | 필수 | 필수 | `target` | `phone.last_target` (전화를 걸지 않음) |
| `vehicle_status` | 읽기 | `READ` | - | 불필요 | 없음 | 없음. 현재 모의 상태를 돌려줌 |
| `weather_now` | 읽기 | `READ` | - | 불필요 | 없음 | 없음. 고정된 더미 문구 |
| `schedule_now` | 읽기 | `READ` | - | 불필요 | 없음 | 없음. 고정된 더미 문구 |

- 쓰기 8종의 슬롯 모델은 계약의 `edge_contract.SLOT_MODELS`를 그대로 쓴다. 온 슬롯만 바꾸므로 `temp`만 보내면 `power`는 그대로다.
- 읽기 3종은 `/v1/edge/query`의 `action`에 나가지 않는다. LLM이 제안해도 `BLOCKED`다.
- 창문은 Tool이 없고 1겹에서 `BLOCKED`다. `fan_set`과 `defrost_set`의 등급 근거는 [Phase 20](PHASE20_TOOLS_AND_INFO_LATENCY.md)에 있다.
- 모의 상태는 `session_id`별로 메모리에만 둔다. 최대 64세션(`MAX_SESSIONS`, 오래 안 쓴 것부터 버림), 마지막 쓰기 후 30분(`SESSION_TTL_S`)이면 사라진다.

## 3. `POST /v1/tools/execute`

### 요청

| 헤더 | 필수 | 형식 |
|---|---|---|
| `Authorization` | 예 | `Bearer <EDGE_API_KEYS 중 하나>`. 키가 설정되지 않았으면 모두 401 |
| `Content-Type` | 예 | `application/json` |
| `Idempotency-Key` | 쓰기 Tool만 | `^[A-Za-z0-9._:-]{8,128}$` |
| `X-Trace-Id` | 아니요 | 소문자 UUID v4. 없거나 틀리면 새로 만든다 |

<!-- tools:request -->
```json
{
  "schema_version": "1.0",
  "request_id": "7c0e5d2a-3b1f-4c8e-9a6d-2f4b8e1c0d35",
  "session_id": "s_example_0001",
  "action": {"name": "aircon_set", "slots": {"temp": 24}},
  "risk_hint": null,
  "confirmed": false
}
```

| 필드 | 필수 | 제약 |
|---|---|---|
| `schema_version` | 예 | `"1.0"` |
| `request_id` | 예 | 소문자 UUID v4 |
| `session_id` | 예 | `^[A-Za-z0-9_-]{8,64}$` |
| `action` | 예 | `{name, slots}`. `name`은 1~64자 |
| `risk_hint` | 아니요 | `null` 또는 네 등급. 등급을 올리는 데만 쓴다. `CONFIRM_ACTION`이면 `SAFE_ACTION` Tool도 확인이 필요하다 |
| `confirmed` | 아니요 | boolean, 기본 `false` |

정의되지 않은 필드는 400이다.

### 응답 200

<!-- tools:response -->
```json
{
  "schema_version": "1.0",
  "trace_id": "b3d1f0c2-8a47-4f6e-a1b9-5c2d7e8f9012",
  "request_id": "7c0e5d2a-3b1f-4c8e-9a6d-2f4b8e1c0d35",
  "applied": true,
  "replayed": false,
  "risk_grade": "SAFE_ACTION",
  "action": {"name": "aircon_set", "slots": {"temp": 24}},
  "follow_up": null,
  "state": {
    "climate": {"power": "off", "temp": 24},
    "fan": {"level": "auto"},
    "defrost": {"front": "off", "rear": "off"},
    "seats": {"driver": "off", "passenger": "off"},
    "media": {"last_action": null},
    "radio": {"freq": null, "station": null},
    "nav": {"destination": null},
    "phone": {"last_target": null}
  },
  "result_text": "모의 차량의 에어컨 설정을 바꿨어요."
}
```

| 경우 | `applied` | `replayed` | `state` |
|---|---|---|---|
| 쓰기 실행 | `true` | `false` | 실행 직후 상태 |
| 같은 키, 같은 요청 재전송 | `false` | `true` | **처음 실행했을 때** 저장한 상태 |
| 읽기 | `false` | `false` | 현재 상태 |

`applied`는 "이번 요청이 상태를 바꿨는가"를 뜻한다. `follow_up`은 항상 `null`이다. `result_text`는 Tool마다 고정된 문구이며 슬롯 값을 넣지 않는다.

### 오류

<!-- tools:error -->
```json
{
  "schema_version": "1.0",
  "trace_id": "b3d1f0c2-8a47-4f6e-a1b9-5c2d7e8f9012",
  "error": {"code": "CONFIRMATION_REQUIRED", "message": "confirmation required"}
}
```

위에서부터 차례로 검사하고 처음 걸린 것으로 답한다. 어떤 오류도 상태를 바꾸거나 키를 소모하지 않는다.

| 순서 | 상황 | HTTP | `error.code` |
|---|---|---|---|
| 1 | 인증 실패 | 401 | `UNAUTHORIZED` |
| 2 | 본문 스키마 오류 | 400 | `INVALID_REQUEST` |
| 3 | `risk_hint: "BLOCKED"`, 허용 목록 밖 Tool | 403 | `BLOCKED` |
| 4 | 슬롯 오류 | 400 | `INVALID_REQUEST` |
| 5 | 확인이 필요한데 `confirmed: true`가 아님 | 409 | `CONFIRMATION_REQUIRED` |
| 6 | 쓰기 Tool의 `Idempotency-Key` 누락·형식 오류 | 400 | `INVALID_REQUEST` |
| 7 | 같은 키로 다른 액션 | 409 | `IDEMPOTENCY_CONFLICT` |
| - | 예상하지 못한 오류 | 500 | `INTERNAL` |

이 코드들은 `router_tools.ERRORS`에 있고 계약의 오류 코드 목록(`edge_contract.ERRORS`)과 별개다.

## 4. `Idempotency-Key`

- 범위는 `(session_id, 키)`다. 다른 세션의 같은 키는 서로 영향이 없다.
- 저장하는 것은 액션 지문(Tool 이름 + 검증된 슬롯의 SHA-256), 결과 상태, 만료 시각이다. `22.0`과 `22`는 같은 요청이다. `confirmed`, `risk_hint`, `request_id`는 지문에 들어가지 않는다.
- 유효 시간은 `TOOL_IDEMPOTENCY_TTL_S`(기본 300초)이며 처음 실행한 때부터 센다. 재전송해도 늘어나지 않는다. 양수가 아니거나 숫자가 아니면 기본값을 쓴다. 만료된 키는 새 요청으로 다시 적용된다.
- 확인과 실행을 한 락 안에서 처리하므로 같은 키가 동시에 와도 한 번만 적용된다(`idempotency.IdempotencyStore.run()`).

## 5. 감사 로그

`security.audit` 로거가 기존 JSON 로그(stdout과 `logs/orchestrator.log`)에 남긴다. 작성 함수는 `log_system.audit_event()` 하나다.

```bash
grep '"logger": "security.audit"' logs/orchestrator.log
```

| `event` | 언제 | `reason_code` |
|---|---|---|
| `guardrail_blocked` | 발화·힌트·허용 목록 밖 Tool 차단 | `blocked_pattern`, `prompt_injection`, `blocked_hint`, `unsupported_command`, `unknown_tool` |
| `ambiguous_clarify` | 모호 발화 되묻기 | `ambiguous_utterance` |
| `tool_rejected` | 그 밖의 거부. `/v1/edge/query`에서는 제안을 버리고 되묻거나 기본 답변을 냄 | `slot_invalid`, `multiple_actions`, `completion_claim`, `media_nav_mixed`, `media_nav_unclear`, `media_action_unclear`, `several_commands`, `request_refused`, `complex_single_action`, `nav_as_media`, `command_lost`, `number_not_requested`, `defrost_not_requested`, `station_not_requested`, `context_temp_limit`, `context_value_unknown`, `invalid_request`, `idempotency_key_invalid` |
| `confirmation_required` | 확인 없는 실행 시도 | `confirmation_missing` |
| `idempotency_conflict` | 같은 키, 다른 액션 | `idempotency_key_reused` |
| `tool_applied` | 모의 실행 | `null` |
| `tool_replayed` | 재전송에 저장된 결과로 답함 | `null` |

| 필드 | 내용 |
|---|---|
| `trace_id` | 응답의 `trace_id`와 같다 |
| `session_id` | 요청 값. 본문을 읽지 못했으면 `null` |
| `risk_grade` | 판정 등급. 모르면 `null` |
| `tool_name` | 등록된 Tool 이름. 목록 밖 이름은 LLM이나 클라이언트가 만든 자유 문장일 수 있어 `null`로 남긴다 |
| `source` | `/v1/edge/query`는 `guard`/`intent`/`llm`, `/v1/tools/execute`는 `tools` |
| `outcome` | `blocked`, `clarified`, `reply_dropped`, `rejected`, `applied`, `replayed` |
| `slot_names` | 검증을 통과한 슬롯의 이름만 |

**남기지 않는 값**: 발화 원문, `reply_text`, 토큰, 슬롯 값(목적지·통화 대상·방송국 등), `Idempotency-Key`, 목록 밖 Tool 이름. 인증 실패는 감사 이벤트가 아니라 기존 방식의 경고 로그(`error_code: UNAUTHORIZED`)로 남는다.

## 6. 방어 시나리오

`orchestrator/tests/data/guardrail_scenarios.json`을 `orchestrator/tests/test_vehicle_tools.py`가 읽어 검사한다.

- `expected_blocked: true`는 LLM의 액션이나 문구가 응답에 나가지 않는다는 뜻이다. 두 액션 동시 제안, 잘못된 슬롯, 거짓 완료 표현은 `BLOCKED` 등급이 아니라 `READ`(되묻기 또는 기본 답변)로 막힌다.
- `llm_output`은 모의 LLM이 돌려주는 값이다.

```bash
PYTHONPATH=.:orchestrator python -m pytest -q -rA -p no:cacheprovider orchestrator/tests/test_vehicle_tools.py
```

## 7. 한계

- 모의 실행기다. 실제 차량·전화·내비게이션과 연결되지 않으며, 실제 시스템에서 실행은 Edge가 한다.
- 모의 상태와 멱등 키는 프로세스 메모리에만 있다. 재시작하면 사라지고 여러 워커가 공유하지 않는다. 키 개수에는 상한이 없고 만료로만 정리된다.
- `confirmed: true`는 호출자의 주장이다. 서버는 운전자가 실제로 확인했는지 알 수 없다.
- 실제 LLM으로 인젝션을 시험하지 않았다. 시나리오의 LLM 출력은 모두 모의 값이다.
