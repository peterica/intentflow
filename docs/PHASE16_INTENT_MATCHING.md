# Phase 16: 남은 저장 인텐트 오매칭 수정

> 관련 이슈: #57. 임베딩과 Weaviate는 실제 서비스다. 근거 파일은 `orchestrator/eval/reports/phase16_*.json`에 있다. 같은 이슈의 `EDGE_LLM_MAX_IN_FLIGHT` 기본값 2는 [PHASE15_LLM_LATENCY.md](PHASE15_LLM_LATENCY.md) 6절에 있다.

## 결론

- **등록한 발화 133개가 모두 자기 인텐트를 찾는다**(전: 131개). 오매칭 0건, 1위이면서 0.85 미만 0건이다.
- 방법은 벡터가 아니라 **글자 비교를 더한 것**이다. 등록된 말과 글자가 같으면 그 인텐트를 1위(점수 1.0)로 올린다. 벡터만으로는 "반갑습니다"와 "요일"이 지금도 틀린다.
- **등록하지 않은 표현에는 효과가 없다.** 따로 써 둔 50개는 1위 일치 47개, 0.85 이상 42개로 그대로다. "반가워요"는 여전히 감사 인사(`intent_thanks`)로 답한다.
- "더워"는 `intent_temperature_up`에서 `intent_temperature_down`으로 옮겼다.
- `/v1/edge/query`의 답은 평가 세트 345건에서 하나도 달라지지 않았다(LLM을 끄고 비교).

## 1. 수정

### 등록 발화와 글자가 같으면 그 인텐트

인텐트는 발화들의 평균 벡터 하나로 저장된다([Phase 14](PHASE14_PARALLEL_AND_INTENTS.md) 2절). 짧은 말은 자기 평균보다 다른 인텐트의 평균에 가까울 수 있다. `VectorSearchEngine.search()`에 발화(`query_text`)를 함께 주면 Weaviate에서 그 말이 등록된 인텐트를 찾아 맨 앞에 둔다. `/voice/infer`와 `/v1/edge/query`가 모두 쓴다.

- 앞뒤의 공백과 `. , ! ? ~`, 대소문자는 무시한다. 음성 인식이 "반갑습니다."처럼 부호를 붙이기 때문이다. 단어 하나가 겹치는 것은 일치가 아니다.
- 저장된 인텐트의 구조, 임계값, 등록되지 않은 말의 점수는 그대로다.
- 조회가 한 번 늘어 검색의 p50이 약 6 → 9ms, p95가 약 10 → 12ms가 됐다(345건, 다른 작업과 함께 1회 측정). 검색 단계의 기준은 150ms다.

### "더워"

예시에서 지우기만 하면 `intent_temperature`(0.8521)가 1위가 되어 `/voice/infer`가 기온을 안내한다. 그래서 뜻이 맞는 `intent_temperature_down`으로 옮겼다. `/v1/edge/query`는 전과 같이 검색 전에 되묻는다(골든셋 `g037`).

| 발화 (`/voice/infer`의 검색) | 전 | 후 |
|---|---|---|
| "더워" | `intent_temperature_up` 0.8782 | `intent_temperature_down` 1.0 |
| "더워요" | `intent_temperature_up` 0.8741 | 0.85 이상 없음 (LLM으로 넘어감) |
| "반갑습니다", "반갑습니다." | `intent_thanks` 0.9044, 0.8976 | `intent_hello` 1.0 |
| "요일" | `intent_goodbye` 0.8932 | `intent_date_now` 1.0 |

## 2. 고르지 않은 방법

임베딩 모델로 계산해 비교했다. "매칭 변화"는 평가 세트 7개 345건에서 매칭되는 인텐트가 달라진 건수다. "더워"는 고른 방법에서는 옮긴 상태, 나머지에서는 뺀 상태다.

| 방법 | 등록 발화의 오매칭 | 매칭 변화 | 비고 |
|---|---|---|---|
| **평균 벡터 + 글자 비교** | 0 | 2 | "더워", "좀 덥네". 둘 다 엣지에서는 되묻는다 |
| 가장 가까운 예시 (임계값 0.85~0.94) | 0 | 34~51 | 0.85에서는 "음악 틀고 에어컨 22도로 맞춰줘"가 음악 재생에 걸린다 |
| 평균과 가장 가까운 예시의 중간 (0.85~0.94) | 0 | 16~52 | |
| 두 인텐트를 둘로 나눠 저장 | 2 ("뭐라고", "온도") | 3 | "반가워요"도 맞지만 다른 등록 발화가 틀린다 |

## 3. 회귀 확인

| 항목 | 전 | 후 |
|---|---|---|
| 등록 발화 1위 일치 / 0.85 이상 | 131 / 131 (133개) | 133 / 133 (133개) |
| 그중 벡터만으로 | 131 / 131 | 131 / 130 ("춥게"가 0.85 아래로 내려감) |
| 미등록 표현 50개의 1위 일치 / 0.85 이상 | 47 / 42 | 47 / 42 |
| 평가 세트 6개 305건 중 매칭 | 56 | 56 (2건은 인텐트가 바뀜: "더워", "좀 덥네") |
| `/v1/edge/query` 응답 345건 (LLM 끔) | | 달라진 응답 0건 |
| 실제 로컬 LLM(3B)으로 6개 세트 305건 (1회) | 정답 277~282 ([Phase 15](PHASE15_LLM_LATENCY.md)) | 정답 280, **확인 없이 실행되는 오답 0** |

`make eval-gate`는 통과한다. 이 게이트는 스텁 임베딩을 쓰므로 위의 매칭 변화를 보지 못한다. 매칭은 `test_real_retrieval.py`와 아래 절차로 확인한다.

## 4. 서버에 반영하기

- 글자 비교는 코드만 배포하면 된다. 이미 적재된 발화를 읽는다.
- **"더워"는 다시 적재해야 바뀐다.** 적재하지 않으면 글자 비교가 `intent_temperature_up`을 1.0으로 찾는다. [런북 1절](OPERATIONAL_RUNBOOK.md#인텐트-적재)대로 컬렉션을 지우고 다시 넣는다. 이 작업에서 서버에 적재하지는 않았다.

## 5. 재현

```bash
export WEAVIATE_TEST_URL=http://localhost:8080 PYTHONPATH=.:orchestrator
# 자기 컬렉션을 만들고 지운다. "vectors only" 줄이 글자 비교를 뺀 값이다.
.venv/bin/python -m orchestrator.eval.intent_coverage --probe orchestrator/eval/*.jsonl
.venv/bin/python -m orchestrator.eval.intent_coverage --queries orchestrator/eval/phase14_held_out_utterances.yaml
.venv/bin/python -m pytest -q -rs orchestrator/tests/test_real_retrieval.py
```

## 6. 남은 문제

- 등록하지 않은 말의 오매칭은 남아 있다. "반가워요"(`intent_thanks` 0.925)와 "음악"(`intent_goodbye` 0.881)이 그렇다. 풀려면 저장 방식이나 모델을 바꾸고 임계값을 다시 정해야 한다.
- "추워"는 `/voice/infer`에서 `intent_temperature_down`(0.8661)에 걸린다. 이전(0.872)부터 그랬고 이슈의 3건에 들지 않아 바꾸지 않았다. `/v1/edge/query`는 되묻는다.
