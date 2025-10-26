from pydantic import BaseModel
from typing import List, Optional, Dict, Any

class VoiceInferRequest(BaseModel):
    audio_format: str = "wav"
    bytes: str
    stream: bool = False
    top_k: Optional[int] = 5

class Candidate(BaseModel):
    id: str
    score: float
    meta: dict | None = None

class VoiceInferResponse(BaseModel):
    final_transcript: str
    candidates: List[Candidate] | list = []
    final_reply_text: str
    tts_audio_b64: str
    fallback_source: Optional[str] = None  # "intent", "llm", or "default"
    fallback_metadata: Optional[Dict[str, Any]] = None  # LLM metadata if applicable
