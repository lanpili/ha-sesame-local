from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import pytest

from custom_components.sesame_local.protocol.packets import (
    Publish,
    Response,
    ResultCode,
    parse_notification,
)
from custom_components.sesame_local.protocol.transaction import (
    CommandRejectedError,
    SessionInvalidError,
    TransactionRouter,
)


def test_parse_response_and_publish_envelopes() -> None:
    assert parse_notification(bytes([7, 82, 0, 1, 2])) == Response(
        82, ResultCode.SUCCESS, b"\x01\x02"
    )
    assert parse_notification(bytes([8, 81, 3, 4])) == Publish(81, b"\x03\x04")


@pytest.mark.asyncio
async def test_response_is_bound_to_session_generation() -> None:
    router = TransactionRouter(generation=2)
    sent = asyncio.Event()

    async def send() -> None:
        sent.set()

    task = asyncio.create_task(router.execute(82, send, timeout=0.2))
    await sent.wait()
    assert router.handle_response(1, Response(82, ResultCode.SUCCESS, b"old")) is False
    assert not task.done()
    assert router.handle_response(2, Response(82, ResultCode.SUCCESS, b"new")) is True
    assert await task == b"new"
    assert router.pending_count == 0


@pytest.mark.asyncio
async def test_device_rejection_becomes_exception() -> None:
    router = TransactionRouter(generation=1)

    async def send() -> None:
        router.handle_response(1, Response(82, ResultCode.BUSY, b""))

    with pytest.raises(CommandRejectedError) as caught:
        await router.execute(82, send, timeout=0.1)
    assert caught.value.result is ResultCode.BUSY


@pytest.mark.asyncio
async def test_timeout_invalidates_session_and_cleans_waiter() -> None:
    router = TransactionRouter(generation=1)

    async def send() -> None:
        return None

    with pytest.raises(TimeoutError):
        await router.execute(82, send, timeout=0.01)
    assert router.pending_count == 0
    assert router.valid is False
    with pytest.raises(SessionInvalidError):
        await router.execute(83, send, timeout=0.01)


@pytest.mark.asyncio
async def test_commands_are_serialized() -> None:
    router = TransactionRouter(generation=1)
    order: list[str] = []

    def sender(name: str, item_code: int) -> Callable[[], Awaitable[None]]:
        async def send() -> None:
            order.append(f"{name}:start")
            await asyncio.sleep(0)
            router.handle_response(1, Response(item_code, ResultCode.SUCCESS, b""))
            order.append(f"{name}:end")

        return send

    await asyncio.gather(
        router.execute(82, sender("lock", 82), timeout=0.2),
        router.execute(83, sender("unlock", 83), timeout=0.2),
    )
    assert order == ["lock:start", "lock:end", "unlock:start", "unlock:end"]
