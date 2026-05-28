"""
The Context Cliff — prompts at 50/80/95/99/101/120% of context limit.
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

logger = setup_logger("context-cliff")

# tokenizer-agnostic rough estimate: ~0.75 tokens per word for English
# We build prompt by repeating filler text and checking token count via a warmup call.
FILLER = (
    "The history of artificial intelligence begins in antiquity with myths stories and "
    "rumors of artificial beings endowed with intelligence or consciousness by master "
    "craftsmen. The seeds of modern AI were planted by philosophers who attempted to "
    "describe human thinking as a mechanical manipulation of symbols. This work culminated "
    "in the invention of the programmable digital computer in the 1940s a machine based "
    "on the abstract essence of mathematical reasoning. "
)

DEFAULT_CONTEXT_LIMIT = 2048
DEFAULT_FRACTIONS = [0.5, 0.8, 0.95, 0.99, 1.01, 1.2]
DEFAULT_MAX_TOKENS = 64
DEFAULT_REPEATS = 5


def build_prompt(target_tokens: int) -> str:
    words_per_repeat = len(FILLER.split())
    tok_per_word_est = 1.1
    repeats = max(1, int(target_tokens / (words_per_repeat * tok_per_word_est)))
    prompt = (FILLER * repeats).strip()
    return prompt


async def send_request(
    client: httpx.AsyncClient,
    request_id: int,
    prompt: str,
    max_new_tokens: int,
    fraction: float,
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
                body = ""
                try:
                    body = await resp.aread()
                except Exception:
                    pass
                result.error = f"HTTP {resp.status_code}: {body[:200]}"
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


async def main():
    parser = ArgumentParser(description="The Context Cliff")
    parser.add_argument("--context-limit", type=int, default=DEFAULT_CONTEXT_LIMIT)
    parser.add_argument(
        "--fractions",
        type=str,
        default=",".join(map(str, DEFAULT_FRACTIONS)),
    )
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    args = parser.parse_args()

    fractions = [float(f.strip()) for f in args.fractions.split(",")]
    all_results: list[RequestResult] = []
    request_id = 0

    async with get_client(timeout=600) as client:
        for frac in fractions:
            target_tokens = int(args.context_limit * frac)
            prompt = build_prompt(target_tokens)
            pct = int(frac * 100)

            logger.info(
                "Context Cliff: %d%% of %d (~%d tokens target), %d repeats",
                pct, args.context_limit, target_tokens, args.repeats,
            )

            tasks = [
                send_request(client, request_id + i, prompt, args.max_tokens, frac)
                for i in range(args.repeats)
            ]
            results = await asyncio.gather(*tasks)
            all_results.extend(results)
            request_id += args.repeats

            await asyncio.sleep(1)

        # isolation test: over-limit + under-limit simultaneously
        logger.info("=== Isolation test: over-limit + under-limit ===")
        over_tokens = int(args.context_limit * 1.05)
        under_tokens = int(args.context_limit * 0.8)
        over_prompt = build_prompt(over_tokens)
        under_prompt = build_prompt(under_tokens)

        iso_tasks = [
            send_request(client, request_id, over_prompt, args.max_tokens, 1.05),
            send_request(client, request_id + 1, under_prompt, args.max_tokens, 0.8),
        ]
        iso_results = await asyncio.gather(*iso_tasks)
        all_results.extend(iso_results)

    out = write_results(all_results, "context-cliff")
    logger.info("Results written to %s", out)


if __name__ == "__main__":
    asyncio.run(main())
