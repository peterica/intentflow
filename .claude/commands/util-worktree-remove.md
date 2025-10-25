---
description: "Remove Worktree - Safely remove a worktree directory"
---

# Utility: Remove Worktree

Safely remove a git worktree when work is complete.

## Usage
```
/util-worktree-remove path:<worktree_path>
```

## Parameters
- **path** (required): Worktree directory to remove (e.g., `worktrees/dev-A`)

## Steps
1. Verify worktree exists
2. Check for uncommitted changes:
   - If changes exist, warn user
   - Prompt for confirmation
3. Remove git worktree:
   ```bash
   git worktree remove ${path}
   ```
4. Clean up directory if needed
5. Verify removal complete

## Example
```
/util-worktree-remove path:worktrees/dev-A
```

## Safety Checks

### Uncommitted Changes
```
⚠️ Warning: Uncommitted Changes Detected

worktrees/dev-A has uncommitted changes:
  M src/stt/implementation.py
  M tests/test_unit.py

Options:
  1. Commit changes first
  2. Stash changes
  3. Force remove (DESTRUCTIVE)

Cancel removal? [Y/n]
```

### Active Branch
```
⚠️ Warning: Active Branch

worktrees/dev-A is on branch: feature/B1-stt-whisper
This branch exists only in this worktree.

Options:
  1. Merge to main first
  2. Keep branch (push to remote)
  3. Delete branch (DESTRUCTIVE)

Continue? [y/N]
```

## Success Output
```
✅ Worktree Removed

Path: worktrees/dev-A
Branch: feature/B1-stt-whisper
Status: Cleaned up

Remaining worktrees:
  - worktrees/dev-B (feature/B2-intent-model)
  - worktrees/reviewer (main)
```

## Use Cases
- ✅ After PR is merged
- ✅ Task complete, cleanup workspace
- ✅ Switch to different task
- ⚠️ NOT before committing important changes

## Related Commands
- `/util-worktree-add` - Create new worktree
- `git worktree list` - List all worktrees
