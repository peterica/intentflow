# Configuration Management

## Overview

IntentFlow uses a centralized configuration system that loads settings from environment variables. This document describes how to configure the application.

## Quick Start

1. **Copy the sample environment file:**
   ```bash
   cp .env.sample .env
   ```

2. **Edit `.env` with your settings:**
   ```bash
   vim .env
   ```

3. **Load configuration in your code:**
   ```python
   from orchestrator.config import get_config

   config = get_config()
   print(f"API Port: {config.api.port}")
   ```

## Configuration Sections

### Vector Database (Weaviate)

Configuration for the Weaviate vector database used for intent matching.

```bash
VDB_HOST=http://weaviate      # Weaviate server URL
VDB_PORT=8080                 # Weaviate port
VDB_COLLECTION=intents        # Collection name for intents
INTENT_TOPK=5                 # Number of top candidates to retrieve
INTENT_THRESH=0.85            # Minimum similarity threshold (0.0-1.0)
```

### Speech-to-Text (STT)

Configuration for the speech recognition service.

```bash
STT_BACKEND=faster-whisper    # Backend: faster-whisper, whispercpp, openai
WHISPER_MODEL=large-v3        # Model: large-v3, large-v3-turbo, medium, small
STT_COMPUTE=int8_float16      # Compute type for optimization
```

**Supported backends:**
- `faster-whisper`: Fast CPU/GPU inference with Whisper
- `whispercpp`: C++ implementation for edge devices
- `openai`: OpenAI API (requires API key)

### Embedding Model

Configuration for text embedding generation.

```bash
EMB_MODEL_PATH=/models/bge-small-ko.onnx  # Not used; the model is EMB_MODEL_NAME
EMB_DIM=768                                # Shown by /config only; the model decides
```

### Large Language Model (LLM)

Configuration for the LLM fallback system.

```bash
LLM_PROVIDER=ollama           # Provider: ollama, openai, anthropic, claude-cli (default: ollama)
LLM_MODEL=qwen2.5:3b-instruct # Model name
LLM_MAX_TOKENS=512            # Maximum tokens to generate
LLM_TEMPERATURE=0.2           # Temperature (0.0-2.0)
```

`claude-cli` uses its own variables; see [docs/LLM_SUBSCRIPTION_CLI.md](../docs/LLM_SUBSCRIPTION_CLI.md).

### Text-to-Speech (TTS)

Configuration for voice synthesis.

```bash
TTS_BACKEND=piper             # Backend: piper, xtts
PIPER_URL=http://piper:8081   # Piper service URL
PIPER_MODEL=/voices/ko_KSS.onnx  # Korean voice model
```

**Supported backends:**
- `piper`: Fast, lightweight TTS
- `xtts`: High-quality multi-speaker TTS

### API Server

Configuration for the FastAPI server.

```bash
API_HOST=0.0.0.0              # Host address (0.0.0.0 for all interfaces)
API_PORT=8000                 # Server port
```

### Edge API Keys

```bash
EDGE_API_KEYS=                # Comma separated, one key per device
TOOL_IDEMPOTENCY_TTL_S=300   # Idempotency-Key lifetime of /v1/tools/execute, seconds
EDGE_SESSION_TTL_S=60        # Lifetime of the follow-up context of /v1/edge/query, seconds; 0 is off
```

`POST /v1/edge/query` and `POST /v1/tools/execute` accept `Authorization: Bearer <key>` for any key in the list.
Remove a key and restart to revoke that device. If the list is empty, every request
is rejected with 401. `/health` and `/config` do not use these keys. `/voice/infer` uses the separate optional `VOICE_API_KEYS` setting.

## Usage Examples

### Loading Configuration

```python
from orchestrator.config import get_config

# Get the global config instance (lazy loaded)
config = get_config()

# Access configuration values
print(f"Vector DB: {config.vdb.host}:{config.vdb.port}")
print(f"STT Model: {config.stt.model}")
print(f"API Port: {config.api.port}")
```

### Reloading Configuration

```python
from orchestrator.config import reload_config

# Force reload from environment (useful for testing)
config = reload_config()

# Or reload from a specific .env file
config = reload_config(env_file=".env.test")
```

### Converting to Dictionary

```python
from orchestrator.config import get_config

config = get_config()
config_dict = config.to_dict()

# Use for logging or serialization
import json
print(json.dumps(config_dict, indent=2))
```

### Validation

Configuration is automatically validated when loaded via `get_config()`. If validation fails, a `ValueError` is raised with details about the errors.

```python
from orchestrator.config import load_config, validate_config

config = load_config()
is_valid, errors = validate_config(config)

if not is_valid:
    print("Configuration errors:")
    for error in errors:
        print(f"  - {error}")
```

## Validation Rules

The configuration system validates the following:

### Vector Database
- Port must be 1-65535
- TOPK must be ≥ 1
- Threshold must be 0.0-1.0

### STT
- Backend must be one of: `faster-whisper`, `whispercpp`, `openai`

### Embedding
- Dimension must be ≥ 1

### LLM
- Max tokens must be ≥ 1
- Temperature must be 0.0-2.0

### TTS
- Backend must be one of: `piper`, `xtts`

### API
- Port must be 1-65535

## Docker Configuration

When running in Docker, the `.env` file is automatically loaded. Make sure to mount it or pass environment variables:

```bash
# Using .env file
docker compose up

# Or override specific values
docker compose up -e API_PORT=9000
```

## Environment-Specific Configuration

You can maintain different configurations for different environments:

```bash
# Development
.env.dev

# Testing
.env.test

# Production
.env.prod
```

Load the appropriate file:

```python
from orchestrator.config import reload_config

config = reload_config(env_file=".env.prod")
```

## Testing

Run the configuration tests:

```bash
# Run all config tests
pytest orchestrator/tests/test_config.py -v

# Run specific test
pytest orchestrator/tests/test_config.py::TestConfigLoading::test_load_config_with_defaults -v
```

## Troubleshooting

### Configuration not loading

- Ensure `.env` file exists in the project root
- Check file permissions (must be readable)
- Verify environment variable names match exactly

### Validation errors

- Check the error message for specific validation failures
- Verify numeric values are within valid ranges
- Ensure backend names are spelled correctly

### Docker issues

- Make sure `.env` is not in `.gitignore` for local development
- Check Docker Compose configuration includes `env_file: .env`
- Verify volume mounts for model files are correct

## Best Practices

1. **Never commit `.env` files** - Keep sensitive configuration out of version control
2. **Use `.env.sample`** - Provide a template for team members
3. **Validate early** - Configuration is validated on first access
4. **Use type hints** - The config objects provide full type safety
5. **Document changes** - Update `.env.sample` when adding new config options

## Related Files

- `orchestrator/config.py` - Configuration implementation
- `orchestrator/tests/test_config.py` - Configuration tests
- `.env.sample` - Environment variable template
- `docker-compose.yml` - Docker configuration
