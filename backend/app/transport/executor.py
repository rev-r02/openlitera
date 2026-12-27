import asyncio
import functools
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

T = TypeVar("T")


class ParseExecutor:
    """Thread pool for CPU-bound XML/RDF parsing (lxml releases the GIL)."""

    def __init__(self, workers: int = 4) -> None:
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="parse")
        self._closed = False

    async def run(self, func: Callable[..., T], *args) -> T:
        if self._closed:
            raise RuntimeError("ParseExecutor is closed")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, functools.partial(func, *args))

    def shutdown(self) -> None:
        self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=True)
