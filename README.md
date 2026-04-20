# infer-chatterbox

Minimal FastAPI demo UI for Chatterbox streaming voice cloning.

## What It Does

- Runs a simple browser UI on port `8000`
- Uses Chatterbox streaming generation under the hood
- Displays `TTFT` as soon as the first streamed audio chunk arrives
- Displays full generation time after synthesis finishes
- Returns a playable WAV output directly in the page

## Setup

Install the Chatterbox package in your own environment first, for example:

```bash
git clone https://github.com/davidbrowne17/chatterbox-streaming.git
cd chatterbox-streaming
pip install -e .
```

Then install the lightweight web UI dependencies from this repo:

```bash
pip install -r requirements.txt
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

- The UI sends the reference audio file over a WebSocket for a single demo-style workflow.
- TTFT here is measured as time to the first streamed audio chunk, which is the most practical streaming latency signal exposed by the model API.
- The first request may be slower because the Chatterbox model loads lazily.