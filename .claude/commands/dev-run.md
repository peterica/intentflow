---
description: "Dev Pipeline (exec→check→e2e→pr) - Complete development workflow"
---

# Developer: Full Pipeline

Run complete development pipeline: implement → validate → test → PR.

## Usage
```
/dev-run id:<task_id> slug:<branch_slug> [audio:path]
```

## Parameters
- **id** (required): Task ID (e.g., "B1")
- **slug** (required): Branch slug (e.g., "stt-whisper")
- **audio** (optional): Audio file for E2E test (default: `samples/hello.wav`)

## Pipeline Steps

### 1. Implementation
Execute: `/dev-exec id:${id}`
- Create feature branch: `feature/${id}-${slug}`
- Implement code and tests
- Generate implementation in `src/${id}/`

### 2. DOD Validation
Execute: `/dev-check id:${id}`
- Run all validation checks
- Generate report: `reports/${id}_check.md`
- **Gate**: Must pass before continuing

### 3. E2E Testing
Execute: `/dev-e2e audio:${audio}`
- Simulate API workflow
- Measure performance
- Generate report: `reports/${id}_e2e.json`

### 4. Create PR
Execute: `/dev-pr head:feature/${id}-${slug} title:"${id}: ${title}"`
- Push branch to remote
- Create PR with DOD report
- Apply labels

### 5. Log Result
Execute: `/dev-log id:${id} result:success`
- Record completion
- Update task status

## Example
```
/dev-run id:B1 slug:stt-whisper audio:samples/hello.wav
```

## Pipeline Output
```
🚀 Developer Pipeline: B1

[1/5] Implementation... ✅
  → Code: src/B1/
  → Tests: 18 pass

[2/5] DOD Validation... ✅
  → Report: reports/B1_check.md
  → Status: 4/5 criteria met

[3/5] E2E Testing... ✅
  → Latency: 630ms
  → Accuracy: 0.92

[4/5] Create PR... ✅
  → PR #42: https://github.com/.../pull/42

[5/5] Logging... ✅
  → Updated: logs/task_log.md

✅ Pipeline Complete
Next: Await reviewer feedback on PR #42
```

## Error Handling
- If DOD validation fails, pipeline stops
- If E2E tests fail, report issues but continue
- All steps are logged for troubleshooting
