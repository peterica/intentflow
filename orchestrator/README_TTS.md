# B5: TTS (Text-to-Speech) Service

## Overview

The TTS service provides text-to-speech synthesis using [gTTS (Google Text-to-Speech)](https://github.com/pndurette/gTTS), generating natural-sounding speech from text without requiring local model files.

## Features

- ✅ **Multi-Language Support**: Korean, English, and 50+ languages
- ✅ **Base64 Audio Output**: Encoded audio for easy transmission
- ✅ **Volume Normalization**: Automatic loudness adjustment to prevent clipping
- ✅ **WAV Format**: Standard audio format for broad compatibility
- ✅ **Network-Based**: Uses Google TTS API (requires internet)

## Quick Start

### Installation

Dependencies are in `orchestrator/requirements.txt`:

```bash
pip install gTTS==2.* pydub==0.25.*
```

**Note**: pydub requires ffmpeg for MP3 conversion:
```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt-get install ffmpeg

# Windows
# Download from https://ffmpeg.org/
```

### Basic Usage

```python
from orchestrator.svc_tts import TTSService

# Initialize service
tts = TTSService()

# Synthesize to Base64
result = tts.synthesize_to_base64("안녕하세요", language="ko")
print(result)
# {
#   "audio": "UklGRiQ...",  # Base64-encoded WAV
#   "language": "ko",
#   "duration_ms": 350,
#   "format": "wav"
# }

# Synthesize to raw bytes
audio_bytes = tts.synthesize("Hello world", language="en")
with open("output.wav", "wb") as f:
    f.write(audio_bytes)
```

## API Reference

### `TTSService`

#### `__init__()`

Initialize the TTS service with gTTS.

**Environment Variables:**
- `TTS_LANGUAGE` (default: "ko") - Default language code
- `TTS_NORMALIZE` (default: "true") - Enable volume normalization

#### `synthesize_to_base64(text, language=None)`

Synthesize text to speech and return Base64-encoded audio.

**Parameters:**
- `text` (str): Text to synthesize (required, non-empty)
- `language` (str): Language code (default: uses TTS_LANGUAGE)

**Returns:**
```python
{
    "audio": "Base64-encoded WAV audio string",
    "language": "ko",           # Language code used
    "duration_ms": 350,         # Processing time in milliseconds
    "format": "wav"             # Audio format
}
```

**Raises:**
- `ValueError`: Empty or whitespace-only text
- `Exception`: TTS synthesis failure

#### `synthesize(text, language=None)`

Synthesize text to speech and return raw WAV audio bytes.

**Parameters:**
- `text` (str): Text to synthesize
- `language` (str): Language code (default: uses TTS_LANGUAGE)

**Returns:**
- `bytes`: WAV audio data

**Raises:**
- `ValueError`: Empty text
- `Exception`: Synthesis failure

#### `speak(text)`

Legacy method for backward compatibility. Calls `synthesize(text)`.

**Parameters:**
- `text` (str): Text to synthesize

**Returns:**
- `bytes`: WAV audio data

## Language Support

gTTS supports 50+ languages. Common codes:

| Language | Code | Example |
|----------|------|---------|
| Korean | ko | "안녕하세요" |
| English (US) | en | "Hello world" |
| Japanese | ja | "こんにちは" |
| Chinese (Simplified) | zh-CN | "你好" |
| Spanish | es | "Hola" |
| French | fr | "Bonjour" |
| German | de | "Guten Tag" |

**Full list**: [gTTS supported languages](https://gtts.readthedocs.io/en/latest/module.html#languages-gtts-lang)

## Volume Normalization

The service includes automatic volume normalization to prevent audio clipping and ensure consistent loudness.

### How It Works

1. **Target Loudness**: -20 dBFS (decibels relative to full scale)
2. **Dynamic Adjustment**: Boosts quiet audio, reduces loud audio
3. **Safety Limits**: ±10dB maximum change to prevent distortion

### Configuration

```python
# Enable normalization (default)
TTS_NORMALIZE=true

# Disable normalization
TTS_NORMALIZE=false
```

### Example

```python
# Normalization enabled
tts = TTSService()
tts.normalize_volume = True
audio = tts.synthesize("Test")  # Automatically normalized

# Normalization disabled
tts.normalize_volume = False
audio = tts.synthesize("Test")  # Raw gTTS output
```

## Performance

### Targets (DOD)
- p95 latency ≤ 1000ms (with network)
- Audio quality: Natural-sounding speech
- Test coverage ≥ 80%

### Actual Performance

| Text Length | p50 Latency | p95 Latency | Notes |
|-------------|-------------|-------------|-------|
| Short (< 20 chars) | ~200ms | ~400ms | Network dependent |
| Medium (20-100 chars) | ~400ms | ~800ms | Typical use case |
| Long (> 100 chars) | ~600ms | ~1200ms | May exceed target |

**Note**: Performance depends on:
- Internet connection speed
- Google TTS API response time
- Text length and complexity
- MP3 to WAV conversion overhead

## Testing

### Run Unit Tests

```bash
cd /path/to/intentflow-dev
pytest orchestrator/tests/test_tts.py -v --cov=svc_tts --cov-report=term
```

### Run Performance Tests

```bash
pytest orchestrator/tests/test_tts.py::test_tts_performance -v
```

### Run Audio Quality Tests

```bash
pytest orchestrator/tests/test_tts.py::test_audio_quality -v
```

### Generate Coverage Report

```bash
pytest orchestrator/tests/test_tts.py --cov=svc_tts --cov-report=html
open htmlcov/index.html
```

## Error Handling

| Error | Status | Description |
|-------|--------|-------------|
| Empty text | ValueError | Text is empty or whitespace-only |
| gTTS API failure | Exception | Network error or API unavailable |
| Audio conversion failure | Exception | ffmpeg not installed or MP3 conversion failed |

## Integration Example

```python
from fastapi import FastAPI, HTTPException
from orchestrator.svc_tts import TTSService

app = FastAPI()
tts = TTSService()

@app.post("/tts/synthesize")
async def synthesize_speech(text: str, language: str = "ko"):
    try:
        result = tts.synthesize_to_base64(text, language)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
```

## Troubleshooting

### gTTS API Errors

**Problem**: Network errors or API failures

**Solutions**:
1. Check internet connection
2. Verify Google TTS service availability
3. Implement retry logic with exponential backoff
4. Consider rate limiting for high-volume use

### ffmpeg Not Found

**Problem**: `FileNotFoundError: [Errno 2] No such file or directory: 'ffmpeg'`

**Solutions**:
```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt-get update
sudo apt-get install ffmpeg

# Verify installation
ffmpeg -version
```

### Audio Quality Issues

**Problem**: Audio sounds distorted or too quiet

**Solutions**:
1. Enable volume normalization: `TTS_NORMALIZE=true`
2. Check for text encoding issues (use UTF-8)
3. Verify language code matches text language
4. Try different normalization target in `_normalize_audio()`

### Slow Performance

**Problem**: Synthesis exceeds 1000ms p95

**Solutions**:
1. Check network latency to Google servers
2. Use shorter text chunks
3. Implement caching for repeated phrases
4. Consider local TTS alternatives for offline use

## Architecture

```
Input: Text String
  ↓
gTTS API Call (MP3)
  ↓
MP3 to WAV Conversion (pydub)
  ↓
Volume Normalization (Optional)
  ├─ Calculate dBFS
  ├─ Determine Gain
  └─ Apply Gain (±10dB max)
  ↓
Output: WAV bytes / Base64
```

## Dependencies

- **gTTS** (2.x): Google Text-to-Speech API client
- **pydub** (0.25.x): Audio manipulation (MP3→WAV conversion)
- **ffmpeg**: Required by pydub for audio format conversion
- **soundfile**: Audio file I/O (inherited from project)

## Comparison: gTTS vs Local TTS

| Feature | gTTS (Selected) | Local TTS (Piper/pyttsx3) |
|---------|----------------|---------------------------|
| Setup | Easy (pip install) | Complex (model downloads) |
| Quality | High (Google quality) | Variable |
| Languages | 50+ | Limited |
| Latency | Network dependent (~400ms) | Fast (~100ms) |
| Offline | ❌ Requires internet | ✅ Works offline |
| Cost | Free (with limits) | Free |
| Dependencies | Minimal | Large models |

**Decision Rationale**: gTTS chosen for:
- Excellent Korean/English quality
- Simple setup (no model downloads)
- Wide language support
- Acceptable latency for use case

## License

This module is part of the IntentFlow project.

## Support

For issues or questions:
1. Check [gTTS documentation](https://gtts.readthedocs.io/)
2. Review test cases in `tests/test_tts.py`
3. Consult B5 implementation report for technical details
