from fastapi import APIRouter, UploadFile
from fastapi.responses import JSONResponse
from schema import VoiceInferRequest, VoiceInferResponse
from svc_stt import STTService
from svc_embed import EmbedService
from svc_vector import VectorService
from svc_llm import LLMService
from svc_tts import TTSService
from guards import should_clarify, clarify_reply

import base64, os

router = APIRouter()

stt = STTService()
embed = EmbedService()
vdb = VectorService()
llm = LLMService()
tts = TTSService()

THRESH = float(os.getenv("INTENT_THRESH","0.85"))
TOPK = int(os.getenv("INTENT_TOPK","5"))

@router.post("/infer", response_model=VoiceInferResponse)
async def infer(req: VoiceInferRequest):
    audio = base64.b64decode(req.bytes)
    text = stt.transcribe(audio, fmt=req.audio_format)

    if should_clarify(text):
        reply = clarify_reply(text)
        wav = tts.speak(reply)
        return VoiceInferResponse(
            final_transcript=text, candidates=[],
            final_reply_text=reply, tts_audio_b64=base64.b64encode(wav).decode()
        )

    vec = embed.encode(text)
    hits = vdb.search(vec, top_k=req.top_k or TOPK)

    if hits and hits[0]["score"] >= THRESH:
        reply = vdb.render_reply(hits[0], text)
    else:
        reply = llm.backoff(text)

    wav = tts.speak(reply)
    return VoiceInferResponse(
        final_transcript=text, candidates=hits,
        final_reply_text=reply, tts_audio_b64=base64.b64encode(wav).decode()
    )
