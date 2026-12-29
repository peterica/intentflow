import io, soundfile as sf
from faster_whisper import WhisperModel
import os

class STTService:
    def __init__(self):
        model_name = os.getenv("WHISPER_MODEL","large-v3")
        compute = os.getenv("STT_COMPUTE","int8_float16")
        self.model = WhisperModel(model_name, compute_type=compute)

    def transcribe(self, audio_bytes: bytes, fmt="wav") -> str:
        data, sr = sf.read(io.BytesIO(audio_bytes))
        segments, _ = self.model.transcribe(audio=audio_bytes, vad_filter=True, language="ko")
        return "".join(s.text for s in segments).strip()
