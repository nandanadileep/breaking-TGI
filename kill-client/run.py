"""
Kill the Client — stream then disconnect mid-generation at scale.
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

logger = setup_logger("kill-client")

DEFAULT_PROMPT = "Write a detailed article about the history of space exploration, from Sputnik to the James Webb telescope."
DEFAULT_MAX_TOKENS = 256
DEFAULT_TOTAL = 20
DEFAULT_KILL_COUNT = 10
DEFAULT_KILL_AFTER = 3.0


async def stream_request(
    client: httpx.AsyncClient,
    request_id: int,
    prompt: str,
    max_new_tokens: int,
    kill_after_s: float | None = None,
) -> RequestResult:
    result = RequestResult(
        request_id=request_id,
        start_time=time.monotonic(),
        prompt_len=len(prompt),
        max_new_tokens=max_new_tokens,
    )

    kill_deadline = time.monotonic() + kill_after_s if kill_after_s else None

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
                if kill_deadline and time.monotonic() >= kill_deadline:
                    logger.debug("Kill %d: forcing disconnect after %.1fs", request_id, kill_after_s)
                    result.disconnected = True
                    result.disconnected_after_tokens = result.output_tokens
                    result.end_time = time.monotonic()
                    result.total_time = result.end_time - result.start_time
                    # close the response to trigger TCP disconnect
                    await resp.aclose()
                    return result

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

    except (httpx.RemoteProtocolError, httpx.ReadError, httpx.ConnectError) as e:
        # expected on forced disconnect
        result.error = f"disconnect: {e}"
        result.end_time = time.monotonic()
        result.total_time = result.end_time - result.start_time
        if not result.disconnected:
            result.disconnected = True

    except Exception as e:
        result.error = str(e)
        result.end_time = time.monotonic()
        result.total_time = result.end_time - result.start_time

    return result


async def main():
    parser = ArgumentParser(description="Kill the Client")
    parser.add_argument("--total", type=int, default=DEFAULT_TOTAL)
    parser.add_argument("--kill-count", type=int, default=DEFAULT_KILL_COUNT)
    parser.add_argument("--kill-after-s", type=float, default=DEFAULT_KILL_AFTER)
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--prompt", type=str, default=DEFAULT_PROMPT)
    args = parser.parse_args()

    assert args.kill_count <= args.total, "kill-count must be <= total"

    async with get_client(timeout=600) as client:
        # baseline: all live, no kills
        logger.info("=== Baseline: %d live requests, no kills ===", args.total)
        baseline = await asyncio.gather(*[
            stream_request(client, i, args.prompt, args.max_tokens)
            for i in range(args.total)
        ])

        await asyncio.sleep(2)

        # attack: half killed
        logger.info("=== Attack: %d live + %d killed ===", args.total - args.kill_count, args.kill_count)
        attack_tasks = []
        for i in range(args.total):
            kill = i < args.kill_count
            attack_tasks.append(stream_request(
                client, args.total + i, args.prompt, args.max_tokens,
                kill_after_s=args.kill_after_s if kill else None,
            ))
        attack = await asyncio.gather(*attack_tasks)

    all_results = list(baseline) + list(attack)
    out = write_results(all_results, "kill-client")
    logger.info("Results written to %s", out)


if __name__ == "__main__":
    asyncio.run(main())
