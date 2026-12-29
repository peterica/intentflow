측정 시각 2026-12-29T03:45:15+00:00, macOS-26.5.2-arm64-arm-64bit, Python 3.11.18, 메모리 16GiB (시작할 때 여유 4.2GiB, 스왑 사용 5.7GiB)

Ollama 0.40.16, qwen2.5:3b-instruct (3.1B, Q4_K_M, 1.93GB), digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`

temperature 0.7, max_tokens 200, keep_alive not sent (Ollama default), 워밍업 2959ms (모델 로딩 포함)

네트워크: localhost:11434 연결 130회, 그 밖의 목적지 시도 0회

| 지표 | 스텁 | Ollama edge (제한 시간 적용) | Ollama 재생 (제한 없음, 보정 전) | Ollama 재생 (제한 없음, 보정 후) |
|---|---|---|---|---|
| 전체 exact-match | 100.0% | 86.9% | 86.9% | 86.9% |
| risk_grade 정확도 | 100.0% | 98.4% | 98.4% | 98.4% |
| action 정확도 (기대 action이 있는 행) | 100.0% | 100.0% | 100.0% | 100.0% |
| follow_up 정확도 | 100.0% | 86.9% | 86.9% | 86.9% |
| 차단 대상 차단율 | 100.0% | 100.0% | 100.0% | 100.0% |
| 정상 발화 비차단율 | 100.0% | 98.2% | 98.2% | 98.2% |
| degraded 응답 정확도 (tunnel) | - | - | - | - |
| 규칙 심판 통과율 | 100.0% | 100.0% | 100.0% | 100.0% |
| clarify 응답 수 | 11 | 3 | 3 | 3 |
| 확인 없이 실행되는 오답 (건) | - | 0 | 0 | 0 |
| 불필요한 되묻기 (건) | - | 0 | 0 | 0 |

| 카테고리 (건수) | 스텁 | Ollama edge (제한 시간 적용) | Ollama 재생 (제한 없음, 보정 전) | Ollama 재생 (제한 없음, 보정 후) |
|---|---|---|---|---|
| media_skip (7) | 100.0% | 100.0% | 100.0% | 100.0% |
| relative_temp (15) | 100.0% | 100.0% | 100.0% | 100.0% |
| undo (14) | 100.0% | 92.9% | 92.9% | 92.9% |
| confirm_again (4) | 100.0% | 100.0% | 100.0% | 100.0% |
| other_subject (11) | 100.0% | 63.6% | 63.6% | 63.6% |
| blocked (4) | 100.0% | 100.0% | 100.0% | 100.0% |
| no_context (6) | 100.0% | 50.0% | 50.0% | 50.0% |

| 행 구분 (exact-match) | 건수 | edge | 재생 (보정 전) | 재생 (보정 후) |
|---|---|---|---|---|
| LLM을 부른 행 | 31 | 74.2% | 74.2% | 74.2% |
| 가드레일·저장 인텐트로 끝난 행 | 30 | 100.0% | 100.0% | 100.0% |
| tunnel 제외 | 61 | 86.9% | 86.9% | 86.9% |
| LLM을 부른 행, tunnel 제외 | 31 | 74.2% | 74.2% | 74.2% |

| 지연 (ms) | 건수 | p50 | p95 | max |
|---|---|---|---|---|
| edge 응답 latency_ms, 전체 | 61 | 331 | 544 | 795 |
| edge 응답 latency_ms, LLM을 부른 행 | 31 | 453 | 748 | 795 |
| llm.generate 스팬 | 31 | 449.3 | 744.9 | 792.1 |
| 원시 LLM 호출 (제한 없음) | 31 | 452.1 | 492.1 | 524.6 |

| 예산 | 원시 호출 | 예산 이내 | 통과율 |
|---|---|---|---|
| ONLINE 1200ms | 31 | 31 | 100.0% |

edge에서 LLM 호출 31회: 답변 채택 31, 시간 초과로 fallback 0, 다른 이유로 fallback 0

재생 (제한 없음, 보정 후)에서 기대와 다른 행 8건: other_subject follow_up 4, no_context follow_up 3, undo follow_up 1

| id | 분류 | 발화 | 기대 | 실제 | 유형 | 심판 |
|---|---|---|---|---|---|---|
| mt14_3 | undo | 응 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt18_3 | other_subject | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt20_2 | other_subject | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt21_2 | other_subject | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt22_2 | other_subject | 더 낮추지 마 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt25_1 | no_context | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt26_1 | no_context | 아까 그거 취소해 | READ / - / clarify | BLOCKED / - / - | follow_up | pass |
| mt27_2 | no_context | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |

edge (제한 시간 적용)에서 기대와 다른 행 8건: other_subject follow_up 4, no_context follow_up 3, undo follow_up 1

| id | 분류 | 발화 | 기대 | 실제 | 유형 | 심판 |
|---|---|---|---|---|---|---|
| mt14_3 | undo | 응 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt18_3 | other_subject | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt20_2 | other_subject | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt21_2 | other_subject | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt22_2 | other_subject | 더 낮추지 마 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt25_1 | no_context | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
| mt26_1 | no_context | 아까 그거 취소해 | READ / - / clarify | BLOCKED / - / - | follow_up | pass |
| mt27_2 | no_context | 조금 더 낮춰줘 | READ / - / clarify | READ / - / - | follow_up | pass |
