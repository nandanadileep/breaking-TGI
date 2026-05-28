"""
The Flood — N concurrent requests measuring latency distribution and queue behavior.
"""

import asyncio
import json
import os
import sys
import time
from argparse import ArgumentParser
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils.client import RequestResult, get_client
from utils.logger import setup_logger
from utils.results import write_results

logger = setup_logger("flood")

DEFAULT_CONCURRENCIES = [1, 5, 10, 20, 50]
DEFAULT_MAX_TOKENS = 128
DEFAULT_PROMPT = "Explain gravity in simple terms."


async def send_request(
    client: httpx.AsyncClient,
    request_id: int,
    prompt: str,
    max_new_tokens: int,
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


async def run_concurrency_level(
    client: httpx.AsyncClient,
    n: int,
    prompt: str,
    max_tokens: int,
) -> list[RequestResult]:
    logger.info("Flood: firing %d concurrent requests", n)
    tasks = [
        send_request(client, i, prompt, max_tokens)
        for i in range(n)
    ]
    results = await asyncio.gather(*tasks)
    return list(results)


async def main():
    parser = ArgumentParser(description="The Flood — concurrent request stress test")
    parser.add_argument(
        "--concurrencies",
        type=str,
        default=",".join(map(str, DEFAULT_CONCURRENCIES)),
        help="Comma-separated concurrency levels",
    )
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--prompt", type=str, default=DEFAULT_PROMPT)
    args = parser.parse_args()

    concurrencies = [int(c.strip()) for c in args.concurrencies.split(",")]

    all_results: list[RequestResult] = []
    offset = 0

    async with get_client(timeout=300) as client:
        for n in concurrencies:
            results = await run_concurrency_level(client, n, args.prompt, args.max_tokens)
            # renumber for global uniqueness
            for r in results:
                r.request_id = offset + r.request_id
            all_results.extend(results)
            offset += n
            logger.info("Flood: N=%d done. %d results collected.", n, len(results))
            await asyncio.sleep(2)  # cooldown between concurrency levels

    out = write_results(all_results, "flood")
    logger.info("Results written to %s", out)


if __name__ == "__main__":
    asyncio.run(main())
