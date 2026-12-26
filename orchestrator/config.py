"""
IntentFlow Configuration Management

Handles environment variable loading and configuration validation.
"""

import logging
import os
from typing import Dict, Any, Optional
from dataclasses import dataclass
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# Single source of the LLM provider and model defaults.
DEFAULT_LLM_PROVIDER = "ollama"
DEFAULT_LLM_MODELS = {
    "openai": "gpt-4-turbo",
    "anthropic": "claude-3-sonnet-20240229",
    "ollama": "qwen2.5:7b-instruct",
    "claude-cli": "haiku",
}


def get_llm_provider() -> str:
    """Return the provider selected by LLM_PROVIDER."""
    return os.getenv("LLM_PROVIDER", DEFAULT_LLM_PROVIDER).lower()


def get_llm_model(provider: str) -> str:
    """
    Return LLM_MODEL, or the default model for the given provider.

    claude-cli reads LLM_CLI_MODEL instead: /v1/edge/query keeps using Ollama next
    to it, and LLM_MODEL stays the Ollama model.
    """
    return os.getenv(
        "LLM_CLI_MODEL" if provider == "claude-cli" else "LLM_MODEL",
        DEFAULT_LLM_MODELS.get(provider, DEFAULT_LLM_MODELS[DEFAULT_LLM_PROVIDER])
    )


@dataclass
class VectorDBConfig:
    """Vector Database Configuration"""
    host: str
    port: int
    collection: str
    topk: int
    threshold: float


@dataclass
class STTConfig:
    """Speech-to-Text Configuration"""
    backend: str
    model: str
    compute: str


@dataclass
class EmbeddingConfig:
    """Embedding Model Configuration"""
    model_path: str
    dim: int


@dataclass
class LLMConfig:
    """Large Language Model Configuration"""
    backend: str
    model: str
    max_tokens: int
    temperature: float


@dataclass
class TTSConfig:
    """Text-to-Speech Configuration"""
    backend: str
    url: str
    model: str


@dataclass
class APIConfig:
    """API Server Configuration"""
    port: int
    host: str = "0.0.0.0"


@dataclass
class Config:
    """Main Configuration Container"""
    vdb: VectorDBConfig
    stt: STTConfig
    embedding: EmbeddingConfig
    llm: LLMConfig
    tts: TTSConfig
    api: APIConfig

    def to_dict(self) -> Dict[str, Any]:
        """Convert config to dictionary"""
        return {
            "vdb": {
                "host": self.vdb.host,
                "port": self.vdb.port,
                "collection": self.vdb.collection,
                "topk": self.vdb.topk,
                "threshold": self.vdb.threshold,
            },
            "stt": {
                "backend": self.stt.backend,
                "model": self.stt.model,
                "compute": self.stt.compute,
            },
            "embedding": {
                "model_path": self.embedding.model_path,
                "dim": self.embedding.dim,
            },
            "llm": {
                "backend": self.llm.backend,
                "model": self.llm.model,
                "max_tokens": self.llm.max_tokens,
                "temperature": self.llm.temperature,
            },
            "tts": {
                "backend": self.tts.backend,
                "url": self.tts.url,
                "model": self.tts.model,
            },
            "api": {
                "port": self.api.port,
                "host": self.api.host,
            }
        }


def load_config(env_file: Optional[str] = None) -> Config:
    """
    Load configuration from environment variables.

    Args:
        env_file: Optional path to .env file

    Returns:
        Config object with all settings
    """
    # Load .env file if specified or use default
    if env_file:
        load_dotenv(env_file)
    else:
        load_dotenv()

    # Vector DB Configuration
    vdb = VectorDBConfig(
        host=os.getenv("VDB_HOST", "http://weaviate"),
        port=int(os.getenv("VDB_PORT", "8080")),
        collection=os.getenv("VDB_COLLECTION", "intents"),
        topk=int(os.getenv("INTENT_TOPK", "5")),
        threshold=float(os.getenv("INTENT_THRESH", "0.85")),
    )

    # STT Configuration
    stt = STTConfig(
        backend=os.getenv("STT_BACKEND", "faster-whisper"),
        model=os.getenv("WHISPER_MODEL", "large-v3"),
        compute=os.getenv("STT_COMPUTE", "int8_float16"),
    )

    # Embedding Configuration
    embedding = EmbeddingConfig(
        model_path=os.getenv("EMB_MODEL_PATH", "/models/bge-small-ko.onnx"),
        dim=int(os.getenv("EMB_DIM", "384")),
    )

    # LLM Configuration
    if "LLM_BACKEND" in os.environ and "LLM_PROVIDER" not in os.environ:
        logger.warning("LLM_BACKEND is no longer read; set LLM_PROVIDER instead")
    llm_provider = get_llm_provider()
    llm = LLMConfig(
        backend=llm_provider,
        model=get_llm_model(llm_provider),
        max_tokens=int(os.getenv("LLM_MAX_TOKENS", "512")),
        temperature=float(os.getenv("LLM_TEMPERATURE", "0.2")),
    )

    # TTS Configuration
    tts = TTSConfig(
        backend=os.getenv("TTS_BACKEND", "piper"),
        url=os.getenv("PIPER_URL", "http://piper:8081"),
        model=os.getenv("PIPER_MODEL", "/voices/ko_KSS.onnx"),
    )

    # API Configuration
    api = APIConfig(
        port=int(os.getenv("API_PORT", "8000")),
        host=os.getenv("API_HOST", "0.0.0.0"),
    )

    config = Config(
        vdb=vdb,
        stt=stt,
        embedding=embedding,
        llm=llm,
        tts=tts,
        api=api,
    )

    return config


def validate_config(config: Config) -> tuple[bool, list[str]]:
    """
    Validate configuration settings.

    Args:
        config: Config object to validate

    Returns:
        Tuple of (is_valid, list of error messages)
    """
    errors = []

    # Validate VDB settings
    if config.vdb.port < 1 or config.vdb.port > 65535:
        errors.append(f"Invalid VDB port: {config.vdb.port}")

    if config.vdb.topk < 1:
        errors.append(f"Invalid TOPK value: {config.vdb.topk}")

    if not (0.0 <= config.vdb.threshold <= 1.0):
        errors.append(f"Invalid threshold: {config.vdb.threshold}")

    # Validate STT settings
    valid_stt_backends = ["faster-whisper", "whispercpp", "openai"]
    if config.stt.backend not in valid_stt_backends:
        errors.append(f"Invalid STT backend: {config.stt.backend}")

    # Validate Embedding settings
    if config.embedding.dim < 1:
        errors.append(f"Invalid embedding dimension: {config.embedding.dim}")

    # Validate LLM settings
    if config.llm.max_tokens < 1:
        errors.append(f"Invalid LLM max_tokens: {config.llm.max_tokens}")

    if not (0.0 <= config.llm.temperature <= 2.0):
        errors.append(f"Invalid LLM temperature: {config.llm.temperature}")

    # Validate TTS settings
    valid_tts_backends = ["piper", "xtts"]
    if config.tts.backend not in valid_tts_backends:
        errors.append(f"Invalid TTS backend: {config.tts.backend}")

    # Validate API settings
    if config.api.port < 1 or config.api.port > 65535:
        errors.append(f"Invalid API port: {config.api.port}")

    return len(errors) == 0, errors


# Global config instance (lazy loaded)
_config: Optional[Config] = None


def get_config() -> Config:
    """
    Get the global configuration instance.
    Loads config on first call.

    Returns:
        Config object
    """
    global _config
    if _config is None:
        _config = load_config()
        is_valid, errors = validate_config(_config)
        if not is_valid:
            raise ValueError(f"Invalid configuration: {', '.join(errors)}")
    return _config


def reload_config(env_file: Optional[str] = None) -> Config:
    """
    Force reload configuration from environment.

    Args:
        env_file: Optional path to .env file

    Returns:
        New Config object
    """
    global _config
    _config = load_config(env_file)
    is_valid, errors = validate_config(_config)
    if not is_valid:
        raise ValueError(f"Invalid configuration: {', '.join(errors)}")
    return _config
