# IntentFlow 개발 사이클 가이드

개발 사이클에 따라 역할별로 순차적으로 실행해야 할 샘플 커맨드 모음입니다.

---

## 📅 개발 사이클 개요

```
Week Planning → Development → Review → Release → Retrospective
     ↓              ↓           ↓         ↓           ↓
    PL          Developer    Reviewer    PL         PL
```

---

## 🔄 Week 01: 해피패스 완성 (전체 사이클)

### Phase 1: 계획 수립 (PL)

#### Step 1-1: 대기 중인 작업 확인
```bash
# task_flow.md에서 ⏳ 상태인 작업들 확인
/pl-pick status:⏳
```

**기대 결과**:
```
📋 선택된 작업:
- B1: STT Infer
- B2: Embedding
- B3: Vector Search
- B4: Template Render
- B5: TTS Synthesize
- B6: Orchestrate API
- C1: LLM Fallback
- C2: Parameter Tuning
- D1: Intent Define
- D2: Intent Test

Total Pending Tasks: 10
Output: tmp/pick.json ✅
```

#### Step 1-2: Week 01 계획 문서 생성

**방법 1: 자동으로 pick 결과 사용 (추천)**
```bash
# tmp/pick.json에서 자동으로 작업 목록 로드
/pl-plan week:01

# 생성된 계획 문서를 main에 바로 커밋
git add docs/week_plans/week_01_happy_path.md
git commit -m "plan: Week 01 계획 수립 - 해피패스 완성"
git push origin main
```

**방법 2: 특정 작업만 선택 (Core Pipeline만)**
```bash
# Week 01에는 B1~B6만 포함 (C1,C2,D1,D2는 Week 02-04로 연기)
/pl-plan week:01 ids:B1,B2,B3,B4,B5,B6

# 생성된 계획 문서를 main에 바로 커밋
git add docs/week_plans/week_01_happy_path.md
git commit -m "plan: Week 01 계획 수립 - 해피패스 완성"
git push origin main
```

**기대 결과**:
- 파일 생성: `docs/week_plans/week_01_happy_path.md`
- 내용: 작업 목록, 의존성, DOD, 일정 등
- **즉시 main 브랜치에 커밋** (코드가 아닌 계획 문서이므로 PR 없이 직접 푸시)

---

### Phase 2: 반복 개발 사이클 (Developer ↔ Reviewer)

각 작업은 **개발 → 리뷰 → 머지**의 사이클로 진행됩니다. 의존성이 있는 작업은 이전 작업이 머지된 후 시작합니다.

#### 사전 준비: 작업 환경 설정
```bash
# Docker 환경 기동
make up

# 가상환경 설정 (로컬 개발 시)
make venv && make deps

# Week 01 브랜치 생성 및 워크트리 설정
/util-worktree-add path:worktrees/dev-week01 branch:feature/week01-happy-path
cd worktrees/dev-week01
```

---

#### Cycle 1: A2 - Config Setup

**Developer: 개발 및 PR 생성**
```bash
# A2 작업 시작
/dev-exec id:A2 impl:local out:orchestrator/

# 구현 내용:
# - .env.sample 파일 생성
# - config.py 파일 생성
# - 환경 변수 로딩 로직 구현

# DOD 검증
/dev-check id:A2

# 결과 로깅
/dev-log id:A2 result:success note:"Config setup complete with .env support"

# PR 생성
/dev-pr head:feature/week01-happy-path title:"A2: Config Setup with Environment Variables" base:main
```

**체크리스트**:
- [ ] `.env.sample` 파일 존재
- [ ] 환경 변수 로딩 테스트 통과
- [ ] README.md에 설정 가이드 추가

**Reviewer: 리뷰 및 머지**
```bash
# A2 PR 리뷰
/rev-quick pr:101

# 또는 상세 리뷰
/rev-test
/rev-approve pr:101 note:"Config setup looks good. LGTM!"

# 승인 후 GitHub에서 머지
# → feature/week01-happy-path 브랜치는 유지 (Week 전체 작업용)
```

---

#### Cycle 2: B1 - STT Infer (Whisper)

**⚠️ A2 머지 완료 후 시작**

**Developer: 개발 및 PR 생성**
```bash
# main 최신 변경사항 반영
git checkout feature/week01-happy-path
git pull origin main

# B1 작업 시작
/dev-exec id:B1 impl:whisper out:orchestrator/

# 구현 내용:
# - svc_stt.py 구현
# - Whisper 모델 로딩
# - 오디오 → 텍스트 변환

# DOD 검증
/dev-check id:B1

# E2E 테스트
/dev-e2e audio:data/samples/hello.wav top_k:5

# 결과 로깅
/dev-log id:B1 result:success note:"STT p95=850ms, acc=0.91"

# PR 생성
/dev-pr head:feature/week01-happy-path title:"B1: STT Implementation with Whisper" base:main
```

**체크리스트**:
- [ ] `svc_stt.py` 구현
- [ ] Whisper 모델 로딩 성공
- [ ] 오디오 변환 테스트 통과
- [ ] p95 < 1500ms

**Reviewer: 리뷰 및 머지**
```bash
# B1 PR 리뷰
/rev-test intent:greeting

# 성능 확인 후
/rev-approve pr:102 note:"STT performance excellent. All tests pass."

# 승인 후 GitHub에서 머지
```

---

#### Cycle 3: B2 - Embedding

**⚠️ B1 머지 완료 후 시작**

**Developer: 개발 및 PR 생성**
```bash
# main 최신 변경사항 반영
git checkout feature/week01-happy-path
git pull origin main

# B2 작업 시작
/dev-exec id:B2 impl:local out:orchestrator/

# 구현 내용:
# - svc_embed.py 구현
# - 텍스트 → 벡터 변환
# - sentence-transformers 모델 사용

# DOD 검증
/dev-check id:B2

# 결과 로깅
/dev-log id:B2 result:success note:"Embedding model loaded, latency 50ms"

# PR 생성
/dev-pr head:feature/week01-happy-path title:"B2: Text Embedding Service" base:main
```

**체크리스트**:
- [ ] `svc_embed.py` 구현
- [ ] 임베딩 모델 로딩
- [ ] 벡터 변환 테스트 통과

**Reviewer: 리뷰 및 머지**
```bash
# B2 PR 리뷰
/rev-quick pr:103
/rev-approve pr:103 note:"Embedding service works well. LGTM!"

# 승인 후 GitHub에서 머지
```

---

#### Cycle 4: B3 - Vector Search (Weaviate)

**⚠️ B2 머지 완료 후 시작**

**Developer: 개발 및 PR 생성**
```bash
# main 최신 변경사항 반영
git checkout feature/week01-happy-path
git pull origin main

# B3 작업 시작
/dev-exec id:B3 impl:local out:orchestrator/

# 구현 내용:
# - svc_vector.py 구현
# - Weaviate 연동
# - 벡터 검색 로직

# DOD 검증
/dev-check id:B3

# 결과 로깅
/dev-log id:B3 result:success note:"Vector search working, top_k=5, latency 120ms"

# PR 생성
/dev-pr head:feature/week01-happy-path title:"B3: Vector Search with Weaviate" base:main
```

**체크리스트**:
- [ ] `svc_vector.py` 구현
- [ ] Weaviate 연결 성공
- [ ] 벡터 검색 테스트 통과

**Reviewer: 리뷰 및 머지**
```bash
# B3 PR 리뷰
/rev-quick pr:104
/rev-approve pr:104 note:"Vector search integrated successfully."

# 승인 후 GitHub에서 머지
```

---

#### Cycle 5: B4 - Template Render

**⚠️ B3 머지 완료 후 시작**

**Developer: 개발 및 PR 생성**
```bash
# main 최신 변경사항 반영
git checkout feature/week01-happy-path
git pull origin main

# B4 작업 시작
/dev-exec id:B4 impl:local out:orchestrator/

# 구현 내용:
# - 템플릿 렌더링 로직
# - Jinja2 템플릿 엔진 사용
# - reply_template → final_reply_text

# DOD 검증
/dev-check id:B4

# 결과 로깅
/dev-log id:B4 result:success note:"Template rendering complete"

# PR 생성
/dev-pr head:feature/week01-happy-path title:"B4: Reply Template Rendering" base:main
```

**체크리스트**:
- [ ] 템플릿 렌더링 로직 구현
- [ ] 동적 변수 치환 테스트 통과

**Reviewer: 리뷰 및 머지**
```bash
# B4 PR 리뷰
/rev-quick pr:105
/rev-approve pr:105 note:"Template rendering works correctly."

# 승인 후 GitHub에서 머지
```

---

#### Cycle 6: B5 - TTS Synthesize (Piper)

**⚠️ B4 머지 완료 후 시작**

**Developer: 개발 및 PR 생성**
```bash
# main 최신 변경사항 반영
git checkout feature/week01-happy-path
git pull origin main

# B5 작업 시작
/dev-exec id:B5 impl:local out:orchestrator/

# 구현 내용:
# - svc_tts.py 구현
# - Piper 연동
# - 텍스트 → 오디오 변환

# DOD 검증
/dev-check id:B5

# 결과 로깅
/dev-log id:B5 result:success note:"TTS working, p95=600ms"

# PR 생성
/dev-pr head:feature/week01-happy-path title:"B5: TTS Synthesis with Piper" base:main
```

**체크리스트**:
- [ ] `svc_tts.py` 구현
- [ ] Piper 연결 성공
- [ ] 음성 합성 테스트 통과
- [ ] p95 < 1500ms

**Reviewer: 리뷰 및 머지**
```bash
# B5 PR 리뷰
/rev-quick pr:106
/rev-approve pr:106 note:"TTS synthesis working well within performance target."

# 승인 후 GitHub에서 머지
```

---

#### Cycle 7: B6 - Orchestrate API (전체 파이프라인 통합)

**⚠️ B1~B5 모두 머지 완료 후 시작**

**Developer: 개발 및 PR 생성**
```bash
# main 최신 변경사항 반영
git checkout feature/week01-happy-path
git pull origin main

# B6 작업 시작
/dev-exec id:B6 impl:local out:orchestrator/

# 구현 내용:
# - router_voice.py 완성
# - STT → Embedding → Vector Search → Template → TTS 파이프라인
# - /voice/infer 엔드포인트 구현

# DOD 검증
/dev-check id:B6

# E2E 테스트
/dev-e2e audio:data/samples/hello.wav top_k:5 out:reports/B6_e2e.json

# 결과 로깅
/dev-log id:B6 result:success note:"Full pipeline working, p95=1420ms"

# PR 생성
/dev-pr head:feature/week01-happy-path title:"B6: Complete Voice Inference Pipeline" base:main
```

**체크리스트**:
- [ ] 전체 파이프라인 통합
- [ ] `/voice/infer` API 동작
- [ ] E2E 테스트 통과
- [ ] p95 < 1500ms

**Reviewer: 리뷰 및 머지**
```bash
# B6 PR 리뷰 (가장 중요 - 전체 파이프라인 검증)
/rev-test

# E2E 테스트 재실행
/dev-e2e audio:data/samples/complex_query.wav

# 성능 검증 후 승인
/rev-approve pr:107 note:"Full pipeline working perfectly. Week 01 complete! 🎉"

# 승인 후 GitHub에서 머지
```

**변경 요청 예시** (성능 미달 시):
```bash
/rev-request-changes pr:107 reason:"p95 latency 1650ms exceeds 1500ms target. Please optimize STT or Vector Search."
```

---

### Phase 3: 주간 회고 (PL)

#### Step 3-1: 주간 성과 리뷰
```bash
# Week 01 리뷰 실행
/pl-review week:01

# 생성되는 내용:
# - 완료된 작업: A2, B1, B2, B3, B4, B5, B6
# - 성공 지표 달성 여부
# - 다음 주 우선순위

# 리뷰 결과를 main에 바로 커밋
git add docs/task_master/metrics/perf_summary.md
git commit -m "review: Week 01 성과 리뷰 완료"
git push origin main
```

**기대 출력**:
```markdown
## Week 01 성과 요약

### 완료된 작업 (7/7)
- ✅ A2: Config Setup
- ✅ B1: STT Infer
- ✅ B2: Embedding
- ✅ B3: Vector Search
- ✅ B4: Template Render
- ✅ B5: TTS Synthesize
- ✅ B6: Orchestrate API

### 성능 지표
- `/voice/infer` p95: 1420ms ✅ (목표: 1500ms)
- Intent 매칭 정확도: 0.87 ✅ (목표: 0.85)
- 파이프라인 성공률: 98%

### 다음 주 계획
- Week 02: LLM Fallback 및 Parameter Tuning
```

#### Step 3-2: task_flow.md 상태 업데이트
```bash
# task_flow.md 파일 수동 업데이트
# A2, B1~B6 작업 상태를 ⏳ → ✅ 로 변경
```

---

## 🔄 Week 02: 백업/튜닝 (간략 버전)

### Phase 1: 계획 수립 (PL)
```bash
# 대기 중인 작업 확인 (Week 01 완료 후)
/pl-pick status:⏳

# Week 02 계획 생성 (C1, C2만 선택)
/pl-plan week:02 ids:C1,C2

# 계획 문서를 main에 바로 커밋
git add docs/week_plans/week_02_fallback.md
git commit -m "plan: Week 02 계획 수립 - 백업/튜닝"
git push origin main
```

### Phase 2: 반복 개발 사이클 (Developer ↔ Reviewer)

**C1과 C2 각각 개발 → 리뷰 → 머지 사이클로 진행**

#### C1 - LLM Fallback 구현
```bash
# Developer: 원샷 개발 (dev-exec + check + e2e + pr + log)
/dev-run id:C1 slug:llm-fallback audio:data/samples/ambiguous_query.wav

# Reviewer: 리뷰 및 머지
/rev-quick pr:108
/rev-approve pr:108
```

#### C2 - Parameter Tuning (C1 머지 후)
```bash
# Developer
/dev-run id:C2 slug:param-tuning
# 실험: INTENT_THRESH 조정, TOPK 최적화, LLM 폴백률 < 30% 달성

# Reviewer
/rev-quick pr:109
/rev-approve pr:109
```

### Phase 3: 회고 (PL)
```bash
/pl-review week:02
```

---

## 🔄 Week 03: 모니터링 강화

### Phase 1: 계획 수립 (PL)
```bash
# Week 03 계획 생성 (B6 확장)
/pl-plan week:03 ids:B6-extend

# 계획 문서를 main에 바로 커밋
git add docs/week_plans/week_03_monitoring.md
git commit -m "plan: Week 03 계획 수립 - 모니터링 강화"
git push origin main
```

### Phase 2: 반복 개발 사이클 (Developer ↔ Reviewer)
```bash
# Developer: 메트릭 수집 추가
/dev-exec id:B6-extend impl:local
# 구현: Prometheus 메트릭, 레이턴시 히스토그램, 정확도 게이지, 에러율 카운터

/dev-check id:B6-extend
/dev-pr head:feature/monitoring title:"Add Prometheus Metrics"

# Reviewer: 리뷰 및 머지
/rev-quick pr:110
/rev-approve pr:110
```

### Phase 3: 회고 (PL)
```bash
/pl-review week:03
```

---

## 🔄 Week 04: Intent 설계 완성

### Phase 1: 계획 수립 (PL)
```bash
# 대기 중인 작업 확인
/pl-pick status:⏳

# Week 04 계획 생성 (D1, D2)
/pl-plan week:04 ids:D1,D2

# 계획 문서를 main에 바로 커밋
git add docs/week_plans/week_04_intent_design.md
git commit -m "plan: Week 04 계획 수립 - Intent 설계 완성"
git push origin main
```

### Phase 2: 반복 개발 사이클 (Developer ↔ Reviewer)

**D1과 D2 각각 개발 → 리뷰 → 머지 사이클로 진행**

#### D1 - Intent Define
```bash
# Developer
/dev-exec id:D1 impl:local
# 구현: seed.yaml 규격 정의, 발리데이터, intents/importer.py

/dev-check id:D1
/dev-pr head:feature/intent-define title:"D1: Intent Definition System"

# Reviewer: 리뷰 및 머지
/rev-quick pr:111
/rev-approve pr:111
```

#### D2 - Intent Test (D1 머지 후)
```bash
# Developer
/dev-exec id:D2 impl:local
# 구현: 회귀테스트 프레임워크, 발화 매칭 테스트, CI/CD 통합

/dev-check id:D2
/dev-pr head:feature/intent-test title:"D2: Intent Regression Tests"

# Reviewer: 리뷰 및 머지
/rev-quick pr:112
/rev-approve pr:112
```

### Phase 3: 회고 (PL)
```bash
/pl-review week:04
```

---

## 🎯 빠른 참조 (Quick Reference)

### 일일 개발 루틴
```bash
# 아침: 오늘 작업 확인
/pl-pick status:🔄

# 개발: 작업 실행 (원샷)
/dev-run id:B1 slug:task-name

# 저녁: 결과 로깅
/dev-log id:B1 result:success note:"Daily progress"
```

### 주간 루틴
```bash
# 월요일: 주간 계획 (PL)
/pl-pick status:⏳          # 대기 작업 확인
/pl-plan week:XX            # ids 없이 자동으로 pick 결과 사용 ✨
git add docs/week_plans/week_XX_*.md
git commit -m "plan: Week XX 계획 수립"
git push origin main        # 계획 문서는 바로 main에 커밋

# 또는 특정 작업만 선택
/pl-plan week:XX ids:B1,B2,B3  # 명시적으로 지정

# 화~목: 개발 & 리뷰 (Developer/Reviewer)
/dev-run + /rev-quick       # 코드는 PR 프로세스 진행

# 금요일: 회고 (PL)
/pl-review week:XX
git add docs/task_master/metrics/perf_summary.md
git commit -m "review: Week XX 성과 리뷰"
git push origin main        # 리뷰 문서도 바로 main에 커밋
```

### 긴급 핫픽스
```bash
# 1. 긴급 브랜치 생성
/util-worktree-add path:worktrees/hotfix branch:hotfix/critical-bug

# 2. 수정 및 PR
/dev-pr head:hotfix/critical-bug title:"Hotfix: Critical Bug" base:main

# 3. 빠른 리뷰 및 머지
/rev-quick pr:XXX

# 4. 워크트리 정리
/util-worktree-remove path:worktrees/hotfix
```

---

## 📊 체크리스트 템플릿

### 주간 시작 체크리스트
- [ ] Docker 환경 기동 (`make up`)
- [ ] 가상환경 활성화 (`make venv && make deps`)
- [ ] 주간 계획 문서 확인
- [ ] 워크트리 준비
- [ ] 의존성 확인

### 작업 완료 체크리스트
- [ ] DOD 검증 통과 (`/dev-check`)
- [ ] E2E 테스트 통과 (`/dev-e2e`)
- [ ] 결과 로깅 (`/dev-log`)
- [ ] PR 생성 (`/dev-pr`)
- [ ] 코드 리뷰 요청

### PR 리뷰 체크리스트
- [ ] 테스트 실행 (`/rev-test`)
- [ ] 성능 지표 확인
- [ ] 코드 품질 확인
- [ ] 승인 또는 변경 요청
- [ ] 머지 후 브랜치 삭제

### 주간 종료 체크리스트
- [ ] 모든 PR 머지 확인
- [ ] 주간 리뷰 실행 (`/pl-review`)
- [ ] task_flow.md 상태 업데이트
- [ ] 다음 주 계획 준비
- [ ] 워크트리 정리

---

## 🚨 트러블슈팅 시나리오

### 시나리오 1: DOD 검증 실패
```bash
# 문제: /dev-check id:B1 실패
# 해결:
1. 에러 로그 확인
2. 테스트 재실행
3. 코드 수정
4. 재검증
5. 통과 시 진행

# 차단 시 로깅
/dev-log id:B1 result:blocked note:"DOD check failed: test coverage < 80%"
```

### 시나리오 2: E2E 테스트 실패
```bash
# 문제: /dev-e2e 실패
# 해결:
1. 오디오 파일 확인
2. 파이프라인 각 단계 개별 테스트
3. 로그 분석
4. 수정 후 재테스트

/dev-e2e audio:data/samples/test.wav top_k:3
```

### 시나리오 3: PR 변경 요청 받음
```bash
# Reviewer가 변경 요청
# 해결:
1. 피드백 확인
2. 코드 수정
3. 재검증
4. PR 업데이트
5. 재리뷰 요청

# 수정 후
/dev-check id:B1
git push origin feature/B1-stt-whisper
# Reviewer에게 알림
```

---

## 🔀 Git 워크플로우 가이드

### PL (Project Lead) - 문서는 바로 main에 커밋
```bash
# 주간 계획 수립
/pl-plan week:01 ids:A2,B1,B2
git add docs/week_plans/
git commit -m "plan: Week 01 계획 수립"
git push origin main  ✅ PR 없이 직접 푸시

# 주간 리뷰
/pl-review week:01
git add docs/task_master/metrics/
git commit -m "review: Week 01 성과 리뷰"
git push origin main  ✅ PR 없이 직접 푸시
```

**이유**:
- 📝 계획/리뷰 문서는 실행 코드가 아님
- 🚀 팀원들이 즉시 확인하고 작업 시작 가능
- 👔 PL의 고유 권한과 책임
- 📊 Git 히스토리로 계획 변경 이력 추적

### Developer - 코드는 PR 프로세스 필수
```bash
# 피처 브랜치에서 작업
git checkout -b feature/B1-stt-whisper
/dev-exec id:B1
/dev-check id:B1
/dev-pr head:feature/B1-stt-whisper title:"B1: STT Implementation"
# ⚠️ PR 생성 후 리뷰 대기, 직접 main 푸시 금지
```

**이유**:
- 🔍 코드 품질 보증 (리뷰 필수)
- ✅ DOD 검증 및 테스트 통과 확인
- 🤝 팀원 간 지식 공유
- 🛡️ main 브랜치 보호

### Reviewer - 승인 후 머지
```bash
# PR 리뷰 및 승인
/rev-quick pr:42
# 승인 시 GitHub에서 머지 또는
git checkout main
git merge feature/B1-stt-whisper
git push origin main
```

---

## 📚 참고 문서

- **명령어 상세**: [COMMAND_README.md](../.claude/commands/COMMAND_README.md)
- **Task Flow**: [task_flow.md](task_master/task_flow.md)
- **API 명세**: [API_SPEC.md](API_SPEC.md)
- **아키텍처**: [ARCHITECTURE.md](ARCHITECTURE.md)

---

## 🎓 학습 곡선

### 초급 (1주차)
- 기본 명령어 사용 (`/dev-exec`, `/dev-check`, `/dev-pr`)
- 단계별 개발 프로세스 이해
- PR 리뷰 참여

### 중급 (2-3주차)
- 원샷 개발 (`/dev-run`)
- 병렬 개발 (워크트리 활용)
- 성능 튜닝 및 최적화

### 고급 (4주차+)
- 자동화된 워크플로우 구축
- CI/CD 파이프라인 통합
- 프로젝트 리드 역할

---

**💡 Tip**: 이 가이드를 북마크하고 개발 중 자주 참조하세요!

