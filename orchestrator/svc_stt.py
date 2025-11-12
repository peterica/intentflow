import io, soundfile as sf
from faster_whisper import WhisperModel
from pydub import AudioSegment
import os
import tempfile
import numpy as np
import logging

logger = logging.getLogger(__name__)

class STTService:
    def __init__(self):
        model_name = os.getenv("WHISPER_MODEL","base")
        compute = os.getenv("STT_COMPUTE","int8")
        self.model = WhisperModel(model_name, compute_type=compute)

    def transcribe(self, audio_bytes: bytes, fmt="wav") -> str:
        """
        Transcribe audio bytes to text.
        Supports wav, mp3, ogg, webm formats via format conversion.
        """
        temp_input_path = None
        temp_wav_path = None
        debug_wav_path = None

        try:
            # Convert audio to WAV format if needed
            if fmt.lower() in ["webm", "mp3", "ogg"]:
                # Write input file
                with tempfile.NamedTemporaryFile(suffix=f".{fmt.lower()}", delete=False) as input_file:
                    input_file.write(audio_bytes)
                    temp_input_path = input_file.name

                # Load audio using pydub
                audio = AudioSegment.from_file(temp_input_path, format=fmt.lower())

                # Log original audio info
                logger.info(f"Original audio: {len(audio)}ms, {audio.frame_rate}Hz, {audio.channels}ch, {audio.sample_width*8}bit")

                # Check if audio is silent
                rms = audio.rms
                logger.info(f"Audio RMS (volume level): {rms}")

                # Convert to mono 16kHz WAV
                audio = audio.set_channels(1).set_frame_rate(16000)

                # Normalize audio (increase volume if too quiet)
                audio = audio.normalize()

                # Export to WAV file
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wav_file:
                    temp_wav_path = wav_file.name

                # Export properly closing the file handle
                audio.export(temp_wav_path, format="wav", parameters=["-ar", "16000", "-ac", "1"])

                # Log converted audio info
                info = sf.info(temp_wav_path)
                logger.info(f"Converted audio: {info.duration:.2f}s, {info.samplerate}Hz, {info.channels}ch")

                # Save debug copy for inspection
                debug_wav_path = f"/app/logs/debug_audio_{os.getpid()}.wav"
                audio.export(debug_wav_path, format="wav", parameters=["-ar", "16000", "-ac", "1"])
                logger.info(f"Debug audio saved to: {debug_wav_path}")

            else:
                # WAV format - write directly to temp file
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wav_file:
                    wav_file.write(audio_bytes)
                    temp_wav_path = wav_file.name

            # Try without VAD first for debugging
            logger.info("Attempting transcription WITHOUT VAD")
            segments, info = self.model.transcribe(
                audio=temp_wav_path,
                vad_filter=False,
                language="ko",
                beam_size=5,
                best_of=5,
                temperature=0.0
            )

            segments_list = list(segments)
            logger.info(f"Transcription attempt completed. Segments found: {len(segments_list)}")

            if segments_list:
                for i, seg in enumerate(segments_list):
                    logger.info(f"Segment {i}: [{seg.start:.2f}s -> {seg.end:.2f}s] '{seg.text}'")

            result = "".join(s.text for s in segments_list).strip()

            return result

        finally:
            # Clean up temporary files
            if temp_input_path and os.path.exists(temp_input_path):
                try:
                    os.unlink(temp_input_path)
                except Exception as e:
                    logger.warning(f"Failed to delete temp input file: {e}")

            if temp_wav_path and os.path.exists(temp_wav_path):
                try:
                    os.unlink(temp_wav_path)
                except Exception as e:
                    logger.warning(f"Failed to delete temp wav file: {e}")
