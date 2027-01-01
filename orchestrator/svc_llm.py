"""
LLM Service for Intent Fallback

Provides LLM-based response generation when intent matching confidence is low.
Supports multiple providers: OpenAI, Anthropic, Ollama, Claude Code CLI.
"""

import json
import os
import logging
from typing import Callable, Optional, Dict, Any, List
from dataclasses import dataclass
import time
import math
import threading

from orchestrator.config import get_llm_model, get_llm_provider
from orchestrator.svc_claude_cli import (
    ClaudeCLI, ClaudeCLIBusy, ClaudeCLIError, ClaudeCLITimeout
)

logger = logging.getLogger(__name__)
# httpx's INFO line includes the full request URL. Keep the target out of app logs.
logging.getLogger("httpx").setLevel(logging.WARNING)


@dataclass
class LLMResponse:
    """LLM response with metadata"""
    text: str
    model: str
    tokens_used: int
    latency_ms: float
    provider: str
    cached: bool = False


class LLMProviderError(Exception):
    """LLM provider-specific errors"""
    pass


class LLMTimeoutError(LLMProviderError):
    """LLM request timeout"""
    pass


class LLMRateLimitError(LLMProviderError):
    """LLM rate limit exceeded"""
    pass


class LLMUnreachableError(LLMProviderError):
    """Ollama connection failed or returned a server error."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class LLMCircuitOpenError(LLMProviderError):
    """Ollama is unavailable; the next trial is not due yet."""


def _optional_positive_float(name: str) -> Optional[float]:
    value = os.getenv(name)
    if value is None:
        return None
    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"{name} must be a positive finite number") from None
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    return number


def _error_types(error: BaseException) -> str:
    """For logs: exception types and the HTTP status, never the text, which can hold the utterance."""
    names = [type(error).__name__]
    cause = error.__cause__ or error.__context__
    if cause:
        names.append(type(cause).__name__)
    # httpx, openai and anthropic status errors all carry the response.
    status = getattr(getattr(cause, "response", None), "status_code", None)
    if status:
        names.append(f"HTTP {status}")
    return ", ".join(names)


class LLMService:
    """
    LLM service with multi-provider support and fallback logic.

    Supports:
    - Ollama (local, default)
    - OpenAI GPT-4-turbo
    - Anthropic Claude
    - Claude Code CLI with a subscription login (docs/LLM_SUBSCRIPTION_CLI.md)

    Configuration via environment variables:
    - LLM_PROVIDER: openai|anthropic|ollama|claude-cli (default: ollama)
    - LLM_MODEL: Model name (default: per provider, see config.py)
    - LLM_API_KEY: API key for cloud providers
    - LLM_MAX_TOKENS: Max response tokens (default: 200)
    - LLM_TEMPERATURE: Temperature 0.0-1.0 (default: 0.7)
    - LLM_TIMEOUT: Request timeout seconds (default: 5.0)
    - LLM_BASE_URL: Base URL for Ollama (default: http://localhost:11434)
    - LLM_CONNECT_TIMEOUT: Optional connection timeout, capped by request timeout
    - LLM_BREAKER_FAILURES: Consecutive connection failures before opening (default: 0/off)
    - LLM_BREAKER_COOLDOWN_S: Optional cooldown when the breaker is enabled (default: 30)
    - LLM_KEEP_ALIVE: Optional Ollama model retention time (unset: Ollama default)

    Only for claude-cli, which ignores LLM_MODEL, LLM_MAX_TOKENS and LLM_TEMPERATURE:
    - LLM_CLI_PERSONAL_USE: must be "true"; confirms that only the subscriber uses the app
    - LLM_CLI_MODEL: Model name or alias (default: haiku)
    - LLM_CLI_MAX_CONCURRENCY: Concurrent CLI processes (default: 1)
    """

    def __init__(self, provider: Optional[str] = None):
        """Initialize from the environment; `provider` overrides LLM_PROVIDER"""
        self.provider = provider or get_llm_provider()
        self.model = get_llm_model(self.provider)
        self.api_key = os.getenv("LLM_API_KEY", "")
        self.max_tokens = int(os.getenv("LLM_MAX_TOKENS", "200"))
        self.temperature = float(os.getenv("LLM_TEMPERATURE", "0.7"))
        self.timeout = float(os.getenv("LLM_TIMEOUT", "5.0"))
        self.base_url = os.getenv("LLM_BASE_URL", "http://localhost:11434")
        self.connect_timeout = _optional_positive_float("LLM_CONNECT_TIMEOUT")
        self.breaker_cooldown = _optional_positive_float("LLM_BREAKER_COOLDOWN_S")
        self.keep_alive = os.getenv("LLM_KEEP_ALIVE")
        if self.keep_alive is not None and not self.keep_alive.strip():
            raise ValueError("LLM_KEEP_ALIVE must not be empty")
        try:
            self.breaker_failures = int(os.getenv("LLM_BREAKER_FAILURES", "0"))
        except ValueError:
            raise ValueError("LLM_BREAKER_FAILURES must be a nonnegative integer") from None
        if self.breaker_failures < 0:
            raise ValueError("LLM_BREAKER_FAILURES must be a nonnegative integer")
        self._breaker_lock = threading.Lock()
        self._consecutive_failures = 0
        self._open_until = 0.0
        self._half_open = False

        # Response cache for common queries
        self._cache: Dict[str, LLMResponse] = {}
        self._cache_enabled = os.getenv("LLM_CACHE_ENABLED", "true").lower() == "true"

        # System prompt for voice assistant context
        self.system_prompt = os.getenv(
            "LLM_SYSTEM_PROMPT",
            "You are a helpful voice assistant. Provide concise, natural responses suitable for text-to-speech. "
            "Keep responses under 2 sentences unless more detail is explicitly requested."
        )

        # Validate configuration
        self._validate_config()

        if self.provider == "claude-cli":
            self._cli = ClaudeCLI(self.model, int(os.getenv("LLM_CLI_MAX_CONCURRENCY", "1")))

        logger.info(f"LLM Service initialized: provider={self.provider}, model={self.model}")

    def _validate_config(self):
        """Validate LLM configuration"""
        if self.provider not in ["openai", "anthropic", "ollama", "claude-cli"]:
            raise ValueError(
                f"Invalid LLM_PROVIDER: {self.provider}. Must be openai, anthropic, ollama, or claude-cli"
            )

        if self.provider == "claude-cli":
            if os.getenv("LLM_CLI_PERSONAL_USE", "").lower() != "true":
                raise ValueError(
                    "LLM_PROVIDER=claude-cli requires LLM_CLI_PERSONAL_USE=true. "
                    "Read docs/LLM_SUBSCRIPTION_CLI.md first"
                )
            if int(os.getenv("LLM_CLI_MAX_CONCURRENCY", "1")) < 1:
                raise ValueError("LLM_CLI_MAX_CONCURRENCY must be at least 1")

        if self.provider in ["openai", "anthropic"] and not self.api_key:
            logger.warning(f"{self.provider} provider requires LLM_API_KEY environment variable")

        if self.temperature < 0.0 or self.temperature > 1.0:
            raise ValueError(f"LLM_TEMPERATURE must be 0.0-1.0, got {self.temperature}")

        if self.max_tokens < 1 or self.max_tokens > 4096:
            raise ValueError(f"LLM_MAX_TOKENS must be 1-4096, got {self.max_tokens}")

    def backoff(
        self,
        user_text: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        context: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Generate LLM fallback response for unmatched intent.

        Args:
            user_text: User's query text
            conversation_history: Optional conversation history
            context: Optional additional context (user profile, metadata)

        Returns:
            Generated response text

        Raises:
            LLMProviderError: Provider-specific errors
            LLMTimeoutError: Request timeout
            LLMRateLimitError: Rate limit exceeded
        """
        try:
            response = self.generate_response(user_text, conversation_history, context)
            return response.text
        except Exception as e:
            logger.error("LLM backoff failed: %s", _error_types(e))
            # Graceful degradation
            return self._default_fallback_message(user_text)

    def generate_response(
        self,
        user_text: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        context: Optional[Dict[str, Any]] = None,
        *,
        timeout: Optional[float] = None,
        system_prompt: Optional[str] = None,
        use_cache: bool = True,
        on_text: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """
        Generate LLM response with full metadata.

        Args:
            user_text: User's query text
            conversation_history: Optional list of {"role": "user/assistant", "content": "..."}
            context: Optional context dict
            timeout: Timeout in seconds for this request (default: LLM_TIMEOUT)
            system_prompt: System prompt for this request (default: LLM_SYSTEM_PROMPT)
            use_cache: Read and store the response cache. The cache key does not
                include the system prompt and keeps the user text in memory.
            on_text: Called with every new piece of the text, so that a caller whose
                time runs out can use what has arrived. Only Ollama does so.

        Returns:
            LLMResponse with text and metadata
        """
        timeout = self.timeout if timeout is None else timeout
        system_prompt = self.system_prompt if system_prompt is None else system_prompt
        use_cache = use_cache and self._cache_enabled

        # Check cache
        cache_key = self._cache_key(user_text, conversation_history)
        if use_cache and cache_key in self._cache:
            logger.info("LLM cache hit", extra={"transcript_length": len(user_text)})
            cached_response = self._cache[cache_key]
            cached_response.cached = True
            return cached_response

        trial = self._breaker_enter() if self.provider == "ollama" else False

        # Generate response based on provider
        start_time = time.time()

        try:
            if self.provider == "openai":
                response = self._call_openai(user_text, conversation_history, system_prompt, timeout)
            elif self.provider == "anthropic":
                response = self._call_anthropic(user_text, conversation_history, system_prompt, timeout)
            elif self.provider == "ollama":
                response = self._call_ollama(
                    user_text, conversation_history, system_prompt, timeout, on_text)
            elif self.provider == "claude-cli":
                response = self._call_claude_cli(user_text, conversation_history, system_prompt, timeout)
            else:
                raise ValueError(f"Unsupported provider: {self.provider}")

            latency_ms = (time.time() - start_time) * 1000
            response.latency_ms = latency_ms

            # Validate response
            self._validate_response(response)

            # Cache response
            if use_cache:
                self._cache[cache_key] = response

            if self.provider == "ollama":
                self._breaker_success()

            logger.info(f"LLM response generated: {latency_ms:.0f}ms, {response.tokens_used} tokens")
            return response

        except Exception as e:
            if self.provider == "ollama":
                self._breaker_failure(e, trial)
            latency_ms = (time.time() - start_time) * 1000
            logger.error("LLM generation failed after %.0fms: %s", latency_ms, _error_types(e))
            raise

    def circuit_open(self) -> bool:
        """Read-only check, so an open circuit avoids an edge in-flight slot."""
        if self.provider != "ollama" or not self.breaker_failures:
            return False
        with self._breaker_lock:
            return self._half_open or self._open_until > time.monotonic()

    def _breaker_enter(self) -> bool:
        if not self.breaker_failures:
            return False
        with self._breaker_lock:
            if self._half_open or self._open_until > time.monotonic():
                from orchestrator.monitoring import edge_metrics
                edge_metrics.count_circuit_skipped()
                raise LLMCircuitOpenError("Ollama circuit open")
            if self._open_until:
                self._half_open = True
                return True
        return False

    def _breaker_success(self) -> None:
        with self._breaker_lock:
            self._consecutive_failures = 0
            self._open_until = 0.0
            self._half_open = False
        from orchestrator.monitoring import edge_metrics
        edge_metrics.set_circuit_open(False)

    def _breaker_failure(self, error: Exception, trial: bool) -> None:
        if not self.breaker_failures:
            return
        with self._breaker_lock:
            if trial:
                self._half_open = False
            if isinstance(error, LLMUnreachableError):
                self._consecutive_failures += 1
                if self._consecutive_failures >= self.breaker_failures:
                    self._open_until = time.monotonic() + (self.breaker_cooldown or 30.0)
                    from orchestrator.monitoring import edge_metrics
                    edge_metrics.set_circuit_open(True)
            else:
                # A responsive server breaks the consecutive connection-failure streak.
                self._consecutive_failures = 0
                if trial:
                    self._open_until = 0.0
                    from orchestrator.monitoring import edge_metrics
                    edge_metrics.set_circuit_open(False)

    def _call_openai(
        self,
        user_text: str,
        conversation_history: Optional[List[Dict[str, str]]],
        system_prompt: str,
        timeout: float
    ) -> LLMResponse:
        """Call OpenAI API"""
        try:
            import openai
        except ImportError:
            raise ImportError("openai package required. Install with: pip install openai")

        if not self.api_key:
            raise LLMProviderError("OpenAI API key not configured")

        # SDK retries would each get the full timeout again (contract 7.2).
        client = openai.OpenAI(api_key=self.api_key, timeout=timeout, max_retries=0)

        # Build messages
        messages = [{"role": "system", "content": system_prompt}]

        if conversation_history:
            messages.extend(conversation_history)

        messages.append({"role": "user", "content": user_text})

        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature
            )

            return LLMResponse(
                text=response.choices[0].message.content.strip(),
                model=self.model,
                tokens_used=response.usage.total_tokens,
                latency_ms=0.0,  # Set by caller
                provider="openai"
            )

        except openai.APITimeoutError as e:
            raise LLMTimeoutError(f"OpenAI request timeout: {e}")
        except openai.RateLimitError as e:
            raise LLMRateLimitError(f"OpenAI rate limit: {e}")
        except Exception as e:
            raise LLMProviderError(f"OpenAI API error: {e}")

    def _call_anthropic(
        self,
        user_text: str,
        conversation_history: Optional[List[Dict[str, str]]],
        system_prompt: str,
        timeout: float
    ) -> LLMResponse:
        """Call Anthropic API"""
        try:
            import anthropic
        except ImportError:
            raise ImportError("anthropic package required. Install with: pip install anthropic")

        if not self.api_key:
            raise LLMProviderError("Anthropic API key not configured")

        # SDK retries would each get the full timeout again (contract 7.2).
        client = anthropic.Anthropic(api_key=self.api_key, timeout=timeout, max_retries=0)

        # Build messages (Anthropic format)
        messages = []
        if conversation_history:
            messages.extend(conversation_history)
        messages.append({"role": "user", "content": user_text})

        try:
            response = client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                system=system_prompt,
                messages=messages
            )

            return LLMResponse(
                text=response.content[0].text.strip(),
                model=self.model,
                tokens_used=response.usage.input_tokens + response.usage.output_tokens,
                latency_ms=0.0,  # Set by caller
                provider="anthropic"
            )

        except anthropic.APITimeoutError as e:
            raise LLMTimeoutError(f"Anthropic request timeout: {e}")
        except anthropic.RateLimitError as e:
            raise LLMRateLimitError(f"Anthropic rate limit: {e}")
        except Exception as e:
            raise LLMProviderError(f"Anthropic API error: {e}")

    def _call_ollama(
        self,
        user_text: str,
        conversation_history: Optional[List[Dict[str, str]]],
        system_prompt: str,
        timeout: float,
        on_text: Optional[Callable[[str], None]] = None
    ) -> LLMResponse:
        """Call Ollama local API"""
        try:
            import httpx
        except ImportError:
            raise ImportError("httpx package required. Install with: pip install httpx")

        # Build messages
        messages = [{"role": "system", "content": system_prompt}]

        if conversation_history:
            messages.extend(conversation_history)

        messages.append({"role": "user", "content": user_text})

        payload = {
            "model": self.model,
            "messages": messages,
            "options": {
                "temperature": self.temperature,
                "num_predict": self.max_tokens
            },
            "stream": on_text is not None
        }
        if self.keep_alive is not None:
            payload["keep_alive"] = self.keep_alive

        try:
            client_timeout = (httpx.Timeout(timeout, connect=min(self.connect_timeout, timeout))
                              if self.connect_timeout is not None else timeout)
            with httpx.Client(timeout=client_timeout) as client:
                if on_text:
                    data, text = self._stream_ollama(client, payload, timeout, on_text)
                else:
                    response = client.post(
                        f"{self.base_url}/api/chat",
                        json=payload
                    )
                    response.raise_for_status()
                    data = response.json()
                    text = data["message"]["content"]

                return LLMResponse(
                    text=text.strip(),
                    model=self.model,
                    tokens_used=data.get("eval_count", 0) + data.get("prompt_eval_count", 0),
                    latency_ms=0.0,  # Set by caller
                    provider="ollama"
                )

        except LLMTimeoutError:
            raise
        except httpx.ConnectTimeout:
            from orchestrator.monitoring import edge_metrics
            edge_metrics.count_unreachable("connect_timeout")
            raise LLMUnreachableError("connect_timeout") from None
        except httpx.ConnectError:
            from orchestrator.monitoring import edge_metrics
            edge_metrics.count_unreachable("connect_refused")
            raise LLMUnreachableError("connect_refused") from None
        except httpx.TimeoutException as e:
            raise LLMTimeoutError(f"Ollama request timeout: {e}")
        except httpx.HTTPStatusError as e:
            if 500 <= e.response.status_code < 600:
                from orchestrator.monitoring import edge_metrics
                edge_metrics.count_unreachable("http_5xx")
                raise LLMUnreachableError("http_5xx") from None
            if e.response.status_code == 429:
                raise LLMRateLimitError(f"Ollama rate limit: {e}")
            raise LLMProviderError(f"Ollama HTTP error: {e}")
        except Exception as e:
            raise LLMProviderError(f"Ollama API error: {e}")

    def _stream_ollama(
        self, client: Any, payload: Dict[str, Any], timeout: float, on_text: Callable[[str], None]
    ) -> tuple:
        """The last message of a streamed answer and the whole text."""
        # httpx starts its timeout again with every piece, so the total is checked here.
        deadline = time.monotonic() + timeout
        pieces = []
        with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if time.monotonic() >= deadline:  # leaving closes the connection: Ollama stops
                    raise LLMTimeoutError("Ollama request timeout")
                if not line:
                    continue
                data = json.loads(line)
                if "error" in data:  # with HTTP 200, once the answer has begun
                    raise LLMProviderError("Ollama stopped with an error")
                pieces.append(data["message"]["content"])
                on_text(pieces[-1])
                if data.get("done"):
                    return data, "".join(pieces)
        raise LLMProviderError("Ollama ended the answer early")

    def _call_claude_cli(
        self,
        user_text: str,
        conversation_history: Optional[List[Dict[str, str]]],
        system_prompt: str,
        timeout: float
    ) -> LLMResponse:
        """Call the Claude Code CLI with the subscription login"""
        try:
            text, tokens = self._cli.generate(user_text, conversation_history, system_prompt, timeout)
        except ClaudeCLITimeout as e:
            raise LLMTimeoutError(str(e))
        except ClaudeCLIBusy as e:
            raise LLMRateLimitError(str(e))
        except ClaudeCLIError as e:
            raise LLMProviderError(str(e))

        return LLMResponse(
            text=text,
            model=self.model,
            tokens_used=tokens,
            latency_ms=0.0,  # Set by caller
            provider="claude-cli"
        )

    def _validate_response(self, response: LLMResponse):
        """Validate LLM response"""
        if not response.text:
            raise LLMProviderError("Empty response from LLM")

        # Max length check (for TTS compatibility)
        max_length = int(os.getenv("LLM_MAX_RESPONSE_LENGTH", "500"))
        if len(response.text) > max_length:
            logger.warning(f"LLM response too long ({len(response.text)} chars), truncating to {max_length}")
            response.text = response.text[:max_length] + "..."

        # Content filtering (basic)
        forbidden_patterns = ["error", "exception", "traceback", "stack trace"]
        if any(pattern in response.text.lower() for pattern in forbidden_patterns):
            logger.warning(f"LLM response contains forbidden pattern ({len(response.text)} chars)")

    def _cache_key(
        self,
        user_text: str,
        conversation_history: Optional[List[Dict[str, str]]]
    ) -> str:
        """Generate cache key"""
        history_key = ""
        if conversation_history:
            history_key = "|".join([f"{m['role']}:{m['content'][:50]}" for m in conversation_history[-3:]])
        return f"{self.provider}:{self.model}:{user_text}:{history_key}"

    def _default_fallback_message(self, user_text: str) -> str:
        """Default fallback message when LLM fails"""
        return "죄송합니다. 요청을 처리하는 중 문제가 발생했습니다. 다시 시도해주세요."

    def clear_cache(self):
        """Clear response cache"""
        self._cache.clear()
        logger.info("LLM cache cleared")


# Global service instance
_llm_service: Optional[LLMService] = None


def get_llm_service() -> LLMService:
    """Get or create global LLM service instance"""
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service
