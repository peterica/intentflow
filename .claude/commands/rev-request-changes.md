---
description: "Request Changes - Request changes with a reason"
---

# Reviewer: Request Changes

Request changes to a pull request with detailed feedback.

## Usage
```
/rev-request-changes pr:<pr_number> reason:"<detailed_reason>"
```

## Parameters
- **pr** (required): PR number (e.g., 42)
- **reason** (required): Detailed explanation of required changes

## Steps
1. Verify PR exists
2. Identify specific issues:
   - Test failures
   - Performance issues
   - Code quality problems
   - Documentation gaps
3. Request changes using `gh` CLI:
   ```bash
   gh pr review ${pr} --request-changes --body "${reason}"
   ```
4. Log request in task log
5. Update PR status
6. Notify developer

## Example
```
/rev-request-changes pr:42 reason:"Fallback rate >30%. Tune INTENT_THRESH. Current p95 latency 1800ms exceeds 1500ms target."
```

## Feedback Template
```markdown
### Changes Required

**Performance Issues:**
- ❌ p95 latency: 1800ms (target: <1500ms)
- ❌ Fallback rate: 32% (target: <20%)

**Specific Actions:**
1. Optimize Whisper model loading
2. Tune INTENT_THRESH parameter (currently too strict)
3. Add caching for repeated requests

**Tests Required:**
- Re-run E2E tests after optimization
- Verify fallback rate improvement

**Documentation:**
- Update performance metrics in README
- Document INTENT_THRESH tuning rationale

Please address these issues and push updates. I'll re-review once fixed.
```

## Output
```
🔄 Changes Requested: PR #42

**PR**: B1: STT(Whisper)
**Reviewer**: @reviewer
**Issues**: 3 performance/config issues

Feedback posted to PR. Developer notified.

Next: Developer addresses feedback → Push updates → Re-review
```

## Tracking
- PR status: Changes requested
- Task status remains 🔄 in task_flow.md
- Log entry created in task_log.md
