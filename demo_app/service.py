from __future__ import annotations

import asyncio
import base64
import tempfile
import threading
from pathlib import Path
from time import perf_counter
from typing import Any, AsyncIterator

import torch
import torchaudio as ta
from chatterbox.tts import ChatterboxTTS


class StreamingTTSService:
    """Owns the Chatterbox model and streams generation events."""

    def __init__(self, device: str = "cuda") -> None:
        self.device = device
        self._model: ChatterboxTTS | None = None
        self._model_lock = threading.Lock()

    def _get_model(self) -> ChatterboxTTS:
        with self._model_lock:
            if self._model is None:
                self._model = ChatterboxTTS.from_pretrained(device=self.device)
        return self._model

    async def stream_generation(
        self,
        *,
        text: str,
        audio_prompt_path: str,
        exaggeration: float,
        cfg_weight: float,
        chunk_size: int,
        temperature: float,
    ) -> AsyncIterator[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        def publish(event: dict[str, Any]) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, event)

        def worker() -> None:
            try:
                publish(
                    {
                        "type": "status",
                        "message": f"Loading Chatterbox model on {self.device}...",
                    }
                )
                model = self._get_model()

                publish(
                    {
                        "type": "status",
                        "message": "Streaming synthesis has started.",
                    }
                )

                started_at = perf_counter()
                ttft_seconds: float | None = None
                audio_chunks: list[torch.Tensor] = []

                for chunk_index, (audio_chunk, metrics) in enumerate(
                    model.generate_stream(
                        text,
                        audio_prompt_path=audio_prompt_path,
                        exaggeration=exaggeration,
                        cfg_weight=cfg_weight,
                        chunk_size=chunk_size,
                        temperature=temperature,
                    ),
                    start=1,
                ):
                    audio_chunk_cpu = audio_chunk.detach().cpu()
                    audio_chunks.append(audio_chunk_cpu)

                    if ttft_seconds is None:
                        ttft_seconds = (
                            metrics.latency_to_first_chunk
                            if getattr(metrics, "latency_to_first_chunk", None)
                            else perf_counter() - started_at
                        )
                        publish(
                            {
                                "type": "metrics",
                                "ttft_seconds": ttft_seconds,
                                "chunks_generated": chunk_index,
                            }
                        )

                    publish(
                        {
                            "type": "audio_chunk",
                            "chunks_generated": chunk_index,
                            "sample_rate": model.sr,
                            "audio_chunk_base64": self._encode_chunk(audio_chunk_cpu),
                        }
                    )

                total_seconds = perf_counter() - started_at
                wav_bytes = self._build_wav_bytes(audio_chunks, model.sr)
                publish(
                    {
                        "type": "complete",
                        "ttft_seconds": ttft_seconds,
                        "full_generation_seconds": total_seconds,
                        "chunks_generated": len(audio_chunks),
                        "sample_rate": model.sr,
                        "audio_base64": base64.b64encode(wav_bytes).decode("ascii"),
                    }
                )
            except Exception as exc:  # pragma: no cover - surfaced directly in UI
                publish(
                    {
                        "type": "error",
                        "message": str(exc),
                    }
                )
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=worker, daemon=True).start()

        while True:
            event = await queue.get()
            if event is None:
                break
            yield event

    @staticmethod
    def _build_wav_bytes(audio_chunks: list[torch.Tensor], sample_rate: int) -> bytes:
        if not audio_chunks:
            raise ValueError("The model did not return any audio chunks.")

        final_audio = torch.cat(audio_chunks, dim=-1).cpu()

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
            temp_path = Path(temp_file.name)

        try:
            ta.save(str(temp_path), final_audio, sample_rate)
            return temp_path.read_bytes()
        finally:
            temp_path.unlink(missing_ok=True)

    @staticmethod
    def _encode_chunk(audio_chunk: torch.Tensor) -> str:
        pcm_chunk = audio_chunk.squeeze(0).to(dtype=torch.float32).contiguous().numpy()
        return base64.b64encode(pcm_chunk.tobytes()).decode("ascii")
