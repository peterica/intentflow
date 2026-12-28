# Phase 13: 실제 임베딩·Weaviate 검증과 동시 부하 측정

> 관련 이슈: #47. 임베딩, 벡터 검색, LLM이 **모두 실제 서비스**다. 스텁은 없다. 요청별 결과와 `/metrics` 스냅샷은 `orchestrator/eval/reports/phase13_load_runs.json`(3회)에 있다.

## 결론

- **동시 2요청부터 LLM이 1.2초 안에 거의 답하지 못한다.** LLM 호출의 1.2초 통과율이 하나씩 보낼 때 86~92%에서 동시 2요청에 11~14%로 떨어진다. 나머지는 기본 안내(`degraded: true`)로 답한다.
- **HTTP 오류는 576건 중 0건이다.** 부하는 오류율이 아니라 `degraded` 비율로만 드러난다.
- 저장 인텐트에 맞는 발화는 동시 8요청에서도 모두 답했고, 가장 느린 응답이 218ms였다.
- 임베딩과 검색은 동시 4요청까지 모두 예산(각 150ms) 안이다. 동시 8요청에서는 임베딩의 6~29%가 넘는다.

## 1. 조건

| 항목 | 값 |
|---|---|
| 날짜, 장비 | 2026-12-28, Apple M1 Pro 16GiB 한 대. 부하 스크립트도 같은 장비에서 실행 |
| API | 호스트에서 uvicorn 프로세스 하나, Python 3.11 |
| 임베딩 | `jhgan/ko-sroberta-multitask`(768차원), CPU |
| Weaviate | 1.41.3, Docker Desktop 컨테이너, 인텐트 25개, `INTENT_THRESH` 0.85 |
| LLM | 호스트 Ollama 0.40.16, `qwen2.5:3b-instruct` Q4_K_M, GPU 100%. `OLLAMA_NUM_PARALLEL` 1(서버 로그로 확인) |
| 요청 | `ONLINE`, `deadline_ms` 2000. 고정 발화 8개를 돌아가며 보낸다. 2개는 저장 인텐트에 맞고 6개는 LLM이 필요하다 |
| 방식 | 워커 N개가 답을 받으면 바로 다음 요청을 보낸다. 시나리오마다 48건, 3회. 순서는 1·2·4·8, 8·4·2·1, 2·8·1·4 |

측정 중 다른 앱이 떠 있었고 스왑은 약 4.4GiB가 잡혀 있었다.

## 2. 결과

범위는 3회의 최솟값~최댓값이다. 비율의 분모는 시나리오의 48건이고, "LLM 호출"만 LLM을 부른 36건이다.

| 동시 요청 | `latency_ms` p50 | p95 | max | 1.2초 통과율 | `degraded` | HTTP 오류 | LLM 호출 1.2초 통과율 |
|---|---|---|---|---|---|---|---|
| 1 (비교용) | 805~834 | 1246~1253 | 1249~1258 | 87.5~91.7% | 6.3~10.4% | 0% | 86.1~91.7% |
| 2 | 1263~1265 | 1276~1289 | 1287~1326 | 27.1~31.3% | 64.6~66.7% | 0% | 11.1~13.9% |
| 4 | 1259~1279 | 1293~1307 | 1295~1317 | 29.2% | 68.8~70.8% | 0% | 5.6~8.3% |
| 8 | 1265~1290 | 1378~1435 | 1383~1443 | 27.1% | 72.9% | 0% | 2.8% |

- "1.2초 통과율"은 응답의 `latency_ms <= 1200` 기준이다. 서버가 요청을 받은 뒤의 전체 시간이라 임베딩과 검색이 들어 있고, LLM 단계만의 상한보다 엄격하다. "LLM 호출 1.2초 통과율"은 `edge_stage_duration_seconds{stage="llm"}`의 1.2초 버킷이다.
- **통과율 27~31%의 대부분은 저장 인텐트 답변(25%)이다.** LLM이 필요한 발화만 보면 3회 합계로 동시 1요청 108건 중 93건, 2요청 6건, 4요청 6건, 8요청 3건이 통과했다.
- p95가 1.3~1.4초에서 멈추는 것은 빨라서가 아니라 1.2초에서 LLM을 끊고 기본 안내로 답하기 때문이다.

| 동시 요청 | 임베딩 평균 (ms) | 임베딩 150ms 통과율 | 검색 평균 (ms) | 검색 150ms 통과율 |
|---|---|---|---|---|
| 1 | 46~48 | 100% | 11~12 | 100% |
| 2 | 52~56 | 100% | 12 | 100% |
| 4 | 57~69 | 100% | 10~12 | 100% |
| 8 | 80~116 | 70.8~93.8% | 9~11 | 100% |

### 원인

이 Ollama는 요청을 하나씩 처리한다(`OLLAMA_NUM_PARALLEL` 1). 하나씩 보내도 LLM 단계가 평균 845~879ms라, 둘이 겹치면 뒤의 요청은 앞의 요청을 기다리다 1.2초를 넘긴다. 설정과 수치에서 나온 해석이며, 병렬 수를 늘린 비교 측정은 하지 않았다. 늘리면 요청당 속도와 메모리가 달라지므로 재 보고 정해야 한다. 이후 2와 4로 재 보니 나아지지 않았다([PHASE14_PARALLEL_AND_INTENTS.md](PHASE14_PARALLEL_AND_INTENTS.md)).

### 예열

서버를 띄운 뒤 첫 두 요청은 503 `UNAVAILABLE`, 세 번째는 기본 안내, 네 번째에 LLM이 답했다. 그래서 스크립트는 요청 한 건으로 끝내지 않고 LLM이 답할 때까지(최대 60초) 예열을 반복한다. 결과는 JSON의 `warmup`에 있다.

### 알림과의 관계

동시 2요청 이상의 `degraded` 비율은 `EdgeDegradedAnswers` critical 기준(60%)을 넘고, 동시 8요청의 임베딩 p95는 `EdgeRetrievalSlow` 기준(150ms)을 넘는다. 임계값은 바꾸지 않았다. 알림을 실제로 울려 보지는 않았다.

## 3. 실제 임베딩·Weaviate 통합 테스트

`orchestrator/tests/test_real_retrieval.py`는 `WEAVIATE_TEST_URL`이 있을 때만 실행된다. 자기 컬렉션을 만들고 지우므로 적재된 인텐트를 건드리지 않는다.

| 환경 | 결과 |
|---|---|
| 서비스 없음 (CI와 같음) | 12 skipped |
| Weaviate 1.41.3 + 실제 모델 | 12 passed |

확인하는 것: ready 응답, 컬렉션이 없을 때와 있을 때의 `health_check()`, 7개 파일 25개 인텐트 적재와 `get_stats()`, 저장된 벡터의 차원, 발화 → 기대 인텐트, 관련 없는 발화는 0건, 차원이 다른 벡터는 오류, `/v1/edge/query`의 저장 인텐트 답변.

**차원 불일치**: `EMB_DIM`은 384, 실제 모델은 768차원이다. 적재와 검색은 정상이었다. `create_schema()`는 받은 차원을 쓰지 않고 Weaviate가 처음 저장한 벡터의 차원을 따르며, `EMB_DIM`은 `/config` 표시에만 쓰인다. 런북은 모델의 차원(`embed.embedding_dim`)을 넘기도록, `.env.sample`은 768로 고쳤다. 코드의 기본값과 동작은 그대로다.

**저장된 발화도 모두 맞지는 않는다.** 인텐트 하나를 발화들의 평균 벡터로 저장하기 때문이다. 등록된 발화 127개 중 5개는 다른 인텐트가 1위였고("스킵", "뒤로", "요일" → `intent_goodbye` 등), 4개는 1위지만 0.85에 못 미쳤다. 동작 변경은 범위 밖이라 고치지 않았다. 이후 9건 중 7건을 고쳤다([PHASE14_PARALLEL_AND_INTENTS.md](PHASE14_PARALLEL_AND_INTENTS.md) 2절).

## 4. 재현

```bash
# 1. Weaviate를 띄우고 인텐트를 적재한다 (런북 1절). Ollama에 qwen2.5:3b-instruct가 있어야 한다.
WEAVIATE_TEST_URL=http://localhost:8080 PYTHONPATH=.:orchestrator \
  .venv/bin/python -m pytest -q -rs orchestrator/tests/test_real_retrieval.py

# 2. API를 띄우고, 서버와 같은 EDGE_API_KEYS로 실행한다. 약 1분 걸린다.
PYTHONPATH=.:orchestrator .venv/bin/python -m orchestrator.eval.load_test \
  --weaviate-url http://localhost:8080 --note "무엇이 실제이고 스텁인지" --out load.json
```

기본은 동시 2·4·8, 각 48건이다. `--concurrency`와 `--requests`로 바꾼다. LLM 공급자가 유료(`openai`, `anthropic`)인 서버에는 요청을 보내지 않고 끝난다.

## 5. 미측정

- 7B, 다른 장비. `OLLAMA_NUM_PARALLEL`을 늘린 경우는 이후 [PHASE14_PARALLEL_AND_INTENTS.md](PHASE14_PARALLEL_AND_INTENTS.md)에서 쟀다
- orchestrator 컨테이너로 띄운 경우(API는 호스트에서 실행했다), Linux·amd64
- 네트워크 왕복, Edge 실기기, 실제 트래픽의 발화 비율과 도착 간격
- 48건씩의 짧은 부하만 쟀다. 오래 이어지는 부하는 재지 않았다
- 부하 중 답변의 정확도
