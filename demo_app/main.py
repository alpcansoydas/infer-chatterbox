from __future__ import annotations

import base64
import os
import tempfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, ValidationError

from demo_app.service import StreamingTTSService


class GenerationPayload(BaseModel):
    text: str = Field(min_length=1, max_length=2_000)
    audio_prompt_name: str = Field(min_length=1)
    audio_prompt_base64: str = Field(min_length=1)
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


@app.websocket("/ws/generate")
async def generate(websocket: WebSocket) -> None:
    await websocket.accept()
    prompt_path: Path | None = None

    try:
        payload = GenerationPayload.model_validate(await websocket.receive_json())
        prompt_path = _write_prompt_file(
            payload.audio_prompt_base64,
            payload.audio_prompt_name,
        )

        async for event in tts_service.stream_generation(
            text=payload.text,
            audio_prompt_path=str(prompt_path),
            exaggeration=payload.exaggeration,
            cfg_weight=payload.cfg_weight,
            chunk_size=payload.chunk_size,
            temperature=payload.temperature,
        ):
            await websocket.send_json(event)
    except ValidationError as exc:
        await websocket.send_json(
            {
                "type": "error",
                "message": exc.errors(include_url=False),
            }
        )
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # pragma: no cover - last-resort UI reporting
        await websocket.send_json({"type": "error", "message": str(exc)})
    finally:
        if prompt_path is not None:
            prompt_path.unlink(missing_ok=True)


def _write_prompt_file(audio_b64: str, original_name: str) -> Path:
    suffix = Path(original_name).suffix or ".wav"
    raw_bytes = base64.b64decode(audio_b64)

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
        temp_file.write(raw_bytes)
        return Path(temp_file.name)


if __name__ == "__main__":
    uvicorn.run("demo_app.main:app", host="0.0.0.0", port=8000, reload=False)
