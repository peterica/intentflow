---
description: "Implement Task - Implement task and generate code/tests"
---

# Developer: Implement Task

Implement a task from the week plan with code and tests.

## Usage
```
/dev-exec id:<task_id> [impl:<strategy>] [out:path]
```

## Parameters
- **id** (required): Task ID (e.g., "B1", "A1")
- **impl** (optional): Implementation strategy (default: "whisper")
  - whisper: Whisper-based STT
  - openai: OpenAI API
  - local: Local model
- **out** (optional): Output directory (default: `src/${id}/`)

## Steps
1. Read task definition from `docs/task_master/task_flow.md`
2. Review DOD (Definition of Done) criteria
3. Create feature branch: `feature/${id}-${slug}`
4. Implement code according to task spec:
   - Core functionality
   - Error handling
   - Logging
5. Write tests (unit + integration)
6. Update documentation
7. Run tests to verify DOD
8. Report implementation status

## Example
```
/dev-exec id:B1 impl:whisper out:src/stt/
```

## Output Structure
```
src/${id}/
├── implementation.py    # Core code
├── tests/
│   ├── test_unit.py
│   └── test_integration.py
├── README.md
└── requirements.txt
```

## DOD Validation
Automatically checks:
- ✅ Code compiles/runs without errors
- ✅ Tests pass (coverage >80%)
- ✅ Documentation complete
- ✅ Code review ready
