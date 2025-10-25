---
description: "Quick Review (test→approve) - Run tests and approve if all thresholds pass"
---

# Reviewer: Quick Review

Fast-track review: run tests and auto-approve if all checks pass.

## Usage
```
/rev-quick pr:<pr_number> [intent:<intent>]
```

## Parameters
- **pr** (required): PR number to review (e.g., 42)
- **intent** (optional): Specific intent to test (default: all)

## Steps

### 1. Run Tests
Execute: `/rev-test intent:${intent}`
- Unit tests
- Integration tests
- E2E tests
- Performance validation

### 2. Auto-Decision
If **all checks pass**:
- Execute: `/rev-approve pr:${pr} note:"Auto-approved: All tests pass"`
- Status: ✅ Approved

If **any check fails**:
- Execute: `/rev-request-changes pr:${pr} reason:"[failures]"`
- Status: 🔄 Changes requested

## Example
```
/rev-quick pr:42 intent:greeting
```

## Success Flow
```
🔍 Quick Review: PR #42

[1/2] Running Tests...
  ✅ Unit: 15/15 pass
  ✅ Integration: 3/3 pass
  ✅ E2E: greeting intent pass
  ✅ Performance: All thresholds met

[2/2] Auto-Approval...
  ✅ PR #42 approved
  💬 Comment: Auto-approved: All tests pass

✅ Quick Review Complete
Status: Ready to merge
```

## Failure Flow
```
🔍 Quick Review: PR #42

[1/2] Running Tests...
  ✅ Unit: 15/15 pass
  ✅ Integration: 3/3 pass
  ❌ E2E: Latency 1800ms > 1500ms
  ❌ Performance: p95 threshold exceeded

[2/2] Changes Requested...
  🔄 PR #42 needs changes
  💬 Feedback: Performance issues detected

🔄 Quick Review: Changes Required
Developer notified. Awaiting fixes.
```

## Validation Thresholds
- Latency p95 < 1500ms
- Accuracy > 0.85
- Error rate < 5%
- Test coverage > 80%
- All tests pass

## Use Cases
- ✅ Small, low-risk PRs
- ✅ Well-tested features
- ✅ Time-sensitive reviews
- ❌ Major architectural changes
- ❌ Security-critical code
