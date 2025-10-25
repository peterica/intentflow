---
description: "E2E Simulate /voice/infer - Run end-to-end API simulation using sample audio"
---

# Developer: E2E API Simulation

Run end-to-end simulation of the `/voice/infer` API endpoint.

## Usage
```
/dev-e2e audio:<path> [top_k:<n>] [out:path]
```

## Parameters
- **audio** (required): Path to sample audio file (e.g., `samples/hello.wav`)
- **top_k** (optional): Number of intent predictions (default: 5)
- **out** (optional): Report output (default: `reports/e2e_${now}.json`)

## Steps
1. Validate audio file exists and format is supported
2. Simulate API call flow:
   - **STT**: Convert audio → text
   - **Intent**: Predict top_k intents with scores
   - **Response**: Generate API response
3. Measure performance:
   - Total latency
   - Component breakdown (STT time, Intent time)
   - Memory usage
4. Validate response:
   - Schema correctness
   - Intent confidence thresholds
   - Fallback handling
5. Generate test report
6. Write results to output file

## Example
```
/dev-e2e audio:samples/hello.wav top_k:5 out:reports/B1_e2e.json
```

## Output Format
```json
{
  "timestamp": "2025-10-25T12:00:00Z",
  "audio_file": "samples/hello.wav",
  "results": {
    "stt": {
      "text": "hello",
      "confidence": 0.95,
      "latency_ms": 450
    },
    "intent": {
      "predictions": [
        {"intent": "greeting", "score": 0.92},
        {"intent": "casual_talk", "score": 0.65}
      ],
      "latency_ms": 180
    },
    "total_latency_ms": 630,
    "memory_mb": 512
  },
  "validation": {
    "schema": "pass",
    "confidence": "pass",
    "fallback": "pass"
  },
  "status": "success"
}
```

## Success Criteria
- ✅ Total latency < 1500ms
- ✅ Top intent confidence > 0.7
- ✅ All validations pass
