# Breaking TGI — Black Box Stress Tests

Black box experiments against HuggingFace TGI (Text Generation Inference) to map its
behavior under stress using only externally observable signals: latency, error codes,
streaming chunk timing, and HTTP headers.

**Target:** A HuggingFace Space running TGI with a small model, accessed via ngrok.
**Toolchain:** Python 3.12+, `httpx` async, no frameworks.

## Setup

```bash
# clone and cd
python3 -m venv .venv && source .venv/bin/activate
pip install httpx numpy

# target endpoint
export TGI_ENDPOINT="https://your-space.ngrok.io"
export TGI_MODEL="tiiuae/falcon-7b"   # optional, for header checks
```

All experiments read `TGI_ENDPOINT` from the environment.
A `.env` file sourced via `set -a; source .env; set +a` is also supported.

## Experiments

| # | Experiment             | What It Tests                                      |
|---|------------------------|----------------------------------------------------|
| 1 | The Flood              | Concurrent request saturation — latency distribution, queue depth |
| 2 | Length Mismatch Attack | Mixed short + long outputs — batching fairness    |
| 3 | Kill the Client        | Mid-stream disconnect — server-side cleanup impact |
| 4 | The Context Cliff      | Prompts near the context limit — latency curve and error boundary |

Each experiment lives in its own folder with a detailed README and a `run.py` entrypoint.

## Hypothesis (per experiment)

### 1. The Flood
TGI uses continuous batching with a token-level queue. Latency should grow
linearly or super-linearly with concurrency past the max batch size. We expect
to see a knee where response time departs from flat and tracks queue depth.

### 2. Length Mismatch Attack
When short-generation (1-10 token) and long-generation (512-1024 token) requests
are batched together, the short requests should NOT wait for the long ones to finish.
We expect short requests to complete quickly even when long requests are still
in flight, thanks to continuous batching.

### 3. Kill the Client
If a client disconnects mid-stream, TGI should detect the broken connection and
free resources quickly. We measure whether concurrent live requests see a latency
spike during and after mass disconnect, indicating whether TGI's cancellation
path is synchronous or blocking.

### 4. The Context Cliff
Latency should be roughly stable from 50-95% of the context window, then spike
sharply near the limit. Requests over the limit should return a clear error
(probably 4xx) without crashing. We map the shape of this curve.

## Results

Raw output lands in `results/<experiment>/run-<iso-timestamp>/` as JSON.
Each run produces:
- `summary.json` — aggregate metrics (p50/p95/p99, error rate, throughput)
- `raw.jsonl` — one line per request with timing and metadata

## License

MIT
