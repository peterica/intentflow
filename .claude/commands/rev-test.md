---
description: "Re-run Tests for Review - Re-run validation tests for the PR under review"
---

# Reviewer: Re-run Tests

Re-run validation tests for a PR under review.

## Usage
```
/rev-test [intent:<intent>] [report:path]
```

## Parameters
- **intent** (optional): Specific intent to test (e.g., "greeting")
- **report** (optional): Report output path (default: `reports/review_test.md`)

## Steps
1. Checkout the PR branch
2. Install dependencies
3. Run test suite:
   - Unit tests: All or intent-specific
   - Integration tests
   - E2E tests with sample audio
4. Measure performance:
   - Latency (p50, p95, p99)
   - Accuracy metrics
   - Error rates
5. Validate against thresholds:
   - Latency < 1500ms (p95)
   - Accuracy > 0.85
   - Error rate < 5%
6. Generate test report
7. Write to output file

## Example
```
/rev-test intent:greeting report:reports/review_intent_test.md
```

## Report Format
```markdown
# Review Test Report

**PR**: #42
**Branch**: feature/B1-stt-whisper
**Date**: 2025-10-25
**Intent**: greeting (optional: all)

## Test Results

### Unit Tests
- ✅ 15/15 pass
- Coverage: 87%

### Integration Tests
- ✅ 3/3 pass

### E2E Tests
- Audio: samples/hello.wav
- STT: "hello" (confidence: 0.95)
- Intent: greeting (score: 0.92)
- Latency: 630ms

## Performance

| Metric | Value | Threshold | Status |
|--------|-------|-----------|--------|
| p50 latency | 420ms | <800ms | ✅ |
| p95 latency | 630ms | <1500ms | ✅ |
| p99 latency | 780ms | <2000ms | ✅ |
| Accuracy | 0.92 | >0.85 | ✅ |
| Error rate | 2% | <5% | ✅ |

## Verdict
✅ All tests pass
✅ Performance within thresholds
✅ Ready for approval
```
