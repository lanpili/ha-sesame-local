"""Session-generation-safe, fully serialized command routing."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from .packets import Response, ResultCode


class TransactionError(RuntimeError):
    """Base transaction failure."""


class SessionInvalidError(TransactionError):
    """Raised when a command is attempted on an invalid session."""


class CommandRejectedError(TransactionError):
    """Raised when SESAME returns a non-success result code."""

    def __init__(self, item_code: int, result: ResultCode) -> None:
        super().__init__(f"Item {item_code} was rejected with result {result.name}")
        self.item_code = item_code
        self.result = result


class TransactionRouter:
    """Own request Futures for one physical authenticated BLE session."""

    def __init__(self, *, generation: int) -> None:
        self.generation = generation
        self.valid = True
        self._lock = asyncio.Lock()
        self._pending: dict[int, asyncio.Future[bytes]] = {}

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    async def execute(
        self,
        item_code: int,
        send: Callable[[], Awaitable[None]],
        *,
        timeout: float,
    ) -> bytes:
        """Serialize send and wait for the matching response."""
        async with self._lock:
            if not self.valid:
                raise SessionInvalidError("The encrypted session is invalid")
            if item_code in self._pending:
                raise TransactionError(f"Item {item_code} already has a pending request")

            future: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
            self._pending[item_code] = future
            try:

                async def send_and_wait() -> bytes:
                    await send()
                    return await future

                return await asyncio.wait_for(send_and_wait(), timeout)
            except TimeoutError:
                self.valid = False
                raise
            finally:
                if self._pending.get(item_code) is future:
                    self._pending.pop(item_code, None)

    def handle_response(self, generation: int, response: Response) -> bool:
        """Deliver a response only to its owning generation and item code."""
        if generation != self.generation or not self.valid:
            return False
        future = self._pending.get(response.item_code)
        if future is None or future.done():
            return False
        if response.result is ResultCode.SUCCESS:
            future.set_result(response.payload)
        else:
            future.set_exception(CommandRejectedError(response.item_code, response.result))
        return True

    def invalidate(self, error: BaseException | None = None) -> None:
        """Invalidate the session and fail every pending request."""
        self.valid = False
        exception = error or SessionInvalidError("Session was invalidated")
        for future in tuple(self._pending.values()):
            if not future.done():
                future.set_exception(exception)
        self._pending.clear()
