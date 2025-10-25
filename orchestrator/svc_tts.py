"""
TTS (Text-to-Speech) Service using gTTS

This module provides text-to-speech functionality using Google Text-to-Speech (gTTS),
which generates natural-sounding speech from text.

Features:
- Multi-language support (Korean, English, and more)
- Base64 audio output
- Volume normalization
- Clipping prevention
- Audio format conversion (MP3 to WAV)
"""

import base64
import io
import os
import time
from typing import Optional, Dict, Any

from gtts import gTTS
import soundfile as sf
import numpy as np
from pydub import AudioSegment


class TTSService:
    """
    Text-to-Speech service using gTTS.

    Attributes:
        default_language: Default language for synthesis ("ko" or "en")
        normalize_volume: Whether to normalize audio volume
    """

    def __init__(self):
        """
        Initialize TTS service with gTTS.

        Environment Variables:
            TTS_LANGUAGE: Default language (default: "ko")
            TTS_NORMALIZE: Enable volume normalization (default: "true")
        """
        self.default_language = os.getenv("TTS_LANGUAGE", "ko")
        self.normalize_volume = os.getenv("TTS_NORMALIZE", "true").lower() == "true"

    def synthesize_to_base64(
        self,
        text: str,
        language: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Synthesize text to speech and return Base64-encoded audio.

        Args:
            text: Text to synthesize
            language: Language code ("ko", "en", etc.) - uses default if not specified

        Returns:
            {
                "audio": "Base64-encoded WAV audio",
                "language": "language code used",
                "duration_ms": 450,
                "format": "wav"
            }

        Raises:
            ValueError: If text is empty
            Exception: If synthesis fails
        """
        start_time = time.time()

        # Validate input
        if not text or not text.strip():
            raise ValueError("Text cannot be empty")

        # Synthesize to bytes
        audio_bytes = self.synthesize(text, language)

        # Encode to Base64
        audio_base64 = base64.b64encode(audio_bytes).decode('utf-8')

        # Calculate duration
        duration_ms = int((time.time() - start_time) * 1000)

        lang = language or self.default_language

        return {
            "audio": audio_base64,
            "language": lang,
            "duration_ms": duration_ms,
            "format": "wav"
        }

    def synthesize(
        self,
        text: str,
        language: Optional[str] = None
    ) -> bytes:
        """
        Synthesize text to speech and return WAV audio bytes.

        Args:
            text: Text to synthesize
            language: Language code ("ko", "en", etc.)

        Returns:
            WAV audio bytes

        Raises:
            ValueError: If text is empty
            Exception: If synthesis fails
        """
        if not text or not text.strip():
            raise ValueError("Text cannot be empty")

        lang = language or self.default_language

        try:
            # Generate speech using gTTS
            tts = gTTS(text=text, lang=lang, slow=False)

            # Save to BytesIO
            mp3_io = io.BytesIO()
            tts.write_to_fp(mp3_io)
            mp3_io.seek(0)

            # Convert MP3 to WAV for better compatibility
            audio_segment = AudioSegment.from_mp3(mp3_io)

            # Normalize volume if enabled
            if self.normalize_volume:
                audio_segment = self._normalize_audio(audio_segment)

            # Convert to WAV bytes
            wav_io = io.BytesIO()
            audio_segment.export(wav_io, format="wav")
            wav_io.seek(0)

            return wav_io.read()

        except Exception as e:
            raise Exception(f"TTS synthesis failed: {str(e)}")

    def speak(self, text: str) -> bytes:
        """
        Legacy method for backward compatibility.
        Synthesize text to speech and return audio bytes.

        Args:
            text: Text to synthesize

        Returns:
            WAV audio bytes
        """
        return self.synthesize(text)

    def _normalize_audio(self, audio: AudioSegment) -> AudioSegment:
        """
        Normalize audio volume to prevent clipping.

        Args:
            audio: Input audio segment

        Returns:
            Normalized audio segment
        """
        # Target loudness in dBFS (decibels relative to full scale)
        target_dBFS = -20.0

        # Calculate current loudness
        current_dBFS = audio.dBFS

        # Calculate required change
        change_in_dBFS = target_dBFS - current_dBFS

        # Apply normalization (limit to prevent over-amplification)
        if change_in_dBFS > 10:
            change_in_dBFS = 10  # Max boost: +10dB
        elif change_in_dBFS < -10:
            change_in_dBFS = -10  # Max cut: -10dB

        # Apply gain change
        normalized_audio = audio.apply_gain(change_in_dBFS)

        return normalized_audio
