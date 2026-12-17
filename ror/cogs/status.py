"""Live status of the Minecraft server: embed in #server-status, bot activity and /status."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks
from mcstatus import JavaServer

from ror.common import embed, ensure_panel, get_channel

if TYPE_CHECKING:
    from main import RelicBot

log = logging.getLogger("ror.status")


class Status(commands.Cog):
    def __init__(self, bot: "RelicBot"):
        self.bot = bot
        self.mc = bot.config.get("minecraft", {})
        self.last_online: bool | None = None
        self.loop.change_interval(seconds=max(20, int(self.mc.get("status_interval_seconds", 60))))

    async def cog_load(self) -> None:
        self.loop.start()

    async def cog_unload(self) -> None:
        self.loop.cancel()

    async def query(self):
        try:
            server = JavaServer(self.mc.get("host", "127.0.0.1"), int(self.mc.get("port", 25565)), timeout=4)
            return await server.async_status()
        except Exception as e:  # noqa: BLE001 – offline, timeout, DNS …
            log.debug("Status query failed: %s", e)
            return None

    def build_embed(self, status) -> discord.Embed:
        address = self.mc.get("display_address", "—")
        if status is None:
            e = embed("🔴 Server offline", "The server is currently unreachable – maintenance or a restart. "
                                         "Check #announcements for info.", color=0xE74C3C)
            e.add_field(name="🌍 Address", value=f"`{address}`")
        else:
            players = status.players
            names = sorted(p.name for p in (players.sample or []) if p.name and not p.name.startswith("§"))
            e = embed("🟢 Server online", color=0x2ECC71)
            try:
                motd = status.motd.to_plain().strip()
                if motd:
                    e.description = f"*{motd}*"
            except Exception:  # noqa: BLE001
                pass
            e.add_field(name="🌍 Address", value=f"`{address}`")
            e.add_field(name="👥 Players", value=f"**{players.online}** / {players.max}")
            e.add_field(name="📶 Ping", value=f"{round(status.latency)} ms")
            if names:
                e.add_field(name="Online now", value=", ".join(f"`{n}`" for n in names[:30]), inline=False)
            e.add_field(name="Version", value=status.version.name[:100], inline=False)
        e.timestamp = discord.utils.utcnow()
        e.set_footer(text="Last updated")
        return e

    async def refresh(self):
        status = await self.query()
        online = status is not None
        if online:
            activity = discord.Game(f"{status.players.online}/{status.players.max} online · Realm of Relics")
            await self.bot.change_presence(status=discord.Status.online, activity=activity)
        else:
            await self.bot.change_presence(status=discord.Status.idle,
                                           activity=discord.CustomActivity("Server offline"))
        if ch := get_channel(self.bot, "status"):
            try:
                await ensure_panel(self.bot, "status", ch, embeds=[self.build_embed(status)])
            except discord.HTTPException as e:
                log.warning("Could not update status embed: %s", e)
        if self.last_online is not None and online != self.last_online:
            log.info("Minecraft server is now %s", "online" if online else "offline")
        self.last_online = online
        return status

    @tasks.loop(seconds=60)
    async def loop(self):
        await self.refresh()

    @loop.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    @app_commands.command(name="status", description="Is the Minecraft server online, and who is playing?")
    async def status(self, interaction: discord.Interaction):
        await interaction.response.defer()
        status = await self.query()
        await interaction.followup.send(embed=self.build_embed(status))


async def setup(bot: "RelicBot") -> None:
    await bot.add_cog(Status(bot))
