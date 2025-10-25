from fastapi import FastAPI, UploadFile, WebSocket
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
import os

from router_voice import router as voice_router

load_dotenv()
app = FastAPI(title="IntentFlow Orchestrator")

@app.get("/health")
def health():
    return {"ok": True}

app.include_router(voice_router, prefix="/voice")
