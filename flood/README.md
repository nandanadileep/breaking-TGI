# Experiment 1 — The Flood

## Hypothesis

TGI uses continuous batching with a token-level queue. As concurrency rises past
the effective batch capacity, queuing delay should dominate. We expect:

- **Flat latency** at low concurrency (everything fits in one batch)
- **Linear growth** past the knee as requests queue
- **Error boundary** at extreme concurrency — 503s or timeouts

## Methodology

1. Send batches of N identical generation requests (N in [1, 5, 10, 20, 50])
2. Each request asks for `max_new_tokens=128` with a fixed prompt
3. All requests in a batch are fired simultaneously (`asyncio.gather`)
4. Record per-request: wall time, TTFT, status code, token count, inter-chunk gaps
5. Each concurrency level gets its own sub-run within the result set

## What We Measure

| Metric           | Why                                               |
|------------------|---------------------------------------------------|
| p50/p95/p99 latency | Distribution shape — queue depth fingerprint |
| TTFT distribution | Separates queuing delay from generation time    |
| Inter-chunk gaps  | Reveals whether batching affects decode speed per token |
| Error rate         | Maps overload boundary                          |
| Throughput (tok/s) | System-level throughput vs concurrency curve   |

## How to Run

```bash
export TGI_ENDPOINT="https://your-space.ngrok.io"
python flood/run.py
```

Optional overrides:

```bash
python flood/run.py --concurrencies 1,5,10,20,50 --max-tokens 128 --prompt "Explain gravity"
```
