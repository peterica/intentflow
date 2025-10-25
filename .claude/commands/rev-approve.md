---
description: "Approve PR - Approve PR after validation passes"
---

# Reviewer: Approve Pull Request

Approve a pull request after validation passes.

## Usage
```
/rev-approve pr:<pr_number> [note:"..."]
```

## Parameters
- **pr** (required): PR number to approve (e.g., 42)
- **note** (optional): Approval comment (e.g., "All checks passed")

## Steps
1. Verify PR exists and is reviewable
2. Confirm all checks passed:
   - CI/CD pipeline: ✅
   - Tests: ✅
   - Code review: ✅
3. Approve PR using `gh` CLI:
   ```bash
   gh pr review ${pr} --approve --body "${note}"
   ```
4. Optional: Auto-merge if configured
5. Log approval action
6. Notify team (if configured)

## Example
```
/rev-approve pr:42 note:"All checks passed. Great work!"
```

## Approval Checklist (Auto-verified)
- ✅ All tests pass
- ✅ Performance meets thresholds
- ✅ Code quality standards met
- ✅ Documentation updated
- ✅ No security issues

## Output
```
✅ PR #42 Approved

**PR**: B1: STT(Whisper)
**Author**: @developer
**Reviewer**: @reviewer
**Comment**: All checks passed. Great work!

Status: Ready to merge
Next: Merge to main
```

## Post-Approval Actions
- PR is ready to merge
- Task status updated to ✅ in task_flow.md
- Team notified via configured channels
