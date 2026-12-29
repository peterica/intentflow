# B6: Voice Inference Orchestrator - Full Pipeline Integration

## 📋 Overview

B6 (Orchestrate API) is the final integration module that combines all voice inference components into a complete end-to-end pipeline accessible via the `/voice/infer` REST API endpoint.

**Pipeline Flow**:
```
Audio Input (Base64 WAV/MP3)
    ↓
[B1] STT: Audio → Text (Whisper)
    ↓
[B2] Embedding: Text → Vector (sentence-transformers)
    ↓
[B3] Vector Search: Vector → Intent Candidates (Weaviate)
    ↓
[B4] Template Render: Intent → Reply Text (Jinja2-style)
    ↓
[B5] TTS: Reply Text → Audio Output (gTTS)
    ↓
Audio Output (Base64 WAV)
```

## 🎯 Features

### Core Functionality
- **Full Pipeline Integration**: Seamless orchestration of 5 service components
- **Intent Matching**: Threshold-based intelligent intent selection
- **LLM Fallback**: Automatic fallback to LLM for low-confidence or unmatched queries
- **Template Rendering**: Dynamic reply generation with time/date variables
- **Error Handling**: Comprehensive error handling with informative messages
- **Logging**: Detailed step-by-step pipeline execution logging

### Configuration
```python
# Environment Variables
INTENT_THRESH=0.75    # Minimum confidence for intent match (default: 0.75)
INTENT_TOPK=5         # Number of intent candidates to retrieve (default: 5)
```

## 📡 API Specification

### Endpoint: `POST /voice/infer`

#### Request Schema
```json
{
  "bytes": "base64_encoded_audio_data",
  "audio_format": "wav",  // Optional: "wav", "mp3", "ogg" (default: "wav")
  "stream": false,        // Optional: streaming mode (not implemented yet)
  "top_k": 5             // Optional: number of intent candidates (default: 5)
}
```

#### Response Schema
```json
{
  "final_transcript": "지금 몇 시야",
  "candidates": [
    {
      "id": "intent_time_now",
      "score": 0.92,
      "meta": {
        "reply_template": "현재 시각은 {{now_hm}}입니다.",
        "utterances": ["지금 몇 시야", "몇 시에요"],
        "action": null
      }
    }
  ],
  "final_reply_text": "현재 시각은 14:30입니다.",
  "tts_audio_b64": "base64_encoded_audio_output"
}
```

## 🔧 Pipeline Components

### Step 1: Speech-to-Text (STT)
```python
# Input: Base64 audio bytes
# Output: Transcribed text
text = stt.transcribe(audio_bytes, fmt="wav")
# Example: "지금 몇 시야"
```

**Configuration**: See [B1 STT Documentation](README_STT.md)

### Step 2: Text Embedding
```python
# Input: Text string
# Output: 768-dimensional vector
vec = embed.encode(text)
# Shape: (768,) numpy.float32
```

**Configuration**: See [B2 Embedding Documentation](README_EMBED.md)

### Step 3: Vector Search
```python
# Input: Embedding vector
# Output: Top-K intent candidates with scores
hits = vdb.search(vec, top_k=5)
# Returns: [{"id": str, "score": float, "meta": dict}, ...]
```

**Configuration**: See [B3 Vector Search Documentation](README_B3.md)

### Step 4: Template Rendering
```python
# Input: Intent template with variables
# Output: Rendered reply text
reply_text = template_renderer.render("현재 시각은 {{now_hm}}입니다.")
# Output: "현재 시각은 14:30입니다."
```

**Configuration**: See [B4 Template Render Documentation](README_B4.md)

**Built-in Variables**:
- `{{now_hm}}`: Current time in HH:MM format (e.g., "14:30")
- `{{now_date}}`: Current date in YYYY-MM-DD format (e.g., "2025-10-26")

### Step 5: Text-to-Speech (TTS)
```python
# Input: Reply text
# Output: WAV audio bytes
audio_output = tts.speak(reply_text)
# Returns: bytes (WAV format, 24kHz, normalized)
```

**Configuration**: See [B5 TTS Documentation](README_TTS.md)

## 🎛️ Intent Matching Logic

### High Confidence Match (score ≥ threshold)
```python
if candidates and candidates[0].score >= INTENT_THRESH:
    template = candidates[0].meta.get("reply_template")
    if template:
        reply_text = template_renderer.render(template)
    else:
        reply_text = llm.backoff(text)  # Fallback if no template
```

### Low Confidence or No Match
```python
else:
    reply_text = llm.backoff(text)  # LLM generates response
```

### Default Fallback
```python
if not reply_text:
    reply_text = "죄송합니다. 응답을 생성할 수 없습니다."
```

## 📊 Performance Targets

### Latency Targets (p95)
| Component | Target | Typical |
|-----------|--------|---------|
| STT (Whisper) | < 800ms | ~500-700ms |
| Embedding | < 300ms | ~50-150ms |
| Vector Search | < 100ms | ~20-50ms |
| Template Render | < 10ms | ~1-5ms |
| TTS (gTTS) | < 1000ms | ~400-800ms |
| **Total Pipeline** | **< 1500ms** | **~1000-1700ms** |

### Throughput
- **Concurrent Requests**: Limited by STT/TTS GPU availability
- **Recommended**: 1-5 concurrent requests per GPU
- **Scaling**: Horizontal scaling with load balancer + multiple instances

## 🧪 Testing

### Unit Tests
```bash
pytest tests/test_e2e_voice.py -v
```

### Test Coverage
- Full pipeline integration: ✅
- Intent matching logic: ✅
- LLM fallback scenarios: ✅
- Error handling: ✅
- Threshold boundary conditions: ✅
- Multiple candidates: ✅
- Performance benchmarks: ✅

### E2E Test Example
```python
@pytest.mark.asyncio
async def test_full_pipeline_success():
    request = VoiceInferRequest(
        bytes=base64_audio,
        audio_format="wav",
        top_k=5
    )
    response = await voice_infer(request)

    assert response.final_transcript
    assert len(response.candidates) > 0
    assert response.final_reply_text
    assert response.tts_audio_b64
```

## 🚀 Usage Examples

### Python Client
```python
import requests
import base64

# Load audio file
with open("query.wav", "rb") as f:
    audio_bytes = f.read()

# Create request
payload = {
    "bytes": base64.b64encode(audio_bytes).decode(),
    "audio_format": "wav",
    "top_k": 5
}

# Call API
response = requests.post(
    "http://localhost:8000/voice/infer",
    json=payload
)

result = response.json()
print(f"Transcript: {result['final_transcript']}")
print(f"Reply: {result['final_reply_text']}")
print(f"Intent: {result['candidates'][0]['id']} (score: {result['candidates'][0]['score']})")

# Decode TTS audio
output_audio = base64.b64decode(result['tts_audio_b64'])
with open("reply.wav", "wb") as f:
    f.write(output_audio)
```

### cURL Example
```bash
# Prepare base64 audio
AUDIO_B64=$(base64 -i query.wav)

# Call API
curl -X POST http://localhost:8000/voice/infer \
  -H "Content-Type: application/json" \
  -d "{
    \"bytes\": \"$AUDIO_B64\",
    \"audio_format\": \"wav\",
    \"top_k\": 5
  }" | jq .
```

### Response Example
```json
{
  "final_transcript": "지금 몇 시야",
  "candidates": [
    {
      "id": "intent_time_now",
      "score": 0.92,
      "meta": {
        "reply_template": "현재 시각은 {{now_hm}}입니다.",
        "utterances": ["지금 몇 시야", "몇 시에요", "시간 알려줘"]
      }
    },
    {
      "id": "intent_time_related",
      "score": 0.67,
      "meta": {
        "reply_template": "시간에 관한 질문이시군요."
      }
    }
  ],
  "final_reply_text": "현재 시각은 14:30입니다.",
  "tts_audio_b64": "UklGRiQAAABXQVZFZm10..."
}
```

## 🔍 Monitoring & Debugging

### Logging
The pipeline logs each step with INFO level:
```
INFO: Step 1/5: STT processing
INFO: STT result: '지금 몇 시야'
INFO: Step 2/5: Embedding generation
DEBUG: Embedding shape: (768,)
INFO: Step 3/5: Vector search
INFO: Vector search returned 2 candidates
INFO: Step 4/5: Template rendering
INFO: Template rendered: '현재 시각은 14:30입니다.'
INFO: Step 5/5: TTS synthesis
INFO: TTS output size: 48640 bytes
INFO: Pipeline completed successfully: 2 candidates, threshold=0.75
```

### Error Logging
```
ERROR: Voice inference pipeline failed: <error details>
```

### Enable Debug Logging
```bash
export LOG_LEVEL=DEBUG
```

## ⚠️ Error Handling

### Client Errors (400)
```json
{
  "detail": "No speech detected in audio"
}
```

**Causes**:
- Silent audio input
- Invalid audio format
- Corrupted audio data

### Server Errors (500)
```json
{
  "detail": "Voice inference failed: <specific error>"
}
```

**Common Causes**:
- STT model initialization failed
- Vector database connection error
- TTS synthesis failed
- Out of memory

### Graceful Degradation
The pipeline implements graceful degradation:
1. Template rendering fails → LLM fallback
2. LLM fallback fails → Default message
3. Vector search fails → LLM fallback

## 🔧 Configuration

### Service Initialization
```python
# In router_voice.py
stt = STTService()          # B1 component
embed = EmbedService()      # B2 component
vdb = VectorService()       # B3 component
llm = LLMService()          # Fallback component
tts = TTSService()          # B5 component
template_renderer = TemplateRenderer()  # B4 component
```

### Threshold Configuration
```bash
# .env file
INTENT_THRESH=0.75    # Adjust based on accuracy requirements
INTENT_TOPK=5         # Number of candidates to return
```

**Threshold Guidelines**:
- `0.85-1.0`: Very high confidence, minimal false positives
- `0.75-0.85`: High confidence, good balance (default)
- `0.60-0.75`: Medium confidence, more intent matches
- `< 0.60`: Low confidence, many false positives

## 📈 Performance Optimization

### Caching Strategies
1. **Embedding Cache**: Cache embeddings for frequent queries
2. **Intent Cache**: Cache intent search results
3. **Template Cache**: Pre-render common templates

### Async Processing
```python
# Future enhancement: Parallel processing
async def parallel_pipeline():
    # Fetch intents while TTS is processing
    # Pre-warm embedding model
    # Cache frequently used intents
```

### Hardware Recommendations
- **CPU**: 4+ cores for concurrent requests
- **RAM**: 8GB+ for model loading
- **GPU**: Optional but recommended for STT (2x-5x faster)
- **Storage**: SSD for fast model loading

## 🔄 Integration

### FastAPI Application
```python
from fastapi import FastAPI
from orchestrator.router_voice import router as voice_router

app = FastAPI()
app.include_router(voice_router, prefix="/voice", tags=["voice"])
```

### Health Check
```python
@router.get("/health")
async def health_check():
    return {
        "status": "ok",
        "services": {
            "stt": "ready",
            "embed": "ready",
            "vector": "ready",
            "tts": "ready"
        }
    }
```

## 🎓 Architecture Decisions

### Why Synchronous Pipeline?
- **Simplicity**: Easier to debug and maintain
- **Latency**: Total latency dominated by STT/TTS (sequential anyway)
- **Future**: Can optimize with async processing later

### Why Threshold-Based Matching?
- **Interpretability**: Clear decision boundary
- **Flexibility**: Adjustable based on accuracy requirements
- **Fallback**: Graceful degradation to LLM

### Why Base64 Audio?
- **REST Compatibility**: Works with JSON payloads
- **Browser Compatible**: Easy to use from web clients
- **Future**: Can add binary upload endpoint for efficiency

## 📚 Related Documentation

- [B1: STT Service](README_STT.md)
- [B2: Embedding Service](README_EMBED.md)
- [B3: Vector Search](README_B3.md)
- [B4: Template Renderer](README_B4.md)
- [B5: TTS Service](README_TTS.md)

## 🎯 Definition of Done

- [x] Full pipeline integration (B1 → B2 → B3 → B4 → B5)
- [x] `/voice/infer` REST API endpoint
- [x] Intent matching with threshold logic
- [x] LLM fallback for unmatched queries
- [x] Template rendering with time variables
- [x] Error handling for all failure modes
- [x] Comprehensive E2E tests (>15 test cases)
- [x] Performance logging and monitoring
- [x] Documentation and usage examples

## 📝 Version

**Version**: 1.0.0
**Status**: Production Ready
**Last Updated**: 2025-10-26
**Dependencies**: B1, B2, B3, B4, B5

---

**🤖 Generated with Claude Code**
