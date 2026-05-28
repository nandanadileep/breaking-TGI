# Experiment 3 — Kill the Client

## Hypothesis

When a client disconnects mid-stream, TGI must detect the broken TCP connection and
release resources (GPU memory, CUDA graph slot, attention KV-cache). If the cancellation
path is synchronous or slow, live concurrent requests will see latency spikes during
and after mass disconnect.

We test:
- **Single disconnect:** one client drops, measure impact on N concurrent live requests
- **Mass disconnect:** 50% of clients drop simultaneously, measure blast radius

## Methodology

1. Start N concurrent streaming requests (baseline live requests)
2. After first tokens arrive on all, disconnect M of them by closing the httpx client mid-stream
3. Record whether live requests see any latency anomaly (TTFT jitter, inter-chunk gap widening)
4. Compare live-request timing during the disconnect window vs before and after

## What We Measure

| Metric                          | Why                                              |
|---------------------------------|--------------------------------------------------|
| Live-request inter-chunk gaps   | Widening = TGI blocked handling disconnects |
| Disconnect detection time       | Time from close() to the server-side ack/finish  |
| Error type on disconnect        | Does TGI return a clean close or hang?           |
| Throughput recovery             | How fast does live throughput return to baseline |
| Memory leak indicator           | Repeated runs: does latency degrade over time?   |

## How to Run

```bash
export TGI_ENDPOINT="https://your-space.ngrok.io"
python kill-client/run.py
```

Options:

```bash
python kill-client/run.py --total 20 --kill-count 10 --kill-after-s 3.0 --max-tokens 256
```
