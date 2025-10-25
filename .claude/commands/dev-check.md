---
description: "Check DOD - Validate Definition of Done and emit a short report"
---

# Developer: Check Definition of Done

Validate that a task implementation meets all DOD criteria.

## Usage
```
/dev-check id:<task_id> [emit:path]
```

## Parameters
- **id** (required): Task ID to validate (e.g., "B1")
- **emit** (optional): Report output path (default: `reports/${id}_check.md`)

## Steps
1. Read task DOD criteria from `docs/task_master/task_flow.md`
2. Run validation checks:
   - **Code Quality**: Linting, formatting
   - **Tests**: Run all tests, check coverage
   - **Functionality**: Verify core features work
   - **Performance**: Check latency/throughput meets targets
   - **Documentation**: README, API docs, comments
3. Generate DOD report with pass/fail for each criterion
4. Write report to output file
5. Return summary status

## Example
```
/dev-check id:B1 emit:reports/B1_check.md
```

## Report Format
```markdown
# DOD Validation Report: B1

**Task**: STT Implementation (Whisper)
**Date**: YYYY-MM-DD
**Status**: ✅ PASS / ❌ FAIL

## Criteria

### ✅ Code Quality
- Linting: Pass
- Formatting: Pass
- Type hints: Pass

### ✅ Tests
- Unit tests: 15/15 pass
- Integration tests: 3/3 pass
- Coverage: 87%

### ✅ Functionality
- Core feature: Works
- Error handling: Implemented
- Edge cases: Covered

### ⚠️ Performance
- Latency p95: 1200ms (target: <1000ms)
- Accuracy: 0.88 (target: >0.90)

### ✅ Documentation
- README: Complete
- API docs: Present
- Comments: Adequate

## Summary
4/5 criteria met. Performance needs optimization.

## Recommendations
- Optimize Whisper model loading (reduce p95)
- Improve accuracy with better preprocessing
```

## Exit Codes
- 0: All DOD criteria met
- 1: Some criteria failed
