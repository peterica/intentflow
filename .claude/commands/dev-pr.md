---
description: "Create PR - Create a PR with standard body and labels"
---

# Developer: Create Pull Request

Create a pull request with standardized format and labels.

## Usage
```
/dev-pr head:<branch> title:<title> [base:<branch>] [body:path]
```

## Parameters
- **head** (required): Feature branch name (e.g., `feature/B1-stt-whisper`)
- **title** (required): PR title (e.g., "B1: STT(Whisper)")
- **base** (optional): Base branch (default: `main`)
- **body** (optional): Path to PR description file (default: `reports/${head}_check.md`)

## Steps
1. Verify current branch is the feature branch
2. Ensure all changes are committed
3. Push branch to remote: `git push -u origin ${head}`
4. Read PR body from file (DOD check report)
5. Create PR using `gh` CLI:
   ```bash
   gh pr create \
     --base ${base} \
     --head ${head} \
     --title "${title}" \
     --body-file ${body} \
     --label "task:${task_id}" \
     --label "role:Dev"
   ```
6. Output PR URL
7. Log PR creation to task log

## Example
```
/dev-pr head:feature/B1-stt-whisper title:"B1: STT(Whisper)" body:reports/B1_check.md
```

## Auto-Generated Labels
- `task:{id}` - Task identifier
- `role:Dev` - Created by Developer role

## PR Description Template
Uses DOD check report as PR body, which includes:
- Task overview
- Implementation summary
- Test results
- Performance metrics
- DOD validation status

## Output
```
✅ Pull Request Created
URL: https://github.com/owner/repo/pull/42
Title: B1: STT(Whisper)
Base: main ← feature/B1-stt-whisper
Labels: task:B1, role:Dev

Next: Await reviewer feedback
```
