---
description: "Aggregate Metrics - Append week progress summary to perf_summary.md"
---

# PL: Aggregate Metrics

Append week progress summary to performance tracking document.

## Usage
```
/pl-review week:<week_num> [append:path]
```

## Parameters
- **week** (required): Week number to review (e.g., "01")
- **append** (optional): Target file (default: `docs/task_master/metrics/perf_summary.md`)

## Steps
1. Read week plan: `docs/task_master/week_plan_${week}.md`
2. Read task log: `logs/task_log.md`
3. Calculate metrics:
   - Tasks completed vs planned
   - Success rate (success/total)
   - Average execution time
   - Blocked tasks
4. Generate summary section
5. Append to `perf_summary.md`

## Example
```
/pl-review week:01 append:docs/task_master/metrics/perf_summary.md
```

## Output Format
```markdown
## Week 01 Summary (YYYY-MM-DD ~ YYYY-MM-DD)

### Completion
- **Planned**: 3 tasks (A1, B1, B2)
- **Completed**: 2 tasks (A1, B1)
- **Success Rate**: 66.7%
- **Blocked**: 1 task (B2)

### Performance
- **Avg Execution**: 1200ms (p95)
- **Accuracy**: 0.88
- **Issues**: [key findings]

### Notes
[Key learnings and blockers]

---
```
