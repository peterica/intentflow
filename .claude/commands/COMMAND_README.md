# IntentFlow Slash Commands Guide

LLM-MAS 스타일의 역할 기반 워크플로우 명령어 모음입니다.

## 📋 목차

- [개요](#개요)
- [역할별 명령어](#역할별-명령어)
  - [PL (Project Lead)](#pl-project-lead)
  - [Developer](#developer)
  - [Reviewer](#reviewer)
  - [Utilities](#utilities)
- [워크플로우 예시](#워크플로우-예시)
- [파라미터 형식](#파라미터-형식)

---

## 개요

IntentFlow 프로젝트는 3가지 역할(PL, Developer, Reviewer)을 기반으로 작업을 진행합니다.
각 역할은 전용 슬래시 명령어를 통해 표준화된 워크플로우를 실행합니다.

### 기본 사용법

```bash
# Claude Code에서 "/" 입력 → 명령어 목록 자동완성
/명령어-이름 param1:value1 param2:value2

# 예시
/pl-plan week:01 ids:A1,B1,B2
/dev-exec id:B1 impl:whisper
/rev-quick pr:42
```

---

## 역할별 명령어

### PL (Project Lead)

프로젝트 계획 및 진행 관리

#### `/pl-pick` - 작업 선택
상태별로 작업을 필터링하고 선택합니다.

**사용법**:
```bash
/pl-pick [status:⏳|🔄|✅|⚠️] [out:path]
```

**파라미터**:
- `status` (optional): 작업 상태 (기본값: ⏳)
  - ⏳ = Pending (대기)
  - 🔄 = In Progress (진행중)
  - ✅ = Completed (완료)
  - ⚠️ = Blocked (차단됨)
- `out` (optional): 출력 파일 경로 (기본값: `tmp/pick.json`)

**예시**:
```bash
# 대기중인 작업 선택
/pl-pick status:⏳

# 진행중인 작업을 파일로 저장
/pl-pick status:🔄 out:tmp/week01_inprogress.json
```

---

#### `/pl-plan` - 주간 계획 생성
선택된 작업으로 주간 계획 문서를 생성합니다.

**사용법**:
```bash
/pl-plan week:<week_num> [ids:<id1,id2,...>] [from:path] [out:path]
```

**파라미터**:
- `week` (required): 주차 번호 (예: "01", "02")
- `ids` (optional): 쉼표로 구분된 작업 ID (예: "A1,B1,B2")
- `from` (optional): 작업 목록 JSON 파일 경로 (기본값: `tmp/pick.json`)
- `out` (optional): 출력 경로 (기본값: `docs/week_plans/week_${week}.md`)

**우선순위**:
1. `ids`가 지정되면 해당 ID 사용
2. `ids`가 없으면 `from` 경로의 JSON 파일에서 자동 로드
3. JSON 파일도 없으면 에러

**예시**:
```bash
# 방법 1: /pl-pick 결과를 자동으로 사용 (추천)
/pl-pick status:⏳
/pl-plan week:01
# → tmp/pick.json에서 B1,B2,B3,B4,B5,B6,C1,C2,D1,D2 자동 로드

# 방법 2: 특정 작업만 선택하여 계획 수립
/pl-plan week:01 ids:B1,B2,B3,B4,B5,B6
# → Week 01에는 Core Pipeline만 포함

# 방법 3: 커스텀 JSON 파일에서 로드
/pl-pick status:⏳ out:tmp/week01_tasks.json
/pl-plan week:01 from:tmp/week01_tasks.json

# 방법 4: 커스텀 경로로 저장
/pl-plan week:02 ids:C1,C2 out:docs/plans/sprint02.md
```

---

#### `/pl-review` - 주간 성과 집계
주간 진행 상황을 요약하고 성과 문서에 추가합니다.

**사용법**:
```bash
/pl-review week:<week_num> [append:path]
```

**파라미터**:
- `week` (required): 리뷰할 주차 번호
- `append` (optional): 목표 파일 (기본값: `docs/task_master/metrics/perf_summary.md`)

**예시**:
```bash
# 1주차 리뷰
/pl-review week:01

# 커스텀 리포트 파일에 추가
/pl-review week:01 append:reports/weekly_summary.md
```

---

### Developer

작업 구현 및 PR 생성

#### `/dev-exec` - 작업 구현
작업 ID를 기반으로 코드와 테스트를 구현합니다.

**사용법**:
```bash
/dev-exec id:<task_id> [impl:<strategy>] [out:path]
```

**파라미터**:
- `id` (required): 작업 ID (예: "B1", "A1")
- `impl` (optional): 구현 전략 (기본값: "whisper")
  - `whisper`: Whisper 기반 STT
  - `openai`: OpenAI API
  - `local`: 로컬 모델
- `out` (optional): 출력 디렉토리 (기본값: `src/${id}/`)

**예시**:
```bash
# B1 작업: Whisper STT 구현
/dev-exec id:B1 impl:whisper

# A2 작업: OpenAI API 사용
/dev-exec id:A2 impl:openai out:src/openai_stt/
```

---

#### `/dev-check` - DOD 검증
Definition of Done 기준에 따라 작업을 검증합니다.

**사용법**:
```bash
/dev-check id:<task_id> [emit:path]
```

**파라미터**:
- `id` (required): 검증할 작업 ID
- `emit` (optional): 리포트 출력 경로 (기본값: `reports/${id}_check.md`)

**예시**:
```bash
# B1 작업 DOD 검증
/dev-check id:B1

# 커스텀 리포트 경로
/dev-check id:B1 emit:reports/validation/B1_dod.md
```

**검증 항목**:
- ✅ 코드 품질 (린팅, 포맷팅)
- ✅ 테스트 (단위/통합, 커버리지)
- ✅ 기능 (핵심 기능, 에러 처리)
- ✅ 성능 (레이턴시, 정확도)
- ✅ 문서화 (README, API 문서)

---

#### `/dev-e2e` - E2E API 시뮬레이션
`/voice/infer` 엔드포인트의 E2E 테스트를 실행합니다.

**사용법**:
```bash
/dev-e2e audio:<path> [top_k:<n>] [out:path]
```

**파라미터**:
- `audio` (required): 샘플 오디오 파일 경로
- `top_k` (optional): 인텐트 예측 개수 (기본값: 5)
- `out` (optional): 결과 출력 (기본값: `reports/e2e_${now}.json`)

**예시**:
```bash
# 기본 E2E 테스트
/dev-e2e audio:samples/hello.wav

# Top 3 인텐트만 반환
/dev-e2e audio:samples/greeting.wav top_k:3 out:reports/B1_e2e.json
```

---

#### `/dev-log` - 실행 결과 로깅
작업 실행 결과를 태스크 로그에 기록합니다.

**사용법**:
```bash
/dev-log id:<task_id> result:<status> [note:"..."]
```

**파라미터**:
- `id` (required): 작업 ID
- `result` (required): 실행 상태
  - `success`: 성공적으로 완료
  - `failed`: 실패 또는 미완료
  - `blocked`: 의존성/이슈로 차단됨
- `note` (optional): 추가 컨텍스트

**예시**:
```bash
# 성공 로그
/dev-log id:B1 result:success note:"p95 1200ms, acc 0.88"

# 차단 로그
/dev-log id:B2 result:blocked note:"Waiting for B1 merge"
```

---

#### `/dev-pr` - PR 생성
표준화된 형식으로 Pull Request를 생성합니다.

**사용법**:
```bash
/dev-pr head:<branch> title:<title> [base:<branch>] [body:path]
```

**파라미터**:
- `head` (required): 피처 브랜치 이름
- `title` (required): PR 제목
- `base` (optional): 베이스 브랜치 (기본값: `main`)
- `body` (optional): PR 설명 파일 경로 (기본값: `reports/${head}_check.md`)

**예시**:
```bash
# B1 PR 생성
/dev-pr head:feature/B1-stt-whisper title:"B1: STT(Whisper)"

# 커스텀 베이스 브랜치
/dev-pr head:feature/A2-hotfix title:"Hotfix: Memory leak" base:develop
```

**자동 생성 라벨**:
- `task:{id}` - 작업 식별자
- `role:Dev` - Developer 역할

---

#### `/dev-run` - 전체 파이프라인
구현 → 검증 → 테스트 → PR 생성을 한 번에 실행합니다.

**사용법**:
```bash
/dev-run id:<task_id> slug:<branch_slug> [audio:path]
```

**파라미터**:
- `id` (required): 작업 ID
- `slug` (required): 브랜치 슬러그 (예: "stt-whisper")
- `audio` (optional): E2E 테스트용 오디오 (기본값: `samples/hello.wav`)

**예시**:
```bash
# B1 전체 파이프라인
/dev-run id:B1 slug:stt-whisper

# 커스텀 오디오 파일 사용
/dev-run id:B2 slug:intent-model audio:samples/complex_query.wav
```

**실행 단계**:
1. 🔧 `/dev-exec` - 코드 구현
2. ✅ `/dev-check` - DOD 검증 (게이트: 통과 필수)
3. 🧪 `/dev-e2e` - E2E 테스트
4. 📤 `/dev-pr` - PR 생성
5. 📝 `/dev-log` - 결과 로깅

---

### Reviewer

PR 리뷰 및 승인

#### `/rev-test` - 테스트 재실행
PR을 위한 검증 테스트를 재실행합니다.

**사용법**:
```bash
/rev-test [intent:<intent>] [report:path]
```

**파라미터**:
- `intent` (optional): 특정 인텐트 테스트 (예: "greeting")
- `report` (optional): 리포트 출력 (기본값: `reports/review_test.md`)

**예시**:
```bash
# 전체 테스트
/rev-test

# 특정 인텐트만 테스트
/rev-test intent:greeting report:reports/greeting_validation.md
```

---

#### `/rev-approve` - PR 승인
검증 통과 후 PR을 승인합니다.

**사용법**:
```bash
/rev-approve pr:<pr_number> [note:"..."]
```

**파라미터**:
- `pr` (required): PR 번호
- `note` (optional): 승인 코멘트

**예시**:
```bash
# 간단한 승인
/rev-approve pr:42

# 코멘트와 함께 승인
/rev-approve pr:42 note:"All checks passed. Great work!"
```

---

#### `/rev-request-changes` - 변경 요청
상세한 피드백과 함께 변경을 요청합니다.

**사용법**:
```bash
/rev-request-changes pr:<pr_number> reason:"<detailed_reason>"
```

**파라미터**:
- `pr` (required): PR 번호
- `reason` (required): 변경 사유 상세 설명

**예시**:
```bash
/rev-request-changes pr:42 reason:"Fallback rate >30%. Tune INTENT_THRESH. Current p95 latency 1800ms exceeds 1500ms target."
```

---

#### `/rev-quick` - 빠른 리뷰
테스트 실행 후 자동으로 승인/변경요청을 결정합니다.

**사용법**:
```bash
/rev-quick pr:<pr_number> [intent:<intent>]
```

**파라미터**:
- `pr` (required): 리뷰할 PR 번호
- `intent` (optional): 특정 인텐트 테스트

**예시**:
```bash
# 빠른 리뷰
/rev-quick pr:42

# 특정 인텐트 검증
/rev-quick pr:42 intent:greeting
```

**자동 결정 로직**:
- ✅ 모든 체크 통과 → 자동 승인
- ❌ 체크 실패 → 변경 요청 (실패 사유 포함)

**검증 임계값**:
- 레이턴시 p95 < 1500ms
- 정확도 > 0.85
- 에러율 < 5%
- 테스트 커버리지 > 80%

---

### Utilities

워크트리 관리 유틸리티

#### `/util-worktree-add` - 워크트리 추가
역할별 git 워크트리를 생성합니다.

**사용법**:
```bash
/util-worktree-add path:<worktree_path> branch:<branch_name>
```

**파라미터**:
- `path` (required): 워크트리 디렉토리 경로
- `branch` (required): 체크아웃할 브랜치

**예시**:
```bash
# Developer 워크트리
/util-worktree-add path:worktrees/dev-A branch:feature/B1-stt-whisper

# Reviewer 워크트리
/util-worktree-add path:worktrees/reviewer branch:feature/B1-stt-whisper
```

**워크트리 구조**:
```
intentflow/
├── .git/
├── worktrees/
│   ├── dev-A/      # Developer A 작업 공간
│   ├── dev-B/      # Developer B 작업 공간
│   ├── reviewer/   # Reviewer 작업 공간
│   └── pl/         # PL 작업 공간
└── ...
```

---

#### `/util-worktree-remove` - 워크트리 제거
워크트리를 안전하게 제거합니다.

**사용법**:
```bash
/util-worktree-remove path:<worktree_path>
```

**파라미터**:
- `path` (required): 제거할 워크트리 경로

**예시**:
```bash
# 워크트리 제거
/util-worktree-remove path:worktrees/dev-A
```

**안전 체크**:
- ⚠️ 커밋되지 않은 변경사항 경고
- ⚠️ 활성 브랜치 확인
- ✅ 확인 후 제거

---

## 워크플로우 예시

### 전체 개발 사이클

```bash
# 1️⃣ PL: 주간 계획 수립
/pl-pick status:⏳
/pl-plan week:01  # ids 없이 pick 결과 자동 사용 ✨

# 2️⃣ Developer: B1 작업 시작
/util-worktree-add path:worktrees/dev-A branch:feature/B1-stt-whisper
cd worktrees/dev-A

# 3️⃣ Developer: 전체 파이프라인 실행
/dev-run id:B1 slug:stt-whisper

# 4️⃣ Reviewer: PR 리뷰
/rev-quick pr:42

# 5️⃣ PL: 주간 리뷰
/pl-review week:01
```

---

### 시나리오 1: 단계별 개발

```bash
# Step 1: 작업 구현
/dev-exec id:B1 impl:whisper

# Step 2: DOD 검증
/dev-check id:B1

# Step 3: E2E 테스트
/dev-e2e audio:samples/hello.wav

# Step 4: PR 생성
/dev-pr head:feature/B1-stt-whisper title:"B1: STT(Whisper)"

# Step 5: 결과 로깅
/dev-log id:B1 result:success note:"All tests pass"
```

---

### 시나리오 2: 빠른 개발 (원샷)

```bash
# 한 번에 모든 단계 실행
/dev-run id:B1 slug:stt-whisper
```

---

### 시나리오 3: 리뷰 프로세스

```bash
# Case A: 빠른 승인
/rev-quick pr:42
# → 모든 테스트 통과 → 자동 승인 ✅

# Case B: 변경 필요
/rev-test intent:greeting
/rev-request-changes pr:42 reason:"Performance issues detected"
# → Developer 수정 → 재리뷰

# Case C: 수동 승인
/rev-test
/rev-approve pr:42 note:"LGTM"
```

---

### 시나리오 4: 병렬 개발

```bash
# Developer A: B1 작업
/util-worktree-add path:worktrees/dev-A branch:feature/B1-stt-whisper
cd worktrees/dev-A
/dev-run id:B1 slug:stt-whisper

# Developer B: B2 작업 (동시 진행)
/util-worktree-add path:worktrees/dev-B branch:feature/B2-intent-model
cd worktrees/dev-B
/dev-run id:B2 slug:intent-model

# 작업 완료 후 정리
/util-worktree-remove path:worktrees/dev-A
/util-worktree-remove path:worktrees/dev-B
```

---

## 파라미터 형식

### 기본 형식
```bash
/command param1:value1 param2:value2
```

### 타입별 예시

**문자열 (String)**:
```bash
/dev-exec id:B1 impl:whisper
```

**경로 (Path)**:
```bash
/pl-pick out:tmp/pick.json
/dev-check emit:reports/B1_check.md
```

**숫자 (Number)**:
```bash
/dev-e2e top_k:5
/rev-approve pr:42
```

**리스트 (List)**:
```bash
/pl-plan ids:A1,B1,B2
# 쉼표로 구분, 공백 없음
```

**Enum (열거형)**:
```bash
/pl-pick status:⏳     # ⏳|🔄|✅|⚠️ 중 하나
/dev-exec impl:whisper # whisper|openai|local 중 하나
/dev-log result:success # success|failed|blocked 중 하나
```

**따옴표 필요 (공백 포함)**:
```bash
/dev-pr title:"B1: STT Implementation with Whisper"
/rev-request-changes reason:"Latency exceeds target by 300ms"
```

---

## 고급 팁

### 1. 명령어 체이닝
```bash
# DOD 통과 확인 → PR 생성
/dev-check id:B1 && /dev-pr head:feature/B1-stt-whisper title:"B1: STT"
```

### 2. 출력 파일 활용
```bash
# 작업 선택 → JSON 저장 → 주간 계획에 자동 활용
/pl-pick status:⏳ out:tmp/tasks.json
/pl-plan week:01 from:tmp/tasks.json  # JSON에서 자동 로드 ✨

# 또는 기본 경로(tmp/pick.json) 사용
/pl-pick status:⏳
/pl-plan week:01  # tmp/pick.json에서 자동 로드
```

### 3. 조건부 실행
```bash
# 빠른 리뷰: 통과하면 자동 승인
/rev-quick pr:42

# 수동 리뷰: 세밀한 제어
/rev-test
# 결과 확인 후 수동 결정
/rev-approve pr:42
```

---

## 트러블슈팅

### 명령어가 보이지 않을 때
```bash
# 1. .claude/commands/ 디렉토리 확인
ls -la .claude/commands/

# 2. 마크다운 파일 존재 확인
# 각 명령어는 .md 파일로 존재해야 함

# 3. Claude Code 재시작
# VSCode 재실행 또는 Claude Code extension 리로드
```

### 파라미터 오류
```bash
# ❌ 잘못된 형식
/pl-plan week:01 ids: A1, B1, B2  # 공백 포함

# ✅ 올바른 형식
/pl-plan week:01 ids:A1,B1,B2
```

### 경로 오류
```bash
# ❌ 상대 경로가 틀린 경우
/dev-check emit:../wrong/path/report.md

# ✅ 프로젝트 루트 기준 상대 경로
/dev-check emit:reports/B1_check.md
```

---

## 참고 문서

- **Task Flow**: [docs/task_master/task_flow.md](../../docs/task_master/task_flow.md)
- **Week Plans**: [docs/task_master/week_plan_*.md](../../docs/task_master/)
- **Performance Summary**: [docs/task_master/metrics/perf_summary.md](../../docs/task_master/metrics/perf_summary.md)
- **Task Log**: [logs/task_log.md](../../logs/task_log.md)
- **YAML Spec**: [.claude/claude_role_commands.yaml](../claude_role_commands.yaml)

---

## 버전 정보

- **Version**: 1.0
- **Generated**: 2025-10-25
- **Total Commands**: 13개
  - PL: 3개
  - Developer: 6개
  - Reviewer: 4개
  - Utilities: 2개

---

**🎉 모든 명령어를 활용하여 효율적인 LLM-MAS 워크플로우를 경험하세요!**
