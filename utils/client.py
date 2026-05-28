import os
import time
from dataclasses import dataclass, field
from typing import Optional

import httpx


@dataclass
class RequestResult:
    """All timing and metadata for a single TGI request."""

    request_id: int
    start_time: float
    time_to_first_token: Optional[float] = None
    total_time: Optional[float] = None
    end_time: Optional[float] = None
    status_code: Optional[int] = None
    error: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0
    prompt_len: int = 0
    max_new_tokens: int = 0
    chunk_count: int = 0
    chunk_timestamps: list[float] = field(default_factory=list)
    disconnected: bool = False
    disconnected_after_tokens: int = 0

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "start_time": self.start_time,
            "ttft": round(self.time_to_first_token, 4) if self.time_to_first_token else None,
            "total_time": round(self.total_time, 4) if self.total_time else None,
            "end_time": round(self.end_time, 4) if self.end_time else None,
            "status_code": self.status_code,
            "error": self.error,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "prompt_len": self.prompt_len,
            "max_new_tokens": self.max_new_tokens,
            "chunk_count": self.chunk_count,
            "chunk_intervals": self._chunk_intervals(),
            "disconnected": self.disconnected,
            "disconnected_after_tokens": self.disconnected_after_tokens,
        }

    def _chunk_intervals(self) -> list[float]:
        """Return inter-chunk gaps in seconds."""
        if len(self.chunk_timestamps) < 2:
            return []
        return [
            round(self.chunk_timestamps[i] - self.chunk_timestamps[i - 1], 4)
            for i in range(1, len(self.chunk_timestamps))
        ]


def get_endpoint() -> str:
    ep = os.environ.get("TGI_ENDPOINT", "")
    if not ep:
        raise RuntimeError("TGI_ENDPOINT not set")
    return ep.rstrip("/")


def get_client(timeout: float = 120.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=get_endpoint(),
        timeout=httpx.Timeout(timeout),
        limits=httpx.Limits(max_keepalive_connections=200, max_connections=500),
    )
