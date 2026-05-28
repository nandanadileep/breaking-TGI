# Experiment 4 — The Context Cliff

## Hypothesis

TGI has a finite context window (e.g., 2048 tokens for Falcon-7B). Latency should be
roughly flat from 50-95% of the window, then spike sharply as the KV-cache fills.
Requests exceeding the limit should error cleanly (likely 4xx) without crashing other
in-flight requests.

We map the shape of this curve: latency vs prompt_length_frac.

## Methodology

1. Build prompts at target lengths: 50%, 80%, 95%, 99%, 101%, 120% of context limit
2. Use filler text (Lorem ipsum repeated) to pad to exact token counts
3. For each length, send 5 identical requests and measure:
   - Total latency
   - TTFT
   - Status code / error
   - Whether the response is truncated or valid
4. Also send a mix of over-limit + under-limit requests simultaneously to check isolation

## What We Measure

| Metric                     | Why                                                    |
|----------------------------|--------------------------------------------------------|
| Latency curve (by fraction)| Shape of the cliff — where does it bend?               |
| TTFT curve                 | Prefill time should grow with prompt length            |
| Error boundary             | Exact status code and message for over-limit requests  |
| Isolation                  | Does an over-limit request slow under-limit requests? |
| Response validity           | Are truncated responses clean or garbled?             |

## How to Run

```bash
export TGI_ENDPOINT="https://your-space.ngrok.io"
python context-cliff/run.py
```

Options:

```bash
python context-cliff/run.py --context-limit 2048 --fractions 0.5,0.8,0.95,0.99,1.01,1.2 --max-tokens 64
```
