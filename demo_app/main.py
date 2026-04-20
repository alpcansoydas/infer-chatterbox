from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, ValidationError

from demo_app.service import StreamingTTSService


class GenerationPayload(BaseModel):
    text: str = Field(min_length=1, max_length=2_000)
    exaggeration: float = Field(default=0.7, ge=0.0, le=2.0)
    cfg_weight: float = Field(default=0.3, ge=0.0, le=1.0)
    chunk_size: int = Field(default=25, ge=1, le=200)
    temperature: float = Field(default=0.8, ge=0.1, le=1.5)


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app = FastAPI(title="Chatterbox Streaming Demo")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

tts_service = StreamingTTSService(device=os.getenv("CHATTERBOX_DEVICE", "cuda"))


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"request": request, "device": tts_service.device},
    )


@app.get("/health", response_class=JSONResponse)
async def healthcheck() -> JSONResponse:
    return JSONResponse({"status": "ok", "device": tts_service.device})


@app.post("/api/generate")
async def generate(
    text: str = Form(...),
    exaggeration: float = Form(0.7),
    cfg_weight: float = Form(0.3),
    chunk_size: int = Form(25),
    temperature: float = Form(0.8),
    audio_prompt: UploadFile = File(...),
) -> StreamingResponse:
    try:
        payload = GenerationPayload.model_validate(
            {
                "text": text,
                "exaggeration": exaggeration,
                "cfg_weight": cfg_weight,
                "chunk_size": chunk_size,
                "temperature": temperature,
            }
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False)) from exc

    if not audio_prompt.filename:
        raise HTTPException(status_code=422, detail="Reference audio file is required.")

    prompt_bytes = await audio_prompt.read()
    await audio_prompt.close()
    if not prompt_bytes:
        raise HTTPException(status_code=422, detail="Reference audio file is empty.")

    prompt_path = _write_prompt_file(prompt_bytes, audio_prompt.filename)

    async def event_stream() -> bytes:
        try:
            async for event in tts_service.stream_generation(
                text=payload.text,
                audio_prompt_path=str(prompt_path),
                exaggeration=payload.exaggeration,
                cfg_weight=payload.cfg_weight,
                chunk_size=payload.chunk_size,
                temperature=payload.temperature,
            ):
                yield f"{json.dumps(event)}\n".encode("utf-8")
        except Exception as exc:  # pragma: no cover - last-resort UI reporting
            yield f'{json.dumps({"type": "error", "message": str(exc)})}\n'.encode("utf-8")
        finally:
            prompt_path.unlink(missing_ok=True)

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


def _write_prompt_file(audio_bytes: bytes, original_name: str) -> Path:
    suffix = Path(original_name).suffix or ".wav"

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
        temp_file.write(audio_bytes)
        return Path(temp_file.name)


if __name__ == "__main__":
    uvicorn.run("demo_app.main:app", host="0.0.0.0", port=8000, reload=False)
