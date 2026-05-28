"""
Length Mismatch Attack — simultaneous short and long generation to test batching fairness.
"""

import asyncio
import json
import sys
import time
from argparse import ArgumentParser
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils.client import RequestResult, get_client
from utils.logger import setup_logger
from utils.results import write_results

logger = setup_logger("length-mismatch")

SHORT_PROMPT = "Reply with exactly one word: the capital of France is"
LONG_PROMPT = "Write a detailed essay about the history of France, covering the Gauls, Roman period, medieval France, the Revolution, and modern France. Include key dates, figures, and events."
DEFAULT_SHORT_TOKENS = 8
DEFAULT_LONG_TOKENS = 512
DEFAULT_BATCH = 10


async def send_request(
    client: httpx.AsyncClient,
    request_id: int,
    prompt: str,
    max_new_tokens: int,
    label: str,
) -> RequestResult:
    result = RequestResult(
        request_id=request_id,
        start_time=time.monotonic(),
        prompt_len=len(prompt),
        max_new_tokens=max_new_tokens,
    )

    try:
        async with client.stream(
            "POST",
            "/generate_stream",
            json={
                "inputs": prompt,
                "parameters": {
                    "max_new_tokens": max_new_tokens,
                    "do_sample": False,
                },
            },
        ) as resp:
            result.status_code = resp.status_code

            if resp.status_code != 200:
                result.error = f"HTTP {resp.status_code}"
                result.end_time = time.monotonic()
                result.total_time = result.end_time - result.start_time
                return result

            async for line in resp.aiter_lines():
                line = line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[len("data:"):].strip()
                if not data_str:
                    continue
                now = time.monotonic()
                try:
                    data = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if result.time_to_first_token is None and data.get("token", {}).get("text"):
                    result.time_to_first_token = now - result.start_time

                if "generated_text" in data:
                    result.output_tokens = data.get("details", {}).get("generated_tokens", 0)
                    result.input_tokens = data.get("details", {}).get("input_tokens", 0)
                    result.chunk_count += 1
                    result.chunk_timestamps.append(now)
                    result.end_time = now
                    result.total_time = now - result.start_time
                elif data.get("token", {}).get("text") is not None:
                    result.chunk_count += 1
                    result.chunk_timestamps.append(now)
                    result.output_tokens += 1

    except Exception as e:
        result.error = str(e)
        result.end_time = time.monotonic()
        result.total_time = result.end_time - result.start_time

    return result


async def run_mixed_batch(
    client: httpx.AsyncClient,
    batch_size: int,
    short_tokens: int,
    long_tokens: int,
) -> list[RequestResult]:
    tasks = []
    for i in range(batch_size):
        tasks.append(send_request(client, i, SHORT_PROMPT, short_tokens, "short"))
    for i in range(batch_size):
        rid = batch_size + i
        tasks.append(send_request(client, rid, LONG_PROMPT, long_tokens, "long"))

    logger.info("Mismatch: firing %d short + %d long requests simultaneously", batch_size, batch_size)
    results = await asyncio.gather(*tasks)
    return list(results)


async def run_staggered(
    client: httpx.AsyncClient,
    batch_size: int,
    short_tokens: int,
    long_tokens: int,
    stagger_delay: float,
) -> list[RequestResult]:
    # start long requests first
    long_tasks = [
        send_request(client, i, LONG_PROMPT, long_tokens, "long-staggered")
        for i in range(batch_size)
    ]
    long_futures = [asyncio.ensure_future(t) for t in long_tasks]

    # wait for long requests to begin streaming
    for t in long_futures:
        t.set_name("long")

    await asyncio.sleep(stagger_delay)

    # now fire short requests
    short_tasks = [
        send_request(client, batch_size + i, SHORT_PROMPT, short_tokens, "short-staggered")
        for i in range(batch_size)
    ]

    logger.info(
        "Mismatch (staggered): %d long requests started, waiting %.1fs, then %d short",
        batch_size, stagger_delay, batch_size,
    )
    results = await asyncio.gather(*long_futures, *short_tasks)
    return list(results)


async def main():
    parser = ArgumentParser(description="Length Mismatch Attack")
    parser.add_argument("--short-max-tokens", type=int, default=DEFAULT_SHORT_TOKENS)
    parser.add_argument("--long-max-tokens", type=int, default=DEFAULT_LONG_TOKENS)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH)
    parser.add_argument("--stagger-delay", type=float, default=0.5)
    args = parser.parse_args()

    all_results: list[RequestResult] = []

    async with get_client(timeout=600) as client:
        logger.info("=== Mixed batch (simultaneous) ===")
        mixed = await run_mixed_batch(client, args.batch_size, args.short_max_tokens, args.long_max_tokens)
        all_results.extend(mixed)

        await asyncio.sleep(2)

        logger.info("=== Staggered ===")
        staggered = await run_staggered(
            client, args.batch_size, args.short_max_tokens, args.long_max_tokens, args.stagger_delay
        )
        all_results.extend(staggered)

    out = write_results(all_results, "length-mismatch")
    logger.info("Results written to %s", out)


if __name__ == "__main__":
    asyncio.run(main())
