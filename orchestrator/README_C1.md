# C1: LLM Fallback Implementation

**Status**: ✅ Implemented
**Version**: 1.0
**Date**: 2025-10-26

---

## Overview

The C1 LLM Fallback module provides intelligent response generation when intent matching confidence is below threshold. It integrates multiple LLM providers (OpenAI, Anthropic, Ollama) with sophisticated fallback logic to ensure robust voice assistant responses even when vector search confidence is low.

###

 Key Features

- **Multi-Provider LLM Support**: OpenAI GPT-4-turbo (primary), Anthropic Claude, Ollama (local)
- **Intelligent Fallback Logic**: Three-tier decision system based on confidence thresholds
- **Response Caching**: Reduces API costs and latency for common queries
- **Graceful Degradation**: Default messages when LLM unavailable
- **Comprehensive Error Handling**: Timeout, rate limit, and provider-specific errors
- **Statistics Tracking**: Monitor fallback rates and LLM usage

---

## Architecture

### Decision Flow

```
User Query → STT → Embedding → Vector Search → Intent Matching
                                                      ↓
                                                  Confidence?
                                                      ↓
                          ┌──────────────────────────┼──────────────────────────┐
                          ↓                          ↓                          ↓
                  ≥ INTENT_THRESH          ≥ FALLBACK_THRESH            < FALLBACK_THRESH
                  (default: 0.75)           (default: 0.50)               (very low)
                          ↓                          ↓                          ↓
                  Use Intent Template          LLM Fallback              Default Message
                   "현재 시각은 14:30"        "시간을 확인해드리겠습니다"    "죄송합니다..."
```

### Components

1. **svc_llm.py** (395 lines)
   - LLM provider abstraction
   - OpenAI, Anthropic, Ollama integration
   - Response validation and caching
   - Error handling with retries

2. **fallback_handler.py** (247 lines)
   - Three-tier fallback decision logic
   - Statistics tracking
   - Conversation history management
   - Graceful degradation

3. **router_voice.py** (Updated)
   - Pipeline integration with fallback handler
   - Response metadata enrichment

4. **schema.py** (Updated)
   - Added `fallback_source` and `fallback_metadata` fields

---

## Configuration

### Environment Variables

```bash
# LLM Provider Configuration
LLM_PROVIDER=openai              # openai|anthropic|ollama|claude-cli (default: ollama)
LLM_MODEL=gpt-4-turbo            # Model name (provider-specific defaults)
LLM_API_KEY=sk-...               # API key for cloud providers
LLM_MAX_TOKENS=200               # Max response tokens (default: 200)
LLM_TEMPERATURE=0.7              # Temperature 0.0-1.0 (default: 0.7)
LLM_TIMEOUT=5.0                  # Request timeout seconds (default: 5.0)
LLM_BASE_URL=http://localhost:11434  # Ollama base URL
LLM_CACHE_ENABLED=true           # Enable response caching (default: true)
LLM_MAX_RESPONSE_LENGTH=500      # Max response length (default: 500)

# Fallback Configuration
INTENT_THRESH=0.75               # Confidence threshold for intent matching
FALLBACK_ENABLED=true            # Enable LLM fallback (default: true)
FALLBACK_THRESH=0.50             # Minimum confidence for LLM fallback
FALLBACK_MAX_HISTORY=5           # Conversation turns to include (default: 5)

# System Prompt
LLM_SYSTEM_PROMPT="You are a helpful voice assistant..."
```

### Provider-Specific Configuration

#### OpenAI
```bash
LLM_PROVIDER=openai
LLM_MODEL=gpt-4-turbo
LLM_API_KEY=sk-proj-...
```

#### Anthropic
```bash
LLM_PROVIDER=anthropic
LLM_MODEL=claude-3-sonnet-20240229
LLM_API_KEY=sk-ant-...
```

#### Ollama (Local)
```bash
LLM_PROVIDER=ollama
LLM_MODEL=qwen2.5:7b-instruct
LLM_BASE_URL=http://localhost:11434
# No API key required
```

#### Claude subscription CLI
See [docs/LLM_SUBSCRIPTION_CLI.md](../docs/LLM_SUBSCRIPTION_CLI.md).

---

## Usage

### Basic Voice Inference with Fallback

```python
from orchestrator.router_voice import voice_infer
from orchestrator.schema import VoiceInferRequest

# Create request with base64 audio
request = VoiceInferRequest(
    bytes="<base64_audio>",
    audio_format="wav"
)

# Make inference
response = await voice_infer(request)

# Check fallback source
if response.fallback_source == "intent":
    print(f"Used intent template: {response.candidates[0].id}")
elif response.fallback_source == "llm":
    print(f"LLM fallback: {response.fallback_metadata['llm_model']}")
    print(f"Tokens used: {response.fallback_metadata['llm_tokens']}")
elif response.fallback_source == "default":
    print("Used default message (very low confidence)")
```

### Direct LLM Service Usage

```python
from orchestrator.svc_llm import get_llm_service

llm = get_llm_service()

# Simple backoff (returns text only)
response_text = llm.backoff("지금 몇 시야?")

# Full response with metadata
response = llm.generate_response(
    user_text="What time is it?",
    conversation_history=[
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi, how can I help?"}
    ],
    context={"user_id": "123"}
)

print(f"Response: {response.text}")
print(f"Tokens: {response.tokens_used}")
print(f"Latency: {response.latency_ms}ms")
print(f"Cached: {response.cached}")
```

### Fallback Handler Usage

```python
from orchestrator.fallback_handler import get_fallback_handler

handler = get_fallback_handler()

# Handle fallback decision
result = handler.handle_fallback(
    user_text="지금 몇 시야",
    matched_intent_id="time.current",
    matched_confidence=0.68,
    matched_template="현재 시각은 {{now_hm}}입니다.",
    conversation_history=None
)

print(f"Source: {result.source.value}")
print(f"Response: {result.response_text}")
print(f"Metadata: {result.metadata}")

# Get statistics
stats = handler.get_stats()
print(f"Fallback rate: {stats['fallback_rate']:.1%}")
print(f"LLM success rate: {stats['llm_success_rate']:.1%}")
```

---

## API Response Format

### Voice Inference Response (Updated)

```json
{
  "final_transcript": "지금 몇 시야",
  "candidates": [
    {
      "id": "time.current",
      "score": 0.68,
      "meta": {
        "reply_template": "현재 시각은 {{now_hm}}입니다."
      }
    }
  ],
  "final_reply_text": "네, 시간을 확인해드리겠습니다. 현재 시각은 오후 2시 30분입니다.",
  "tts_audio_b64": "UklGRi4...",
  "fallback_source": "llm",
  "fallback_metadata": {
    "reason": "low_confidence",
    "llm_model": "gpt-4-turbo",
    "llm_provider": "openai",
    "llm_tokens": 45,
    "llm_latency_ms": 850.0,
    "llm_cached": false
  }
}
```

### Fallback Source Values

- **`intent`**: High confidence intent match, used template
- **`llm`**: Low confidence, used LLM-generated response
- **`default`**: Very low confidence or LLM error, used default message

---

## Testing

### Unit Tests

**File**: `tests/test_llm_fallback.py` (26 tests)

Tests cover:
- LLM service initialization and configuration
- OpenAI, Anthropic, Ollama provider integration
- Response caching and validation
- Error handling (timeout, rate limit, empty response)
- Fallback handler decision logic
- Statistics tracking

```bash
# Run unit tests
pytest tests/test_llm_fallback.py -v

# Expected: 26 passed, coverage ≥85%
```

### Integration Tests

**File**: `tests/test_fallback_integration.py` (15 tests)

Tests cover:
- Voice inference pipeline with fallback
- High/low/very-low confidence scenarios
- LLM error recovery
- Configuration validation
- Performance and latency targets

```bash
# Run integration tests
pytest tests/test_fallback_integration.py -v

# Expected: 15 passed, coverage ≥80%
```

### Test Coverage

```bash
# Run all C1 tests with coverage
pytest tests/test_llm_fallback.py tests/test_fallback_integration.py \
  --cov=svc_llm --cov=fallback_handler --cov-report=term-missing

# Target: ≥85% coverage
```

---

## Performance

### Latency Targets

| Metric | Target | Notes |
|--------|--------|-------|
| LLM Fallback p95 | ≤ 2000ms | OpenAI/Anthropic API call |
| Intent Match | ~10ms | No LLM call |
| Default Message | ~1ms | Immediate response |
| Cache Hit | ~1ms | No API call |

### Optimization Strategies

1. **Response Caching**: Enabled by default, reduces API costs and latency
2. **Provider Selection**: Use local Ollama for dev, OpenAI for production
3. **Timeout Configuration**: Set `LLM_TIMEOUT` based on requirements
4. **Token Limits**: Adjust `LLM_MAX_TOKENS` for response length vs. speed

---

## Error Handling

### Error Types

1. **LLMTimeoutError**: Request timeout (>5s default)
   - Retry with exponential backoff
   - Fall back to default message

2. **LLMRateLimitError**: API rate limit exceeded
   - Wait and retry
   - Use alternative provider

3. **LLMProviderError**: API errors (invalid key, network issues)
   - Log error
   - Fall back to default message

### Graceful Degradation

```
LLM Call → Error?
    ↓         ↓
  Success   Fallback to Default Message
    ↓
Response  "죄송합니다. 요청을 처리하는 중 문제가 발생했습니다."
```

---

## Cost Monitoring

### Token Usage Tracking

```python
from orchestrator.fallback_handler import get_fallback_handler

handler = get_fallback_handler()
stats = handler.get_stats()

# Calculate cost (example for OpenAI GPT-4-turbo)
input_cost_per_1m = 10.00  # $10 per 1M tokens
output_cost_per_1m = 30.00  # $30 per 1M tokens

# Estimate from metadata
estimated_cost = (stats['llm_fallbacks'] * 100) / 1_000_000 * input_cost_per_1m

print(f"Estimated cost: ${estimated_cost:.4f}")
```

### Cost Optimization

1. **Enable Caching**: Set `LLM_CACHE_ENABLED=true`
2. **Reduce Max Tokens**: Lower `LLM_MAX_TOKENS` for shorter responses
3. **Adjust Thresholds**: Increase `INTENT_THRESH` to reduce LLM fallbacks
4. **Use Local Models**: Switch to Ollama for dev/testing

---

## Troubleshooting

### Issue: LLM always returns default message

**Cause**: API key not configured or invalid

**Solution**:
```bash
# Check API key is set
echo $LLM_API_KEY

# Set API key
export LLM_API_KEY=sk-proj-...

# Verify provider configuration
export LLM_PROVIDER=openai
```

### Issue: High latency (>2000ms)

**Cause**: Slow LLM API or network issues

**Solution**:
- Reduce `LLM_MAX_TOKENS` to 100-150
- Increase `LLM_TIMEOUT` if legitimate slow responses
- Consider using faster model (gpt-3.5-turbo)
- Enable caching for common queries

### Issue: Too many LLM fallbacks (>30%)

**Cause**: `INTENT_THRESH` too high or vector search issues

**Solution**:
- Lower `INTENT_THRESH` (e.g., 0.70 instead of 0.75)
- Improve intent templates and training data
- Tune vector search parameters (see C2)

---

## Next Steps

### Week 02 Remaining Tasks

1. **C2: Parameter Tuning** (1.5 days)
   - Systematically tune `INTENT_THRESH` and `TOPK`
   - Minimize fallback rate to ≤25%
   - Improve accuracy to ≥90%

2. **Integration with Conversation History**
   - Add conversation state management
   - Pass last N turns to LLM for context

3. **A/B Testing Framework**
   - Test different LLM prompts
   - Compare provider performance
   - Optimize for quality vs. cost

### Future Enhancements

- Multi-turn conversation support
- User profile integration
- Semantic caching (similar queries)
- Streaming LLM responses
- Custom fine-tuned models

---

## References

- **Week 02 Plan**: `docs/task_master/week_plan_02.md`
- **Task Flow**: `docs/task_master/task_flow.md`
- **Implementation Report**: `C1_IMPLEMENTATION_REPORT.md`
- **OpenAI API Docs**: https://platform.openai.com/docs/api-reference
- **Anthropic API Docs**: https://docs.anthropic.com/
- **Ollama Docs**: https://ollama.ai/

---

**Document Version**: 1.0
**Last Updated**: 2025-10-26
**Author**: IntentFlow Development Team
