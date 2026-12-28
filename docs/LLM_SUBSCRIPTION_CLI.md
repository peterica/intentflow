# Claude 구독 CLI로 LLM 폴백 처리하기

`LLM_PROVIDER=claude-cli`이면 `/voice/infer`의 LLM 폴백을 유료 API 대신 이 컴퓨터에 로그인된 Claude Code CLI가 처리한다. 기본값은 `ollama`이며, 직접 켜기 전에는 구독을 쓰지 않는다.

## 켜기 전에 확인할 것

**약관이 이 용도를 명시적으로 허용하지 않는다.** 2026-12-27에 공식 문서를 확인한 결과다.

- 구독 로그인(OAuth)은 "ordinary use of Claude Code and other native Anthropic applications"용이고, Claude 기능을 쓰는 제품이나 서비스를 만드는 개발자는 API 키를 쓰라고 한다. 다른 사용자를 대신해 구독 자격으로 요청을 보내는 것은 금지다. ([Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance))
- 구독으로 로그인한 `claude -p` 사용량은 구독 한도에서 차감된다. ([Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan))
- 구독자 혼자 자기 컴퓨터에서 쓰는 경우를 허용하거나 금지하는 문장은 찾지 못했다. Anthropic은 예고 없이 제한할 수 있다고 적고 있다.

그래서 다음을 지킬 때만 켠다.

- 구독자 본인만 이 앱을 쓴다. `LLM_CLI_PERSONAL_USE=true`가 이 확인이며, 없으면 앱이 시작되지 않는다.
- `/voice/infer`는 `VOICE_API_KEYS`를 설정하면 Bearer 인증을 요구한다. 기본 로컬 웹 데모는 인증 없이 동작하므로, 키를 설정하지 않았다면 uvicorn을 `--host 127.0.0.1`로 실행해 다른 기기가 호출하지 못하게 한다.
- Claude 계정에서 추가 사용량 결제를 켜 두었다면 한도를 넘은 뒤 요금이 나올 수 있다. 앱은 이를 확인할 수 없으니 계정 설정에서 끈다.

## 설정

| 변수 | 기본값 | 설명 |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `claude-cli`로 바꾸면 켜진다 |
| `LLM_CLI_PERSONAL_USE` | 없음 | `true`여야 시작된다 |
| `LLM_CLI_MODEL` | `haiku` | CLI에 넘길 모델 |
| `LLM_CLI_MAX_CONCURRENCY` | `1` | 동시 실행 수. 넘으면 기다리지 않고 기본 안내 문구로 답한다 |
| `LLM_TIMEOUT` | `5.0` | 로그인 확인과 답변을 합친 제한 시간(초) |

`LLM_MODEL`은 계속 Ollama 모델이다. `LLM_MAX_TOKENS`와 `LLM_TEMPERATURE`는 CLI에 적용되지 않는다. 앱을 실행하는 계정의 `PATH`에 `claude`가 있고 구독으로 로그인되어 있어야 한다.

## `/v1/edge/query`는 Ollama를 쓴다

2026-12-27에 이 저장소의 개발용 Mac에서 CLI 시작부터 종료까지 잰 시간이다. 횟수가 적어 참고용이다.

| CLI | 프롬프트 | 횟수 | 시간 | 1.2초 안 |
|---|---|---|---|---|
| Claude `haiku` | edge 프롬프트 | 10 | 1.66~4.00초 | 0 |
| Claude `haiku` | 한 문장 답변 | 3 | 0.92~1.18초 | 3 |
| Claude `haiku` | `/voice/infer` 기본 프롬프트(최종 구현, 로그인 확인 포함) | 4 | 1.18~1.59초 | 1 |
| Codex `gpt-5.6-luna` | edge 프롬프트 | 3 | 4.67~5.21초 | 0 |

[계약](EDGE_CLOUD_CONTRACT.md) 7.2의 LLM 상한은 1.2초다. 마감을 늘리지 않고, `claude-cli`를 켜도 `/v1/edge/query`는 `LLM_BASE_URL`의 Ollama를 부른다.

## 과금과 입력 보호

- **환경 변수:** CLI에는 `HOME`, `PATH` 등 허용 목록의 변수만 넘긴다. `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `LLM_API_KEY`를 포함한 나머지는 전달되지 않는다.
- **로그인 종류:** 호출마다 `claude auth status`로 구독 로그인인지 먼저 확인한다. 아니면 발화를 보내지 않는다.
- **도구:** 내장 도구, MCP, 설정 파일, 훅, 플러그인을 모두 끈다. 답변과 함께 온 실행 정보에서 도구 0개, MCP 0개, API 키 미사용을 확인하지 못하면 답변을 버린다.
- **입력:** 셸을 거치지 않고 표준 입력에 JSON으로 넘긴다. CLI는 도구가 꺼져 있어도 `@/경로`를 만나면 그 파일의 내용을 프롬프트에 넣는다(2.1.354에서 확인). 그래서 `@`를 모두 `\u0040`으로 바꾼다.
- **실행:** 빈 임시 디렉터리에서 실행하고, 제한 시간이 지나면 프로세스 그룹 전체를 종료한다.

로그인 토큰은 CLI만 읽는다. 앱은 자격 파일을 읽거나 복사하지 않는다.

## 제약

- **Docker에서는 쓸 수 없다.** 이미지에 CLI와 로그인이 없다. 자격 파일을 이미지에 넣거나 마운트하지 말고, 호스트에서 앱을 실행하거나 `ollama`를 쓴다.
- `/voice/infer`는 LLM을 기다리는 동안 이벤트 루프를 막는다. 기존 공급자와 같은 동작이며, 그동안 같은 프로세스의 `/v1/edge/query`도 늦어진다.
- CLI 버전이 바뀌면 옵션이나 출력이 달라질 수 있다. 그 경우 답변을 버리고 기본 안내 문구로 답한다. 공식 문서는 `-p`의 기본 동작이 구독 로그인을 쓰지 않는 `--bare`로 바뀔 예정이라고 한다. ([Headless](https://code.claude.com/docs/en/headless))

## Codex를 넣지 않은 이유

- **도구를 확실히 끌 수 없다.** Codex CLI 0.172.0은 관련 기능을 모두 꺼도 모델 요청에 `exec`, `apply_patch`, MCP 리소스 도구를 넣는다. 로컬 가짜 서버로 요청 본문을 받아 확인했다.
- **느리다.** 3회 모두 4.6초를 넘어 `LLM_TIMEOUT` 기본값 5초에도 여유가 없다.
- **자동화에는 API 키가 권장된다.** 계정 로그인은 신뢰할 수 있는 비공개 환경용 고급 방법으로 안내한다. ([Codex 인증](https://learn.chatgpt.com/docs/auth), [CI/CD 인증](https://learn.chatgpt.com/docs/auth/ci-cd-auth))
