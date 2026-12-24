"""
Tests for configuration management
"""

import os
import pytest
from unittest.mock import patch
from orchestrator.config import (
    load_config,
    validate_config,
    get_config,
    reload_config,
    Config,
    VectorDBConfig,
    STTConfig,
    EmbeddingConfig,
    LLMConfig,
    TTSConfig,
    APIConfig,
)


class TestConfigLoading:
    """Test configuration loading from environment variables"""

    def test_load_config_with_defaults(self):
        """Test loading config with all default values"""
        with patch.dict(os.environ, {}, clear=True):
            config = load_config()

            assert config.vdb.host == "http://weaviate"
            assert config.vdb.port == 8080
            assert config.vdb.collection == "intents"
            assert config.vdb.topk == 5
            assert config.vdb.threshold == 0.85

            assert config.stt.backend == "faster-whisper"
            assert config.stt.model == "large-v3"
            assert config.stt.compute == "int8_float16"

            assert config.embedding.model_path == "/models/bge-small-ko.onnx"
            assert config.embedding.dim == 384

            assert config.llm.backend == "ollama"
            assert config.llm.model == "qwen2.5:7b-instruct"
            assert config.llm.max_tokens == 512
            assert config.llm.temperature == 0.2

            assert config.tts.backend == "piper"
            assert config.tts.url == "http://piper:8081"
            assert config.tts.model == "/voices/ko_KSS.onnx"

            assert config.api.port == 8000
            assert config.api.host == "0.0.0.0"

    def test_load_config_with_custom_values(self):
        """Test loading config with custom environment variables"""
        custom_env = {
            "VDB_HOST": "http://custom-weaviate",
            "VDB_PORT": "9090",
            "VDB_COLLECTION": "custom_intents",
            "INTENT_TOPK": "10",
            "INTENT_THRESH": "0.75",
            "STT_BACKEND": "whispercpp",
            "WHISPER_MODEL": "medium",
            "STT_COMPUTE": "int8",
            "EMB_MODEL_PATH": "/custom/model.onnx",
            "EMB_DIM": "512",
            "LLM_PROVIDER": "openai",
            "LLM_MODEL": "gpt-4",
            "LLM_MAX_TOKENS": "1024",
            "LLM_TEMPERATURE": "0.7",
            "TTS_BACKEND": "xtts",
            "PIPER_URL": "http://custom-tts:9091",
            "PIPER_MODEL": "/custom/voice.onnx",
            "API_HOST": "127.0.0.1",
            "API_PORT": "9000",
        }

        with patch.dict(os.environ, custom_env, clear=True):
            config = load_config()

            assert config.vdb.host == "http://custom-weaviate"
            assert config.vdb.port == 9090
            assert config.vdb.collection == "custom_intents"
            assert config.vdb.topk == 10
            assert config.vdb.threshold == 0.75

            assert config.stt.backend == "whispercpp"
            assert config.stt.model == "medium"
            assert config.stt.compute == "int8"

            assert config.embedding.model_path == "/custom/model.onnx"
            assert config.embedding.dim == 512

            assert config.llm.backend == "openai"
            assert config.llm.model == "gpt-4"
            assert config.llm.max_tokens == 1024
            assert config.llm.temperature == 0.7

            assert config.tts.backend == "xtts"
            assert config.tts.url == "http://custom-tts:9091"
            assert config.tts.model == "/custom/voice.onnx"

            assert config.api.host == "127.0.0.1"
            assert config.api.port == 9000

    def test_config_to_dict(self):
        """Test converting config to dictionary"""
        with patch.dict(os.environ, {}, clear=True):
            config = load_config()
            config_dict = config.to_dict()

            assert isinstance(config_dict, dict)
            assert "vdb" in config_dict
            assert "stt" in config_dict
            assert "embedding" in config_dict
            assert "llm" in config_dict
            assert "tts" in config_dict
            assert "api" in config_dict

            assert config_dict["vdb"]["host"] == "http://weaviate"
            assert config_dict["api"]["port"] == 8000


class TestConfigValidation:
    """Test configuration validation"""

    def test_validate_valid_config(self):
        """Test validation of valid configuration"""
        config = Config(
            vdb=VectorDBConfig(
                host="http://weaviate",
                port=8080,
                collection="intents",
                topk=5,
                threshold=0.85,
            ),
            stt=STTConfig(
                backend="faster-whisper",
                model="large-v3",
                compute="int8_float16",
            ),
            embedding=EmbeddingConfig(
                model_path="/models/bge-small-ko.onnx",
                dim=384,
            ),
            llm=LLMConfig(
                backend="ollama",
                model="qwen2.5:7b-instruct",
                max_tokens=512,
                temperature=0.2,
            ),
            tts=TTSConfig(
                backend="piper",
                url="http://piper:8081",
                model="/voices/ko_KSS.onnx",
            ),
            api=APIConfig(
                port=8000,
                host="0.0.0.0",
            ),
        )

        is_valid, errors = validate_config(config)
        assert is_valid
        assert len(errors) == 0

    def test_validate_invalid_port(self):
        """Test validation with invalid port numbers"""
        config = Config(
            vdb=VectorDBConfig(
                host="http://weaviate",
                port=99999,  # Invalid port
                collection="intents",
                topk=5,
                threshold=0.85,
            ),
            stt=STTConfig(backend="faster-whisper", model="large-v3", compute="int8"),
            embedding=EmbeddingConfig(model_path="/models/model.onnx", dim=384),
            llm=LLMConfig(backend="ollama", model="qwen", max_tokens=512, temperature=0.2),
            tts=TTSConfig(backend="piper", url="http://piper:8081", model="/voice.onnx"),
            api=APIConfig(port=8000),
        )

        is_valid, errors = validate_config(config)
        assert not is_valid
        assert len(errors) > 0
        assert any("port" in err.lower() for err in errors)

    def test_validate_invalid_threshold(self):
        """Test validation with invalid threshold"""
        config = Config(
            vdb=VectorDBConfig(
                host="http://weaviate",
                port=8080,
                collection="intents",
                topk=5,
                threshold=1.5,  # Invalid threshold > 1.0
            ),
            stt=STTConfig(backend="faster-whisper", model="large-v3", compute="int8"),
            embedding=EmbeddingConfig(model_path="/models/model.onnx", dim=384),
            llm=LLMConfig(backend="ollama", model="qwen", max_tokens=512, temperature=0.2),
            tts=TTSConfig(backend="piper", url="http://piper:8081", model="/voice.onnx"),
            api=APIConfig(port=8000),
        )

        is_valid, errors = validate_config(config)
        assert not is_valid
        assert any("threshold" in err.lower() for err in errors)

    def test_validate_invalid_backend(self):
        """Test validation with invalid backend"""
        config = Config(
            vdb=VectorDBConfig(
                host="http://weaviate",
                port=8080,
                collection="intents",
                topk=5,
                threshold=0.85,
            ),
            stt=STTConfig(
                backend="invalid-backend",  # Invalid backend
                model="large-v3",
                compute="int8",
            ),
            embedding=EmbeddingConfig(model_path="/models/model.onnx", dim=384),
            llm=LLMConfig(backend="ollama", model="qwen", max_tokens=512, temperature=0.2),
            tts=TTSConfig(backend="piper", url="http://piper:8081", model="/voice.onnx"),
            api=APIConfig(port=8000),
        )

        is_valid, errors = validate_config(config)
        assert not is_valid
        assert any("backend" in err.lower() for err in errors)

    def test_validate_invalid_temperature(self):
        """Test validation with invalid LLM temperature"""
        config = Config(
            vdb=VectorDBConfig(
                host="http://weaviate",
                port=8080,
                collection="intents",
                topk=5,
                threshold=0.85,
            ),
            stt=STTConfig(backend="faster-whisper", model="large-v3", compute="int8"),
            embedding=EmbeddingConfig(model_path="/models/model.onnx", dim=384),
            llm=LLMConfig(
                backend="ollama",
                model="qwen",
                max_tokens=512,
                temperature=3.0,  # Invalid temperature > 2.0
            ),
            tts=TTSConfig(backend="piper", url="http://piper:8081", model="/voice.onnx"),
            api=APIConfig(port=8000),
        )

        is_valid, errors = validate_config(config)
        assert not is_valid
        assert any("temperature" in err.lower() for err in errors)


class TestGlobalConfig:
    """Test global config instance management"""

    def test_get_config_singleton(self):
        """Test that get_config returns same instance"""
        with patch.dict(os.environ, {}, clear=True):
            # Reset global config
            import orchestrator.config as config_module
            config_module._config = None

            config1 = get_config()
            config2 = get_config()

            assert config1 is config2

    def test_reload_config(self):
        """Test reloading configuration"""
        with patch.dict(os.environ, {"API_PORT": "8000"}, clear=True):
            config1 = reload_config()
            assert config1.api.port == 8000

        with patch.dict(os.environ, {"API_PORT": "9000"}, clear=True):
            config2 = reload_config()
            assert config2.api.port == 9000

    def test_get_config_with_invalid_settings(self):
        """Test that get_config raises error for invalid settings"""
        with patch.dict(os.environ, {"VDB_PORT": "99999"}, clear=True):
            # Reset global config
            import orchestrator.config as config_module
            config_module._config = None

            with pytest.raises(ValueError) as exc_info:
                get_config()

            assert "Invalid configuration" in str(exc_info.value)
