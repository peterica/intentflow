---
description: "Pick Tasks - List/select tasks by status from task_flow.md"
---

# PL: Pick Tasks

List and select tasks by status from [docs/task_master/task_flow.md](docs/task_master/task_flow.md).

## Usage
```
/pl-pick [status:⏳|🔄|✅|⚠️] [out:path]
```

## Parameters
- **status** (optional): Task status emoji (default: ⏳)
  - ⏳ = Pending
  - 🔄 = In Progress
  - ✅ = Completed
  - ⚠️ = Blocked
- **out** (optional): Output path (default: `tmp/pick.json`)

## Steps
1. Read `docs/task_master/task_flow.md`
2. Parse and filter tasks by requested status
3. Format as JSON array with task IDs, titles, and metadata
4. Write to output file
5. Display summary table

## Example
```
/pl-pick status:⏳ out:tmp/pick_week01.json
```

## Output Format
```json
{
  "status": "⏳",
  "count": 3,
  "tasks": [
    {"id": "A1", "title": "...", "priority": "high"},
    {"id": "B1", "title": "...", "priority": "medium"}
  ]
}
```
