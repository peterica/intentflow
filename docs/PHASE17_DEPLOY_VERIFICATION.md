# Phase 17: v1.0.0 배포 검증과 장애 리허설

> 관련 이슈: #60. 명령은 저장소 루트에서 실행한다. 서버 운영 전반은 [OPERATIONAL_RUNBOOK.md](OPERATIONAL_RUNBOOK.md)를 본다. **운영 서버에는 아직 실행하지 않았고, 텔레그램으로 실제 메시지를 보내지도 않았다.** 확인한 범위는 [5절](#5-확인한-것과-확인하지-않은-것)에 있다.

## 1. 순서

```bash
docker compose up -d --build                  # 런북 1절
make reseed                                   # 계획만 표시
VDB_HOST=http://localhost make reseed ARGS="--apply --smoke"
make preflight                                # FAIL이 0이어야 한다
```

`.venv`가 필요하다(`make venv && make deps`). `.env`의 `VDB_HOST`가 `http://weaviate`면 컨테이너 밖에서는 통하지 않으므로 위처럼 바꿔 준다.

## 2. 사전 점검: `make preflight`

`.env`와 환경변수, 임베딩 차원, 컨테이너 상태를 읽기만 한다. 한 줄에 하나씩 `PASS`·`WARN`·`FAIL`·`SKIP`(확인하지 못함)을 출력한다.

| 항목 | FAIL | WARN | SKIP |
|---|---|---|---|
| `EDGE_LLM_MAX_IN_FLIGHT` | 음수, 정수가 아님 | | |
| `EDGE_API_KEYS`, `VOICE_API_KEYS` | | 비었거나 쓸 키가 없음 | |
| `LLM_PROVIDER`·`LLM_MODEL`·`LLM_BASE_URL` | 모르는 provider, 빈 모델, 잘못된 주소 | Ollama가 아님, 주소가 `localhost` | |
| `VDB_*`, `EMB_MODEL_NAME` | 쓸 수 없는 값 | | |
| 모델 차원, 저장된 벡터의 차원 | 768이 아님 | | 모델을 받지 않았거나 Weaviate·인텐트가 없음 |
| `EMB_DIM`(`/config` 표시용) | 정수가 아님 | 실제 차원과 다름 | |
| `weaviate`, `orchestrator` | 없음, `healthy`가 아님 | | Docker가 없음 |
| `ollama`, 모니터링 3종 | | 있지만 정상이 아님 | 없음 |

- 종료 코드는 FAIL이 있으면 1, 없으면 0이다(`make`는 2로 바꿔 끝난다). 경고도 실패로 보려면 `make preflight ARGS=--strict`.
- **SKIP은 통과가 아니다.** 종료 코드에 영향을 주지 않으므로 마지막 줄의 개수를 본다.
- `--dry-run`이 기본이라 아무것도 바꾸거나 띄우거나 내려받지 않는다. `--no-dry-run`은 임베딩 모델(약 420MB)이 없을 때 내려받는 것만 허용한다.
- 키는 개수만 표시한다. 값이 잘못됐을 때는 변수 이름만 표시하고, 주소의 계정·경로와 Docker의 오류 원문은 표시하지 않는다.
- 셸에 같은 이름의 변수가 있으면 앱처럼 셸 값을 쓰고, `.env`와 다르면 경고한다. 컨테이너는 셸 값을 보지 않는다.
- 모니터링 서비스에는 healthcheck가 없어 실행 중인지만 본다.

## 3. 인텐트 재적재: `make reseed`

| 명령 | 하는 일 |
|---|---|
| `make reseed` | 8개 파일의 28개 인텐트·149개 발화를(Phase 20부터) 세고 대상 컬렉션을 보여 준다. 접속하지 않는다 |
| `make reseed ARGS="--apply --smoke"` | 컬렉션 이름을 입력받아 확인한 뒤 **지우고** 다시 넣고, 검사한다 |
| `make reseed ARGS="--smoke"` | 지금 저장된 인텐트를 검사만 한다 |

- 개수가 28/149가 아니거나, 모델이 768차원이 아니거나, Weaviate에 닿지 않으면 지우기 전에 멈춘다. 인텐트 파일을 바꾸면 `scripts/reseed_intents.py`의 기대 개수도 함께 고친다.
- 적재할 때마다 먼저 지우므로 두 번 실행해도 중복되지 않는다. **지운 뒤 적재가 끝날 때까지는 저장 인텐트가 답하지 못한다.** 도중에 실패하면 다시 실행한다.
- 자동화에서는 `--yes`로 확인을 생략한다. 터미널이 아닌데 `--yes`가 없으면 지우지 않는다.
- 스모크는 API와 같은 검색(`VectorSearchEngine.search`와 `query_text`)으로 등록 발화 149개가 모두 1위이고 0.85 이상인지, "더워"·"반갑습니다"·"요일"이 제 인텐트를 찾는지 본다. 하나라도 어긋나면 종료 코드 1이다. Phase 16 이전에 적재한 서버는 "더워"에서 실패하므로 `--apply`가 필요하다.

## 4. 장애 리허설

운영 서버가 아닌 로컬에서 한다. Weaviate를 띄우고 인텐트를 적재한 상태에서 시작한다.

```bash
export EDGE_KEY=rehearsal-only                # 연습용 값
VDB_HOST=http://localhost EDGE_API_KEYS=$EDGE_KEY LLM_BASE_URL=http://localhost:11435 make run

# 다른 터미널 (EDGE_KEY도 다시 export). 발화를 인자로 받는다
ask() {
  curl -s -w '\n%{http_code} %{time_total}s\n' http://localhost:8000/v1/edge/query \
    -H "Authorization: Bearer $EDGE_KEY" -H 'Content-Type: application/json' \
    -d '{"schema_version":"1.0","request_id":"7c0e5d2a-3b1f-4c8e-9a6d-2f4b8e1c0d35",
         "session_id":"s_example_0001","utterance":"'"$1"'","escalation_reason":"unknown",
         "edge_intent":"unknown","edge_confidence":0.3,"network_state":"ONLINE","deadline_ms":2000}'
}
ask "음악 틀어줘"                              # source가 intent일 때까지 반복한다
```

**예열을 먼저 끝낸다.** 기동 직후에는 임베딩 모델을 불러오느라 검색이 실패한다. 이때 LLM까지 실패하면 기본 안내가 아니라 503 `UNAVAILABLE`이 나와 아래 결과와 달라진다.

로그는 `logs/orchestrator.log`(컨테이너는 `orchestrator/logs/orchestrator.log`)에서 응답의 `trace_id`로 찾는다.

### 4.1 Ollama 다운

1. 11435 포트에 아무것도 띄우지 않은 채 요청한다. 실제 Ollama로 연습하려면 `LLM_BASE_URL`을 그 주소로 두고 Ollama만 내린다(호스트는 `ollama serve` 종료, compose는 `docker compose --profile ollama stop ollama`).
2. 기대 응답:

   | 요청 | 결과 |
   |---|---|
   | `ask "타이어 공기압 경고등이 뭐야"` | 200, `degraded: true`, `source: "default"` |
   | `ask "음악 틀어줘"` | 200, `degraded: false`, `source: "intent"` |

3. 로그: `Edge LLM call failed`의 `error_type`이 `LLMProviderError`, 바로 앞 `LLM generation failed`에 `ConnectError`.
4. 복구: Ollama를 다시 띄운다. API는 재시작하지 않는다. 연습에서는 `python3 scripts/slow_ollama.py --delay 0`. 첫 번째 요청이 `source: "llm"`, `degraded: false`로 돌아오면 끝이다. 실제 Ollama는 모델을 올리는 동안 몇 번 더 기본 안내가 나올 수 있다.

### 4.2 타임아웃과 과부하

`scripts/slow_ollama.py`는 정해진 시간 뒤에 답하는 가짜 Ollama다. 모델도 외부 요청도 없다.

```bash
python3 scripts/slow_ollama.py --delay 3      # 11435 포트, 다른 터미널에서
ask "타이어 공기압 경고등이 뭐야"                # 한 건
for i in 1 2 3 4; do ask "타이어 공기압 경고등이 뭐야" & done; wait   # 동시 4건
```

| 상황 | 기대 결과 | 로그 |
|---|---|---|
| 한 건 | 1.2초 상한에서 끊고 200, `degraded: true`, `source: "default"` | `Edge LLM call failed`, `error_type`은 `TimeoutError` 또는 `LLMTimeoutError` |
| 동시 4건 (`EDGE_LLM_MAX_IN_FLIGHT=2`) | 모두 200과 기본 안내. 2건은 약 1.2초, 넘친 2건은 LLM을 부르지 않고 바로 | 넘친 요청은 `Edge LLM busy`, `in_flight: 2`. `edge_llm_busy_total`이 2 늘어난다 |

HTTP 오류는 없어야 한다. 복구는 가짜 서버를 `--delay 0`으로 다시 띄워 `source: "llm"`을 확인한다. 실제 서버에서 과부하가 이어질 때의 판단은 런북 5절의 `EdgeLlmOverBudget`을 따른다.

### 4.3 인증 실패와 깨진 본문

```bash
URL=http://localhost:8000/v1/edge/query
curl -si $URL -X POST -H 'Authorization: Bearer wrong' -d '{}'
curl -si $URL -X POST -d '{}'
curl -si $URL -X POST -H "Authorization: Bearer $EDGE_KEY" -H 'Content-Type: application/json' -d '{'
```

| 요청 | 결과 |
|---|---|
| 잘못된 키, 키 없음 | 401, `WWW-Authenticate: Bearer`, `error.code`는 `UNAUTHORIZED` |
| 깨진 본문 | 400, `error.code`는 `INVALID_REQUEST` |

인증을 본문보다 먼저 검사하므로 키가 틀리면 본문이 깨져도 401이다. 코드 표는 [런북 7절](OPERATIONAL_RUNBOOK.md#7-계약-오류-코드)에 있다. 로그는 `Edge query rejected`의 `error_code`다. 모든 기기가 401이면 `make preflight`의 `EDGE_API_KEYS`를 본다. 복구는 올바른 키로 200을 받는 것이다.

### 4.4 Alertmanager 텔레그램 메시지

**실제 토큰을 쓰지 않는다.** 네트워크를 끊은 컨테이너(`--network none`)에서 더미 값으로 `start.sh`를 실행하고, 같은 이미지의 `amtool`로 메시지를 만든다. 아래 더미 알림을 `/tmp/alerts.json`으로 저장한다.

<!-- telegram:payload -->
```json
{
  "receiver": "telegram",
  "status": "firing",
  "alerts": [
    {
      "status": "firing",
      "labels": {"alertname": "IntentflowApiDown", "severity": "critical"},
      "annotations": {"description": "<dummy_1> not reached for 2 minutes."}
    },
    {
      "status": "resolved",
      "labels": {"alertname": "EdgeQuerySlow", "severity": "warning"},
      "annotations": {"description": "P95 latency is 1.8s."}
    }
  ],
  "groupLabels": {},
  "commonLabels": {},
  "commonAnnotations": {},
  "externalURL": "http://localhost:9093"
}
```

```bash
docker run --rm --network none --entrypoint /bin/sh \
  -v "$PWD/monitoring/alertmanager:/etc/alertmanager:ro" -v /tmp/alerts.json:/alerts.json:ro \
  -e ALERT_TELEGRAM_BOT_TOKEN=000000:dummy -e ALERT_TELEGRAM_CHAT_ID=-1000000000001 \
  prom/alertmanager:v0.26.0 -c '
    /bin/sh /etc/alertmanager/start.sh 2>/tmp/log & sleep 3
    grep start.sh: /tmp/log
    ls -l /tmp/telegram_bot_token
    grep chat_id: /tmp/alertmanager.yml
    echo "token in log or config: $(cat /tmp/log /tmp/alertmanager.yml | grep -c 000000:dummy)"
    amtool check-config /tmp/alertmanager.yml | head -1
    text=$(sed -n "/message: |-/,/{{ end }}/p" /tmp/alertmanager.yml | sed "1d;s/^          //")
    amtool template render --template.glob="/none*" --template.data=/alerts.json --template.text="$text"'
```

기대 출력(파일 날짜는 다르다):

```text
start.sh: receiver=telegram
-rw-------    1 nobody   nobody          12 … /tmp/telegram_bot_token
        chat_id: -1000000000001
token in log or config: 0
Checking '/tmp/alertmanager.yml'  SUCCESS
[firing] critical: IntentflowApiDown
<dummy_1> not reached for 2 minutes.
[resolved] warning: EdgeQuerySlow
P95 latency is 1.8s.
```

`receiver`가 `telegram`이 아니거나 로그에 `Telegram is off`가 있으면 두 값과 채팅 ID 형식(정수)을 확인한다. 실제 전송은 런북 5절의 "텔레그램으로 바꾸기" 6번에서 사람이 확인한다.

### 4.5 롤백

리허설은 저장된 데이터를 바꾸지 않는다. 연습용 `make run`과 가짜 서버를 끄면 끝이다. 배포 자체를 되돌릴 때는 [런북 9절](OPERATIONAL_RUNBOOK.md#9-롤백)을 따른다. 인텐트를 이전 내용으로 되돌리려면 그 커밋의 `orchestrator/intents`로 다시 적재한다. 코드만 되돌리면 저장된 인텐트는 그대로다.

## 5. 확인한 것과 확인하지 않은 것

2026-12-29, Mac 한 대에서 실제 임베딩 모델과 임시 Weaviate 컨테이너로 한 번씩 확인했다.

| 항목 | 결과 |
|---|---|
| 컬렉션이 없는 상태에서 `--apply` | 25개 저장 |
| 바로 다시 `--apply --smoke` | 25개 그대로, 133/133, 세 발화 일치 |
| "더워"를 Phase 16 이전 위치로 되돌리고 `--smoke` | 132/133, 종료 코드 1 |
| 저장된 벡터와 모델의 차원 | 둘 다 768 |
| 가짜 Ollama 3초 지연, 한 건씩 3회 | 200, 기본 안내, 1.25~1.27초 |
| 같은 조건에서 동시 4건 | 모두 200, 기본 안내. 0.11초 2건, 1.31~1.32초 2건 |
| LLM 서버를 내림 | 200, 기본 안내. 저장 인텐트는 정상 답변 |
| 예열 전 요청(LLM도 응답 없음) | 503 `UNAVAILABLE` |
| 텔레그램 메시지(4.4절) | 기대 출력과 같음 |

확인하지 않은 것: 운영 서버, Linux, compose로 띄운 전체 구성에서의 `make preflight` 통과, 실제 Ollama를 내렸다 올리는 연습, 텔레그램 실제 전송.

자동 테스트는 `test_phase17_preflight.py`, `test_phase17_reseed.py`, `test_phase17_rehearsal.py`다. Weaviate·모델·Docker 없이 CI에서 돈다. 테스트는 Alertmanager 템플릿을 이 메시지에 쓰인 문법만 아는 작은 렌더러로 만들므로, 템플릿을 바꾸면 4.4절의 `amtool`로도 확인한다.
