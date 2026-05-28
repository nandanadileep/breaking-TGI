# Experiment 2 — Length Mismatch Attack

## Hypothesis

TGI's continuous batching decouples request lifetimes. Short generations (1-10 tokens)
should complete and exit the batch without waiting for long generations (512-1024 tokens)
in the same batch. If TGI serializes by sequence length, short requests will see latency
anomalies.

We test two scenarios:
- **Mixed batch:** equal numbers of short and long requests fired together
- **Staggered:** long requests started first, then short requests arrive mid-generation

## Methodology

1. Prepare two prompt types: short-target (max_new_tokens=8) and long-target (max_new_tokens=512)
2. Fire them in the same `asyncio.gather` call (or staggered with `asyncio.sleep`)
3. Record per-request TTFT, total time, inter-chunk timing, and completion order
4. Compare: short-request latency when batched with long requests vs when batched alone (baseline from Experiment 1)

## What We Measure

| Metric               | Why                                                   |
|----------------------|-------------------------------------------------------|
| Short-request TTFT   | Should be low — confirms short requests exit early    |
| Completion ordering  | Short should finish before long (not after)           |
| Inter-chunk gaps (short) | Should be tight — not stretched by long request decode |
| Throughput delta     | Mixed batch throughput vs homogeneous batch           |
| Long-request latency | Should be minimally impacted by short requests        |

## How to Run

```bash
export TGI_ENDPOINT="https://your-space.ngrok.io"
python length-mismatch/run.py
```

Options:

```bash
python length-mismatch/run.py --short-max-tokens 8 --long-max-tokens 512 --batch-size 10 --stagger-delay 0.5
```
