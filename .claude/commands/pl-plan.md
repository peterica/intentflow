---
description: "Generate Week Plan - Create week_plan_<week>.md using selected task IDs"
---

# PL: Generate Week Plan

Create a week plan document using selected task IDs from task_flow.md.

## Usage
```
/pl-plan week:<week_num> ids:<id1,id2,...> [out:path]
```

## Parameters
- **week** (required): Week number (e.g., "01", "02")
- **ids** (required): Comma-separated task IDs (e.g., "A1,B1,B2")
- **out** (optional): Output path (default: `docs/task_master/week_plan_${week}.md`)

## Steps
1. Read `docs/task_master/task_flow.md` to get full task details
2. For each task ID in the list:
   - Extract title, description, DOD, priority
   - Calculate estimated effort
3. Generate week plan document with:
   - Week overview
   - Task breakdown
   - Timeline
   - Dependencies
   - Risk assessment
4. Write to output file

## Example
```
/pl-plan week:01 ids:A1,B1,B2 out:docs/task_master/week_plan_01.md
```

## Output Template
```markdown
# Week 01 Plan

## Overview
- Tasks: 3
- Total Effort: X days
- Priority: High

## Tasks
### A1: [Title]
**Priority**: High
**Effort**: 2d
**DOD**: [criteria]

[Similar for B1, B2...]

## Timeline
- Mon-Tue: A1
- Wed-Thu: B1
- Fri: B2

## Dependencies
[Task dependency graph]

## Risks
[Potential blockers]
```
