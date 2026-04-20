# infer-chatterbox

Minimal FastAPI demo UI for Chatterbox streaming voice cloning.

## What It Does

- Runs a simple browser UI on port `8000`
- Uses Chatterbox streaming generation under the hood
- Displays `TTFT` as soon as the first streamed audio chunk arrives
- Displays full generation time after synthesis finishes
- Starts playback immediately from the first streamed chunk and also returns a final playable WAV in the page

## Setup

There are two supported install paths.

### Option 1: Single requirements install

This installs the FastAPI demo plus the published `chatterbox-streaming` package:

```bash
pip install -r requirements.txt
```

### Option 2: Local editable Chatterbox clone

If you specifically want the upstream repo in editable mode:

```bash
git clone https://github.com/davidbrowne17/chatterbox-streaming.git
cd chatterbox-streaming
pip install -e .
cd /path/to/infer-chatterbox
pip install fastapi jinja2 pydantic "uvicorn[standard]"
```

If you want to override the default device, set:

```bash
export CHATTERBOX_DEVICE=cuda
```

## Run

```bash
python -m demo_app.main
```

Open [http://localhost:8000](http://localhost:8000).

## Notes

- The UI sends the reference audio file with a regular HTTP multipart upload and reads streamed NDJSON events back over the response body.
- TTFT here is measured as time to the first streamed audio chunk, which is the most practical streaming latency signal exposed by the model API.
- The first request may be slower because the Chatterbox model loads lazily.
- `requirements.txt` currently targets `chatterbox-streaming==0.1.2`, whose published runtime dependencies include the matching `torch` and `torchaudio` versions.