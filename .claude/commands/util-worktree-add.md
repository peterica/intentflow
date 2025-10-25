---
description: "Add Worktree - Create role-specific worktree (PL/Dev/Reviewer)"
---

# Utility: Add Worktree

Create a role-specific git worktree for parallel development.

## Usage
```
/util-worktree-add path:<worktree_path> branch:<branch_name>
```

## Parameters
- **path** (required): Worktree directory path (e.g., `worktrees/dev-A`)
- **branch** (required): Branch to checkout (e.g., `feature/B1-stt-whisper`)

## Steps
1. Validate worktree path doesn't exist
2. Create worktree directory
3. Add git worktree:
   ```bash
   git worktree add ${path} ${branch}
   ```
4. Verify worktree is ready
5. Output worktree info

## Example
```
/util-worktree-add path:worktrees/dev-A branch:feature/B1-stt-whisper
```

## Worktree Structure
```
intentflow/
├── .git/              # Main repo
├── worktrees/
│   ├── dev-A/         # Developer worktree A
│   ├── dev-B/         # Developer worktree B
│   ├── reviewer/      # Reviewer worktree
│   └── pl/            # PL worktree
└── ...
```

## Use Cases

### Developer Parallel Work
```bash
# Dev A works on B1
/util-worktree-add path:worktrees/dev-A branch:feature/B1-stt-whisper

# Dev B works on B2 simultaneously
/util-worktree-add path:worktrees/dev-B branch:feature/B2-intent-model
```

### Reviewer Isolation
```bash
# Reviewer tests PR without affecting main workspace
/util-worktree-add path:worktrees/reviewer branch:feature/B1-stt-whisper
```

## Output
```
✅ Worktree Created

Path: worktrees/dev-A
Branch: feature/B1-stt-whisper
Status: Ready

Commands:
  cd worktrees/dev-A
  # Start working in isolated environment
```

## Benefits
- 🔄 Parallel development without branch switching
- 🧪 Test PRs without disrupting main workspace
- 👥 Multi-developer collaboration
- 🚀 Faster context switching
