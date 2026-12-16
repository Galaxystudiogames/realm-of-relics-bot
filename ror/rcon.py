"""Minimal async RCON client (Minecraft / Source RCON protocol)."""
import asyncio
import struct


class RconError(Exception):
    pass


async def rcon_command(host: str, port: int, password: str, command: str, timeout: float = 5) -> str:
    if not password:
        raise RconError("No RCON password set (RCON_PASSWORD in .env).")
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, asyncio.TimeoutError) as e:
        raise RconError(f"RCON unreachable ({host}:{port}): {e}") from e

    async def send(req_id: int, kind: int, payload: str) -> None:
        body = struct.pack("<ii", req_id, kind) + payload.encode("utf-8") + b"\x00\x00"
        writer.write(struct.pack("<i", len(body)) + body)
        await writer.drain()

    async def recv() -> tuple[int, str]:
        length = struct.unpack("<i", await reader.readexactly(4))[0]
        body = await reader.readexactly(length)
        req_id = struct.unpack("<i", body[:4])[0]
        return req_id, body[8:-2].decode("utf-8", "replace")

    try:
        await send(1, 3, password)
        req_id, _ = await asyncio.wait_for(recv(), timeout)
        if req_id == -1:
            raise RconError("Wrong RCON password.")
        await send(2, 2, command)
        _, response = await asyncio.wait_for(recv(), timeout)
        return response
    except (asyncio.IncompleteReadError, asyncio.TimeoutError, OSError) as e:
        raise RconError(f"RCON error: {e}") from e
    finally:
        writer.close()
