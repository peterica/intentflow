# IntentFlow 운영 런북

> 로컬 또는 단일 서버의 Docker Compose 기준이다. **운영 서버나 공개 URL은 아직 없다.** 구조는 [ARCHITECTURE.md](ARCHITECTURE.md)를 본다.

## 1. 빠른 시작

```bash
cp .env.sample .env
openssl rand -hex 32          # 나온 값을 .env의 EDGE_API_KEYS=에 넣는다
docker compose up -d --build  # weaviate, orchestrator (이미지가 이미 있으면 make up)
make health                   # jq 필요
```

앱만 로컬에서 실행하려면:

```bash
make venv && make deps
make run                      # uvicorn, 8000 포트, --reload
```

로컬 실행에서는 `.env`의 `VDB_HOST`를 `http://localhost`로 바꾼다. 기본값 `http://weaviate`는 compose 네트워크 안에서만 통한다.

### 인텐트 적재

**`make seed`는 스텁이다.** `intents/importer.py`는 파일을 검사하고 목록만 출력하며 Weaviate에 아무것도 넣지 않는다. 적재하지 않으면 모든 발화가 LLM으로 넘어간다.

실제로 넣으려면 Weaviate를 띄우고 저장소 루트에서 아래를 실행한다. 컬렉션 이름을 입력해 확인하면 **컬렉션을 통째로 지우고** 다시 넣은 뒤, 모든 등록 발화가 제 인텐트를 찾는지 검사한다. 인자 없이 `make reseed`만 실행하면 계획만 보여 준다.

```bash
VDB_HOST=http://localhost make reseed ARGS="--apply --smoke"
```

`now in the collection: 28`과 `149/149`가 나오면 정상이다. 처음에는 임베딩 모델(약 420MB)을 내려받는다. 두 번 실행해도 중복되지 않는다. `orchestrator/intents/*.yaml`의 발화를 바꿨을 때와 "더워"를 옮긴 Phase 16 이전에 적재한 서버도 다시 적재한다. **Phase 20에서 인텐트 3개(바람 세기, 성에 제거, 일정)와 발화 16개가 늘었으므로 이전에 적재한 서버는 모두 다시 적재한다.** 옵션과 실패할 때의 동작은 [PHASE17_DEPLOY_VERIFICATION.md](PHASE17_DEPLOY_VERIFICATION.md) 3절에 있다.

벡터의 차원은 `EMB_MODEL_NAME`의 모델이 정한다(기본 모델은 768). `EMB_DIM`은 `/config` 표시용이다. 모델을 바꾸면 컬렉션을 지우고 다시 적재한다. 차원이 다른 채로 검색하면 오류가 나고 응답은 `degraded`가 된다.

### LLM

기본 `docker compose up -d`에는 Ollama가 뜨지 않고 모델도 받지 않는다. 아래 둘 중 하나를 고르고 `.env`의 `LLM_BASE_URL`을 맞춘다. 컨테이너 안의 `localhost`는 컨테이너 자신이므로 쓰지 않는다. 두 방법 모두 11434 포트를 쓰므로 함께 띄우면 뒤에 띄운 쪽이 실패한다.

**호스트 Ollama** (Mac에서 권장. GPU를 쓴다)

```bash
ollama serve                       # 다른 터미널에서
ollama pull qwen2.5:3b-instruct    # 1.9GB, 처음 한 번
# .env: LLM_BASE_URL=http://host.docker.internal:11434
```

**compose 프로파일** (Mac의 Docker에서는 GPU를 쓰지 못한다)

```bash
docker compose --profile ollama up -d
docker compose --profile ollama exec ollama ollama pull qwen2.5:3b-instruct
# .env: LLM_BASE_URL=http://ollama:11434
```

모델은 `ollama-data` 볼륨에 남는다. 내릴 때도 `--profile ollama`를 붙인다. `docker compose --profile ollama down -v`는 모델까지 지운다.

Docker Desktop(arm64)의 컨테이너에서 두 주소로 응답을 받는 것까지 확인했다. 프로파일 컨테이너에서 7B 추론, orchestrator 이미지를 포함한 compose 전체 연결, Linux 호스트는 확인하지 않았다. Linux에서는 `host.docker.internal`이 기본으로 없으므로 `extra_hosts`가 필요할 수 있다.

기본 모델은 `qwen2.5:3b-instruct`다. **이미 `.env`에 `LLM_MODEL`이 있으면 그 값이 쓰이므로** 3B로 바꾸려면 직접 고쳐야 한다. `LLM_MODEL=qwen2.5:7b-instruct`로 7B를 쓸 수 있지만, M1 Pro(16GB)에서는 1.2초 상한을 거의 지키지 못해 `/v1/edge/query`의 LLM 답변 대부분이 기본 안내로 바뀐다([실측](PHASE6_MODEL_BUDGET.md)). 3B는 확인 없이 실행되는 동작을 잘못 고를 때가 있다([실측](PHASE7_UNCONFIRMED_ACTIONS.md)). `network_state`가 `DEGRADED`인 요청은 LLM을 부르지 않는다.

Ollama가 없어도 앱은 동작하며, 저장 인텐트에 없는 발화에는 기본 안내로 답한다.

#### 원격 Ollama 2단 폴백 (선택 설정, 배포 후 별도 검증)

저장 인텐트가 먼저 답하고, 필요한 경우에만 Ollama를 호출한다. 맥북이 잠자거나 연결할 수 없으면 기존 안내 문구로 답한다. 검색도 실패했다면 기존 `UNAVAILABLE` 오류를 낸다. 사설망 접속과 잠자기 동작은 아직 실기기에서 검증하지 않았다.

Ollama를 실행하는 기기에서 Tailscale Serve의 TCP 전달을 켜는 절차는 다음과 같다. `funnel`은 사용하지 않는다. 현재 Serve 설정을 먼저 확인하고, 해제할 때 `reset`이 다른 전달 설정도 지우는지 확인한다.

```bash
tailscale serve status
tailscale serve --bg --tcp 11434 tcp://127.0.0.1:11434
tailscale serve status
# 해제할 때: tailscale serve reset
```

API 기기의 `.env`에 `LLM_BASE_URL=http://<Ollama 기기의 tailnet IP>:11434`를 설정한다. IP 값은 저장소나 PR에 넣지 않는다. 현재 접근 범위는 사용자의 tailnet 전체이며, 좁은 ACL은 안정화 후 별도로 검토한다. 코드가 포함된 배포에는 `docker compose up -d --build orchestrator`가 필요하다.

`LLM_CONNECT_TIMEOUT`(초)은 연결에만 적용하며 요청 전체 한도를 넘지 않는다. `LLM_BREAKER_FAILURES=2`와 `LLM_BREAKER_COOLDOWN_S=30`을 지정하면 연속 접속 실패 또는 HTTP 5xx 뒤 호출을 잠시 건너뛴다. 대기 후 한 건만 시험하고 성공하면 닫는다. 느린 응답의 읽기 타임아웃은 실패 횟수에 넣지 않는다. 모든 새 설정은 선택이며, `LLM_BREAKER_FAILURES` 기본값 `0`은 브레이커 비활성이다. `LLM_KEEP_ALIVE`를 설정하지 않으면 Ollama 기본값을 그대로 쓰며 요청에 보내지 않는다. `make preflight`로 설정 형식을 확인한다.

### 세션 문맥

"조금 더 낮춰줘", "다음 곡", "아까 그거 취소해" 같은 후속 발화는 같은 `session_id`의 직전 액션으로 해석한다([규칙](PHASE19_MULTITURN.md)).

| 환경변수 | 기본 | 뜻 |
|---|---|---|
| `EDGE_SESSION_TTL_S` | `60` | 마지막 액션 뒤 문맥을 보관하는 시간(초). `0`이면 문맥을 쓰지 않는다. 음수나 숫자가 아닌 값이면 앱이 시작하지 않는다(`make preflight`가 먼저 잡는다) |

정보 답변이 1.2초를 넘기면 그때까지 끝난 문장만 답한다. 그런 요청은 `edge.query` 스팬에 `llm_partial: true`가 있고, "Edge LLM call failed" 경고(`TimeoutError` 또는 `LLMTimeoutError`)도 그대로 남는다.

후속 발화 해석이 의심되면 `0`으로 바꾸고 다시 띄운다. 그러면 모든 발화를 따로 해석한다. 문맥으로 답한 요청은 `edge.query` 스팬에 `context_follow_up`(`skip`, `adjust`, `undo`, `again`, `cancel`)이 있다. 값과 발화는 남지 않는다. `Edge context not read`나 `Edge context not kept` 경고는 문맥 처리가 실패해 문맥 없이 답했다는 뜻이다.

## 2. 포트

| 서비스 | 주소 | 기동 파일 |
|---|---|---|
| API, `/metrics` | `http://localhost:8000` | `docker-compose.yml` 또는 `make run` |
| Weaviate | `http://localhost:8080` | `docker-compose.yml` |
| Prometheus | `http://localhost:9090` | `docker-compose.monitoring.yml` |
| Grafana | `http://localhost:3000` | 〃 |
| Alertmanager | `http://localhost:9093` | 〃 |

모니터링 포트 9090·3000·9093은 기본 Compose 설정에서 `127.0.0.1`에만 바인딩된다. 같은 호스트에서 접속한다. 다른 인터페이스에 공개하려면 별도 Compose override에서 `ports: !override`로 기존 포트 목록을 교체해야 한다. `make preflight`는 컨테이너 상태만 검사하며 실제 포트 바인딩은 확인하지 않는다.

## 3. 상태 확인

```bash
curl -s http://localhost:8000/health    # 프로세스만 확인. Weaviate·LLM 상태는 알 수 없다
curl -s http://localhost:8000/config
curl -s http://localhost:8000/metrics | grep edge_
curl -s http://localhost:8080/v1/.well-known/ready -o /dev/null -w '%{http_code}\n'
```

실제 요청으로 확인한다. "시동 꺼"는 검색과 LLM 없이 `BLOCKED`로 답해야 정상이다.

```bash
curl -s http://localhost:8000/v1/edge/query \
  -H "Authorization: Bearer $EDGE_KEY" -H 'Content-Type: application/json' \
  -d '{"schema_version":"1.0","request_id":"7c0e5d2a-3b1f-4c8e-9a6d-2f4b8e1c0d35",
       "session_id":"s_example_0001","utterance":"시동 꺼","escalation_reason":"unknown",
       "edge_intent":"unknown","edge_confidence":0.3,"network_state":"ONLINE","deadline_ms":2000}'
```

로그:

```bash
docker compose logs -f orchestrator
grep <trace_id> orchestrator/logs/orchestrator.log                       # 요청 하나 추적
grep '"logger": "security.audit"' orchestrator/logs/orchestrator.log     # 차단·Tool 실행
grep '"logger": "orchestrator.trace"' orchestrator/logs/orchestrator.log # 단계별 시간
```

`make run`으로 띄웠다면 경로는 `logs/orchestrator.log`다.

## 4. API 키 관리

- `EDGE_API_KEYS`는 쉼표로 구분하고 **기기마다 하나씩** 발급한다: `openssl rand -hex 32`
- 비어 있으면 `/v1/edge/query`와 `/v1/tools/execute`가 모두 401이고, 기동할 때 경고 로그가 남는다.
- `VOICE_API_KEYS`도 쉼표 구분 Bearer 키다. 비어 있으면 로컬 웹 테스트 페이지를 위해 `/voice/infer`는 인증 없이 동작하고, 기동할 때 경고 로그가 남는다. 값은 있지만 쓸 키가 없으면(예: `,`) 401로 닫는다. 키를 설정하면 본문을 읽기 전에 인증하고, 401에 `WWW-Authenticate: Bearer`를 보낸다. 외부에 노출하기 전 키를 설정하고 `Authorization: Bearer <키>`를 보내야 한다. 기본 웹 페이지는 이 헤더를 보내지 않는다.
- **회수**: 해당 키를 `.env`에서 지우고 `docker compose up -d orchestrator`로 컨테이너를 다시 만든다. `docker compose restart`는 바뀐 `.env`를 읽지 않는다.
- **교체**: 새 키를 추가해 적용하고, 기기를 바꾼 뒤 옛 키를 지운다.
- `.env`는 커밋하지 않는다(`.gitignore`에 있음). 유출이 의심되면 바로 회수한다.

## 5. 모니터링

```bash
docker compose -f docker-compose.monitoring.yml up -d
```

- Prometheus는 호스트의 8000 포트에 뜬 API를 수집한다. `http://localhost:9090/targets`에서 `intentflow`가 `UP`인지 본다.
- Grafana에는 대시보드 4종이 자동 등록된다. 모두 앱이 내보내는 지표만 조회한다. 요청이 없으면 비율 패널은 비어 있고, `process_*`를 쓰는 CPU·메모리 패널은 API를 macOS에서 직접 띄우면 비어 있다. 장애가 아니다.
- 지표 목록과 패널·규칙의 뜻은 [METRICS_GUIDE.md](monitoring/METRICS_GUIDE.md)에 있다. 없는 지표를 조회하면 `test_monitoring_metrics.py`가 실패한다.
- 대시보드 JSON은 최상위가 대시보드 객체여야 한다. `{"dashboard": …}`로 감싸면 "Dashboard title cannot be empty" 오류로 등록되지 않는다. `test_grafana_dashboards.py`가 형식을 검사한다.
- 기본 계정(admin/admin)은 외부에 열기 전에 `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`로 바꾼다.

### 알림이 울리면

**임계값은 모두 잠정값이다.** 실제 트래픽과 SLO가 없어 계약 7.2의 시간 예산과 평가 실측에서 정했다. 근거는 가이드의 "Alerts"에 있다. 5분에 20건이 안 되면 `IntentflowApiDown`만 울린다.

| 알림 | 뜻 | 먼저 볼 것 |
|---|---|---|
| `IntentflowApiDown` | 2분째 `/metrics`를 읽지 못한다 | `GET /health`, 컨테이너 상태 |
| `EdgeServerErrors` | 500·503·504가 5%(critical 10%)를 넘는다 | System Overview의 "Edge Errors by Code", 6절 |
| `EdgeDegradedAnswers` | 기본 안내로 답한 비율이 30%(critical 60%)를 넘는다 | `EdgeLlmOverBudget`도 울리면 LLM이 느린 것이다. 아니면 LLM 연결 실패나 차량의 `DEGRADED` 요청이 많은 것이다 |
| `EdgeQuerySlow` | P95가 1.75초를 넘어 마감 2초에 가깝다 | Pipeline Performance에서 느린 단계 |
| `EdgeLlmOverBudget` | LLM 호출의 30% 이상이 1.2초를 넘는다 | Ollama의 부하와 모델 크기. 동시 요청이 겹치면 넘는다([실측](PHASE15_LLM_LATENCY.md)). `OLLAMA_NUM_PARALLEL`을 늘려도 풀리지 않는다([실측](PHASE14_PARALLEL_AND_INTENTS.md)). 제한(`EDGE_LLM_MAX_IN_FLIGHT`)에 걸려 LLM을 부르지 않은 요청은 여기 들지 않으므로 `edge_llm_busy_total`도 본다 |
| `EdgeRetrievalSlow` | 임베딩이나 벡터 검색의 P95가 150ms를 넘는다 | Weaviate 상태, API의 CPU |

직접 확인할 때 쓰는 쿼리:

| 확인할 것 | PromQL |
|---|---|
| 서버 오류 비율 | `sum(rate(edge_query_errors_total{code=~"INTERNAL\|UNAVAILABLE\|DEADLINE_EXCEEDED"}[5m])) / sum(rate(edge_query_duration_seconds_count[5m]))` |
| 코드별 오류 | `sum by (code) (increase(edge_query_errors_total[1h]))` |
| degraded 비율 | `sum(rate(edge_degraded_total[5m])) / sum(rate(edge_query_requests_total[5m]))` |
| P95 지연 | `histogram_quantile(0.95, sum by (le) (rate(edge_query_duration_seconds_bucket[5m])))` |
| 느린 단계 | `histogram_quantile(0.95, sum by (le, stage) (rate(edge_stage_duration_seconds_bucket[5m])))` |
| 차단 사유 | `sum by (reason) (increase(edge_guardrail_blocked_total[1h]))` |

### Alertmanager

`.env`의 값에 따라 컨테이너가 시작할 때 `monitoring/alertmanager/start.sh`가 설정을 고른다.

| 설정한 값 | 알림을 보내는 곳 | 설정 파일 |
|---|---|---|
| 없음 | 보내지 않는다. UI(`http://localhost:9093`)에만 보인다 | `alertmanager.no-webhook.yml` |
| `ALERT_WEBHOOK_URL` | Slack | `alertmanager.yml` |
| `ALERT_TELEGRAM_BOT_TOKEN`과 `ALERT_TELEGRAM_CHAT_ID` | 텔레그램. `ALERT_WEBHOOK_URL`이 있어도 Slack에는 보내지 않는다 | `alertmanager.telegram.yml` |

텔레그램 값이 하나만 있거나 채팅 ID가 정수가 아니면 로그에 `Telegram is off`를 남기고 Slack 또는 전송 없음으로 뜬다.

**텔레그램으로 바꾸기**

1. 텔레그램에서 `@BotFather`에게 `/newbot`을 보내 봇을 만들고 토큰을 받는다.
2. 봇을 알림 받을 그룹에 넣거나 봇과 대화를 시작하고, 아무 메시지나 보낸다.
3. 채팅 ID를 확인한다. `chat.id` 값이고 그룹이면 음수다. `@채널이름`은 쓸 수 없다. 토큰이 셸 기록에 남지 않게 입력받는다.

   ```bash
   printf 'token: '; read -rs TOKEN; echo
   printf 'url = "https://api.telegram.org/bot%s/getUpdates"' "$TOKEN" | curl -s -K - | jq '.result[].message.chat.id'
   unset TOKEN
   ```

4. `.env`에 두 값을 넣는다. 저장소에 커밋하지 않는다.
5. 컨테이너를 다시 만들고 `receiver=telegram`인지 본다.

   ```bash
   docker compose -f docker-compose.monitoring.yml up -d alertmanager
   docker logs intentflow-alertmanager 2>&1 | grep start.sh
   ```

6. 시험 알림을 보내 메시지가 오는지 확인한다. 실제 토큰으로는 아직 확인하지 않았다.

   ```bash
   docker exec intentflow-alertmanager amtool alert add TestAlert severity=warning \
     --annotation=description="시험 알림" --alertmanager.url=http://localhost:9093
   ```

되돌리려면 두 값을 비우고 5번을 다시 한다.

- Alertmanager는 설정 파일의 환경변수를 치환하지 않는다(PR #17). 그래서 토큰은 컨테이너의 `/tmp` 파일로 써서 `bot_token_file`로 넘기고, v0.26.0에는 `chat_id_file`이 없어 채팅 ID는 템플릿의 자리표시자를 바꿔 넣는다. 두 파일은 Alertmanager 사용자만 읽을 수 있다.
- 채팅 ID는 Alertmanager UI의 Status 화면에 보인다. 토큰과 Slack 주소는 보이지 않는다. 기본 설정대로 9093 포트를 루프백에만 바인딩한다.

## 6. 장애 대응

아래 증상을 일부러 만들어 보는 절차는 [PHASE17_DEPLOY_VERIFICATION.md](PHASE17_DEPLOY_VERIFICATION.md#4-장애-리허설) 4절에 있다(Ollama 다운, 타임아웃·과부하, 인증 실패, 텔레그램 메시지).

| 증상 | 원인 | 조치 |
|---|---|---|
| 기동 직후 첫 `/v1/edge/query`가 503 또는 504 | 임베딩 모델을 처음 불러오느라 마감을 넘김 | 모델 로딩이 끝난 뒤 다시 요청한다. 스팬 로그의 `retrieval.embed`가 끝났는지 본다. 자동 예열은 없다 |
| 200이지만 `degraded: true`, `source: "default"` | 요청이 `DEGRADED`(LLM을 부르지 않는 정상 동작), Ollama 미기동, 모델 없음, 시간 초과(7B에서는 흔하다) | 로그의 "Edge LLM call failed"에서 `error_type`을, "LLM generation failed"에서 원인 예외 종류와 HTTP 상태를 보고 `LLM_BASE_URL`과 Ollama를 확인한다 |
| `degraded: true`, `source: "llm"` | 검색 실패 | 로그의 "Edge retrieval failed"와 Weaviate의 ready 상태를 확인한다 |
| 503 `UNAVAILABLE` 지속 | 검색과 LLM이 모두 실패 | 위 두 항목을 확인한다. Weaviate만 살려도 저장 인텐트는 답한다 |
| 모든 발화가 LLM으로 감 | 인텐트 미적재 | `make reseed ARGS="--smoke"`로 확인하고 1절의 적재 명령을 실행한다 |
| 모든 기기가 401 | `EDGE_API_KEYS` 미설정 | 키를 넣고 컨테이너를 다시 만든다 |
| 한 기기만 401 | 키가 목록에 없음 | 목록과 `Bearer ` 형식을 확인한다 |
| `/v1/tools/execute`가 400 | 쓰기 Tool에 `Idempotency-Key` 누락·형식 오류, 또는 슬롯 오류 | 감사 로그의 `reason_code`가 `idempotency_key_invalid`, `slot_invalid`, `invalid_request` 중 무엇인지 본다 |
| `/v1/tools/execute`가 409 | 확인 없음 또는 키 재사용 | `CONFIRMATION_REQUIRED`는 확인 후 `confirmed: true`로, `IDEMPOTENCY_CONFLICT`는 새 키로 보낸다 |
| `LLM_PROVIDER=claude-cli`인데 `/v1/edge/query`가 Ollama를 부름 | 정상 동작 | CLI가 1.66~4.00초로 LLM 상한 1.2초를 넘어 일부러 우회한다(`router_edge._llm_service()`) |
| `LLM_PROVIDER=anthropic` 호출이 항상 실패 | 최신 SDK가 `temperature` 인자를 거부 | 고치지 않은 결함이다(이슈 #12, 하지 않기로 하고 닫음). `ollama`를 쓴다 |
| "지금 몇 시야"에 `{time_now}`가 그대로 나옴 | 저장 문구와 템플릿 형식 불일치 | 알려진 결함이며 고치지 않았다 |

## 7. 계약 오류 코드

`/v1/edge/query`의 오류다. Edge가 할 말까지 포함한 원문은 [EDGE_CLOUD_CONTRACT.md](EDGE_CLOUD_CONTRACT.md) §5.2에 있다.

| HTTP | 코드 | Edge 동작 | 서버에서 볼 것 |
|---|---|---|---|
| 400 | `INVALID_REQUEST` | 재전송하지 않음 | Edge의 계약 버전 |
| 401 | `UNAUTHORIZED` | Cloud 호출 중지, 로컬만 사용 | 키 설정 |
| 429 | `RATE_LIMITED` | `Retry-After` 동안 중지 | 아직 구현하지 않음 |
| 500 | `INTERNAL` | 실패로 집계 | "Edge query failed"의 `error_type` |
| 503 | `UNAVAILABLE` | 실패로 집계 | Weaviate와 LLM |
| 504 | `DEADLINE_EXCEEDED` | 늦은 응답은 버림 | 단계별 스팬 |

`/v1/tools/execute`의 코드는 [PHASE2_GUARDRAILS.md](PHASE2_GUARDRAILS.md) 3절에 있다.

## 8. 릴리스 체크리스트

`dev`와 `main`의 PR과 push에서는 GitHub Actions(`.github/workflows/ci.yml`)가 모든 테스트와 `make eval-gate`, 알림 규칙의 `promtool check rules`·`test rules`를 실행한다. 이전에 제외했던 레거시 5개 파일도 포함한다.

- [ ] **CI**: PR의 `CI` 검사가 통과했다.
- [ ] **전체 테스트**: CI와 같은 명령으로 실행하고 기준선과 비교한다.

  ```bash
  pip install -r orchestrator/requirements-dev.txt
  PYTHONPATH=.:orchestrator python -m pytest -q -rs orchestrator/tests
  ```

  Phase 12 브랜치를 Phase 11 머지(`ddb87cc`) 위에 리베이스한 뒤 로컬 Python 3.11에서 **1424 passed, 21 skipped, 0 failed, 0 errors**를 확인했다. 이전 런북의 922와 CI 주석의 914는 오래된 수치라 현재 기준선에 쓰지 않는다. 복구 전 `ddb87cc`의 제외 파일 5개를 각각 실행하면 총 **34 passed, 25 failed, 15 errors, 1 skipped**였다. `test_llm_fallback`은 SDK 모의 경로, `test_fallback_integration`은 설정·전역 서비스 모의, `test_monitoring`은 Prometheus 가족 이름·전역 레지스트리, `test_integration_b3`는 `Mock` 누락, `test_e2e_voice`는 삭제된 `llm` 속성이 원인이었다. 모두 테스트 코드만 복구했다.

  Phase 13에서는 **1431 passed, 33 skipped, 0 failed**다. 늘어난 skip 12건은 `WEAVIATE_TEST_URL`이 있어야 실행되는 `test_real_retrieval.py`다([PHASE13_LOAD_TEST.md](PHASE13_LOAD_TEST.md) 3절). Phase 14에서는 **1436 passed, 34 skipped, 0 failed**다.
- [ ] **회귀 게이트**: `make eval-gate`가 `GATE PASS`로 끝난다(CI에서도 실행한다).
- [ ] **계약 검증**: 계약 문서나 `edge_contract.py`를 바꿨다면 [EDGE_CLOUD_CONTRACT.md](EDGE_CLOUD_CONTRACT.md) §10의 스크립트를 실행한다.
- [ ] **비밀값**: 변경 내용에 키, 웹훅 주소, 개인정보가 없다.
- [ ] **PR**: `dev`를 대상으로 열고, 사람이 검토해 머지한다.
- [ ] **배포 후**: `make preflight`에 FAIL이 없고, `make reseed ARGS="--smoke"`가 통과한다([절차](PHASE17_DEPLOY_VERIFICATION.md)). 3절의 확인 명령을 실행한다. LLM이 Ollama이면 `make edge-e2e`를 서버 대상으로 실행한다([절차](PHASE18_EDGE_E2E.md)).

## 9. 롤백

```bash
git revert -m 1 <머지 커밋>             # 되돌리는 커밋을 PR로 올린다
docker compose up -d --build orchestrator
```

급하면 이전 커밋을 체크아웃해 이미지를 다시 빌드한다. 컨테이너가 하나뿐이라 교체하는 동안 요청이 끊긴다. 롤링 배포는 없다. 모의 차량 상태와 멱등 키, 세션 문맥도 사라진다.

Weaviate 데이터는 `weav-data` 볼륨에 있다. `make clean`은 이 볼륨까지 지우므로 롤백에 쓰지 않는다.

## 10. 알려진 한계

- 실제 amd64 장비, Edge 실기기와는 연결해 보지 않았다. Edge 쪽은 시뮬레이터로만 확인했다([PHASE18_EDGE_E2E.md](PHASE18_EDGE_E2E.md)). 실제 Ollama 모델은 Mac 한 대에서만 쟀다([PHASE5_OLLAMA_EVAL.md](PHASE5_OLLAMA_EVAL.md)).
- 실제 트래픽의 지연을 재지 않아 SLO가 없고, 알림 임계값은 잠정값이다.
- **동시 요청에 약하다.** Mac 한 대에서 LLM이 필요한 요청 2건이 동시에 오면 약 78%, 3건이면 약 51%만 LLM 답변을 받고 나머지는 기본 안내를 받는다([PHASE15_LLM_LATENCY.md](PHASE15_LLM_LATENCY.md)). `EDGE_LLM_MAX_IN_FLIGHT`의 기본값 2에서는 넘친 요청이 1.3초 대신 약 0.1초에 안내를 받는다. 0이면 제한이 없다. **이미 `.env`에 0이 있으면 그 값이 쓰인다.** 프로세스마다 따로 센다. 아래는 그 전 프롬프트의 측정이다. 동시 2요청부터 LLM 호출의 86% 이상이 1.2초를 넘었다. HTTP 오류는 나지 않는다. 저장 인텐트 답변은 동시 8요청에서도 유지된다([PHASE13_LOAD_TEST.md](PHASE13_LOAD_TEST.md)). `OLLAMA_NUM_PARALLEL`을 2나 4로 늘려도 동시 2요청에서 LLM 호출의 69% 이상이 1.2초를 넘고, 4는 스왑 쓰기를 일으켰다. 16GB 장비에서는 1을 유지한다([PHASE14_PARALLEL_AND_INTENTS.md](PHASE14_PARALLEL_AND_INTENTS.md)). 컨테이너로 띄운 API, 네트워크 왕복, 오래 이어지는 부하는 재지 않았다.
- 세션 문맥(`EDGE_SESSION_TTL_S`)은 프로세스 메모리에만 있다. 워커나 컨테이너를 늘리면 같은 세션의 후속 발화가 다른 프로세스로 가서 문맥 없이 해석될 수 있다. Edge가 혼자 처리한 명령은 Cloud가 모른다([PHASE19_MULTITURN.md](PHASE19_MULTITURN.md)).
- `/voice/infer`의 Bearer 인증은 `VOICE_API_KEYS`를 설정할 때만 켜진다. 발화 원문과 예외 원문은 로그·500 응답에 남기지 않는다. `/metrics`, `/config`에는 인증이 없다.
- 전체 목록은 [BLOG_PHASE4_SUMMARY.md](BLOG_PHASE4_SUMMARY.md)의 "남은 과제"에 있다.
