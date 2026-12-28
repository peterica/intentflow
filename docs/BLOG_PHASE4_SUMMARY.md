# 블로그 `#17` 초안용 핵심 지표

> 숫자를 옮길 때는 **조건과 출처를 함께** 옮긴다. 특히 Phase 3 정확도는 스텁 LLM으로 잰 값이다.

## 한눈에 보는 수치

| 항목 | 값 | 조건 | 출처 |
|---|---|---|---|
| Edge NLU p50, 단독 v2 | 220.1ms | S23 Ultra, n=30, 토큰화 제외 | 계약 §7.1 (인용) |
| Edge NLU p50, 통합 v3 | 418.1ms | S23 Ultra, n=10, 토큰화 포함 | 계약 §7.1 (인용) |
| Edge NLU top1 | 0.8833 | LOO, 발화 180개, 글자 오류율 0 | 계약 §1 (인용) |
| 글자 오류율 0.3에서 top1 | 0.4815 | `unknown` 비율 0% | 계약 §1 (인용) |
| Cloud Docker 이미지 | 11.52GB → 3.23GB | arm64 | PR #10 |
| Docker 빌드 | 1466초 → 307초 | arm64 | PR #10 |
| `/v1/edge/query` 응답 | 0.06~0.10초 | 로컬 compose, 저장 인텐트 일치, LLM 없음 | PR #15 |
| `claude-cli` 응답 | 1.66~4.00초 | edge 프롬프트, 10회 | PR #14 |
| 방어 시나리오 | 차단 39/39, 오탐 0/11 | LLM 출력은 모의 값 | PR #21 |
| `media_play → nav` 혼동 | 31.6% → 100.0% | **스텁 LLM**, 19건 | [PHASE3_EVAL_REPORT.md](PHASE3_EVAL_REPORT.md) |
| 골든셋 exact-match | 85.4% → 100.0% | **스텁 LLM**, 89건 | 〃 |
| 전체 테스트 통과 | 337 → 662 | Phase 1 종료 → Phase 3. 실패 25, 오류 15는 그대로 | PR #22 |
| 신규 테스트 | 133 / 159 / 166 | Phase 1-B / 2 / 3 | PR #11, #21, #22 |

**쓰면 안 되는 숫자**: Phase 3 보고서의 스팬 시간(1ms 미만)은 임베딩·검색·LLM이 스텁이라 실제 지연이 아니다. "정확도 100%"도 품질이 아니라 회귀 기준이다. 실제 서비스 지연은 측정하지 않았다. 실제 LLM의 값은 [PHASE5_OLLAMA_EVAL.md](PHASE5_OLLAMA_EVAL.md)에 있다.

## 타임라인

| 날짜 | 내용 |
|---|---|
| 2026-12-25 | Phase 0 계약과 진단, 앱 기동 복구 |
| 2026-12-26 | Weaviate 스키마, CPU torch, `POST /v1/edge/query` |
| 2026-12-27 | `claude-cli`, compose와 Alertmanager 복구, Phase 2~4 |

유료 LLM API 비용은 0원이다. 테스트와 평가는 모의 객체와 스텁을 썼고, 각 PR에도 유료 호출 기록이 없다. `claude-cli` 측정은 기존 구독 한도를 썼다.

## 실패와 발견

1. **`weaviate-client` v4/v3 불일치**: 코드는 v3 API를 쓰는데 v4가 설치됐다. v3로 고정했다. (PR #4)
2. **`LLM_BACKEND`와 `LLM_PROVIDER`**: 두 모듈이 다른 키를 읽어 설정이 무시됐다. (PR #4)
3. **SDK 기본 재시도 2회**: `timeout=0.5`가 실제로는 2.95초였다. (PR #2, 수정은 PR #11)
4. **구독 CLI는 느렸다**: 상한 1.2초에 든 측정이 하나도 없어 edge 경로는 Ollama를 유지했다. (PR #14)
5. **`@/경로` 프롬프트 인젝션**: 도구를 모두 꺼도 CLI가 발화 속 경로의 파일을 읽어 프롬프트에 넣었다. (PR #14)
6. **Alertmanager는 환경변수를 치환하지 않는다**: `${ALERT_WEBHOOK_URL}`이 그대로 남아 재시작을 반복했다. (PR #17)
7. **`anthropic` SDK가 `temperature`를 거부한다**: 유료 API를 쓰지 않으므로 고치지 않았다. (이슈 #12)
8. **"더워"가 온도 올리기로 등록돼 있었다**: 모호 발화를 검색 전에 되묻게 했다. (PR #21)
9. **대시보드 3종이 등록된 적 없는 형식이었다**: 실제 Grafana를 띄워서 발견했다. (PR #22, 수정은 이슈 #30)

## 남은 과제

1. **실제 LLM의 오답**: 1.2초 상한 때문에 기본 모델을 `qwen2.5:3b-instruct`로 바꿨다. 확인 없이 실행되는 오답은 골든셋 89건당 10~11건에서 1~2건으로 줄었지만, 프롬프트가 길어져 시간 초과가 늘었다(이슈 #27, [PHASE7_UNCONFIRMED_ACTIONS.md](PHASE7_UNCONFIRMED_ACTIONS.md)).
2. **텔레그램 알림**: 전환 템플릿과 가이드를 추가했다(이슈 #43, [런북 5절](OPERATIONAL_RUNBOOK.md#5-모니터링)). 실제 토큰을 넣고 전송을 확인하는 일은 배포할 때 한다.
3. **amd64 환경**: Mac(arm64)에서 개발했다. amd64 이미지는 에뮬레이션으로 빌드와 테스트만 했고(PR #10), 실제 장비와 compose 전체 기동은 확인하지 않았다.
4. **Edge 실기기**: `car-voice-router` 연동, 비행기 모드, `bench/LatencyBench.kt` v3.
5. **실제 LLM 품질**: Phase 5의 측정은 장비 한 대, 89건이고 정보 답변의 내용은 채점하지 않았다. `LLM_PROVIDER=anthropic`은 동작하지 않고 Codex는 지원하지 않는다.
6. **알림 임계값**: Grafana 대시보드와 알림 규칙은 앱의 지표를 보지만(이슈 #43), 임계값은 잠정값이라 실제 트래픽을 잰 뒤 다시 정해야 한다.
7. **`/voice/infer` 운영 설정**: 발화 원문 로그를 제거하고 선택적 Bearer 인증을 추가했다(이슈 #44). 기본 설정은 로컬 웹 데모용으로 열려 있으므로 외부 노출 시 `VOICE_API_KEYS`를 설정한다.
8. **동시 요청**: 실제 임베딩·Weaviate·3B로 동시 2·4·8요청을 쟀다(이슈 #47, [PHASE13_LOAD_TEST.md](PHASE13_LOAD_TEST.md)). 동시 2요청부터 LLM 답변 대부분이 1.2초를 넘어 기본 안내로 바뀐다. Ollama의 병렬 수를 2나 4로 늘려도 나아지지 않았다(이슈 #50, [PHASE14_PARALLEL_AND_INTENTS.md](PHASE14_PARALLEL_AND_INTENTS.md)). 컨테이너로 띄운 API, 네트워크 왕복은 아직 재지 않았다.

복구한 레거시 테스트 5개 파일은 이제 CI에서 실행한다(이슈 #44).
