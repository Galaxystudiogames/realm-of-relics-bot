"""Chat bridge Minecraft <-> Discord without a server mod.

Minecraft -> Discord: tails logs/latest.log (mounted into the container read-only).
Discord -> Minecraft: sends messages into the game via RCON (tellraw).
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ror.common import get_channel, mc_avatar
from ror.rcon import RconError, rcon_command

if TYPE_CHECKING:
    from main import RelicBot

log = logging.getLogger("ror.bridge")

PREFIX = r"^\[[^\]]+\] \[Server thread/INFO\]: (?:\[[^\]]*\] )?"
NAME = r"([A-Za-z0-9_]{1,16})"
RE_CHAT = re.compile(PREFIX + r"(?:\[Not Secure\] )?<" + NAME + r"> (.+)$")
RE_JOIN = re.compile(PREFIX + NAME + r" joined the game$")
RE_LEAVE = re.compile(PREFIX + NAME + r" left the game$")
RE_ADV = re.compile(PREFIX + NAME + r" has (made the advancement|completed the challenge|reached the goal) \[(.+)\]$")
RE_START = re.compile(PREFIX + r"Done \([\d.,]+s\)! For help")
RE_STOP = re.compile(PREFIX + r"Stopping server$")


class Bridge(commands.Cog):
    def __init__(self, bot: "RelicBot"):
        self.bot = bot
        self.cfg = bot.config.get("bridge", {})
        self.enabled = bool(self.cfg.get("enabled"))
        self.path = Path(self.cfg.get("log_file", ""))
        self._fh = None
        self._inode = None
        self._pos = 0
        self._buffer = ""
        self._first_open = True
        self._webhook: discord.Webhook | None = None

    async def cog_load(self) -> None:
        if self.enabled:
            self.tail.start()
            log.info("Chat bridge active, reading %s", self.path)

    async def cog_unload(self) -> None:
        self.tail.cancel()
        if self._fh:
            self._fh.close()

    # ------------------------------------------------------------------ RCON
    async def rcon(self, command: str) -> str:
        return await rcon_command(self.cfg.get("rcon_host", "127.0.0.1"), int(self.cfg.get("rcon_port", 25575)),
                                  os.getenv("RCON_PASSWORD", ""), command)

    async def broadcast_ingame(self, text: str, color: str = "gold") -> None:
        if not self.enabled:
            return
        msg = ["", {"text": "[Realm of Relics] ", "color": "dark_purple", "bold": True},
               {"text": text, "color": color, "bold": False}]
        try:
            await self.rcon("tellraw @a " + json.dumps(msg, ensure_ascii=False))
        except RconError as e:
            log.warning("In-game broadcast failed: %s", e)

    # ------------------------------------------------------------------ Discord -> MC
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not self.enabled or message.author.bot or message.webhook_id:
            return
        channel = get_channel(self.bot, "ingame_chat")
        if channel is None or message.channel.id != channel.id:
            return
        text = " ".join(message.clean_content.split())[:256]
        if message.attachments:
            text = (text + " [image]").strip()
        if not text:
            return
        name = message.author.display_name
        color = f"#{message.author.color.value:06x}" if message.author.color.value else "white"
        payload = ["", {"text": "[Discord] ", "color": "#5865F2"},
                   {"text": name, "color": color}, {"text": ": " + text, "color": "white"}]
        try:
            await self.rcon("tellraw @a " + json.dumps(payload, ensure_ascii=False))
        except RconError as e:
            log.warning("Message not sent to the game: %s", e)
            await message.add_reaction("⚠️")

    # ------------------------------------------------------------------ MC -> Discord
    async def webhook(self) -> discord.Webhook | None:
        channel = get_channel(self.bot, "ingame_chat")
        if channel is None:
            return None
        if self._webhook and self._webhook.channel_id == channel.id:
            return self._webhook
        stored = self.bot.store.get("bridge_webhook")
        if stored:
            try:
                hook = await self.bot.fetch_webhook(stored)
                if hook.channel_id == channel.id:
                    self._webhook = hook
                    return hook
            except discord.HTTPException:
                pass
        hook = await channel.create_webhook(name="Realm of Relics Bridge")
        self.bot.store.set("bridge_webhook", hook.id)
        self._webhook = hook
        return hook

    async def send_as(self, username: str, content: str, avatar: str | None = None) -> None:
        hook = await self.webhook()
        if hook is None:
            return
        await hook.send(content=content[:2000], username=username[:80], avatar_url=avatar,
                        allowed_mentions=discord.AllowedMentions.none())

    async def handle_line(self, line: str) -> None:
        if m := RE_CHAT.match(line):
            await self.send_as(m[1], discord.utils.escape_mentions(m[2]), mc_avatar(m[1]))
        elif self.cfg.get("forward_joins", True) and (m := RE_JOIN.match(line)):
            await self.send_as("Realm of Relics", f"📥 **{m[1]}** joined the server.")
        elif self.cfg.get("forward_joins", True) and (m := RE_LEAVE.match(line)):
            await self.send_as("Realm of Relics", f"📤 **{m[1]}** left the server.")
        elif self.cfg.get("forward_advancements", True) and (m := RE_ADV.match(line)):
            await self.send_as("Realm of Relics", f"🏆 **{m[1]}** has reached **[{m[3]}]**!")
        elif RE_START.match(line):
            await self.send_as("Realm of Relics", "🟢 The server has started.")
        elif RE_STOP.match(line):
            await self.send_as("Realm of Relics", "🔴 The server is shutting down.")

    def _read_new_lines(self) -> list[str]:
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return []
        if self._fh is None or st.st_ino != self._inode or st.st_size < self._pos:
            if self._fh:
                self._fh.close()
            self._fh = open(self.path, "r", encoding="utf-8", errors="replace")
            self._inode = st.st_ino
            self._buffer = ""
            if self._first_open:      # skip old lines on bot start
                self._fh.seek(0, os.SEEK_END)
                self._first_open = False
            self._pos = self._fh.tell()
        self._fh.seek(self._pos)
        data = self._fh.read()
        self._pos = self._fh.tell()
        if not data:
            return []
        self._buffer += data
        *lines, self._buffer = self._buffer.split("\n")
        return [ln.rstrip("\r") for ln in lines if ln.strip()]

    @tasks.loop(seconds=1)
    async def tail(self):
        for line in self._read_new_lines():
            try:
                await self.handle_line(line)
            except discord.HTTPException as e:
                log.warning("Bridge could not send: %s", e)

    @tail.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    @tail.error
    async def _tail_error(self, error: BaseException):
        log.exception("Error in chat bridge", exc_info=error)
        self.tail.restart()

    # ------------------------------------------------------------------ commands
    @app_commands.command(name="whitelist", description="Adds a player to the whitelist (via RCON).")
    @app_commands.describe(player="Minecraft name", remove="Remove from the whitelist instead")
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.guild_only()
    async def whitelist(self, interaction: discord.Interaction, player: str, remove: bool = False):
        from ror.common import is_staff
        if not is_staff(self.bot, interaction.user):
            return await interaction.response.send_message("Staff only.", ephemeral=True)
        if not re.fullmatch(r"[A-Za-z0-9_]{1,16}", player):
            return await interaction.response.send_message("Invalid Minecraft name.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            out = await self.rcon(f"whitelist {'remove' if remove else 'add'} {player}")
        except RconError as e:
            return await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
        await interaction.followup.send(f"✅ `{out or 'OK'}`", ephemeral=True)

    @app_commands.command(name="mc", description="Runs a console command on the Minecraft server.")
    @app_commands.describe(command="Without the leading slash, e.g.: say Hello")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def mc(self, interaction: discord.Interaction, command: str):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("Admins only.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            out = await self.rcon(command.lstrip("/"))
        except RconError as e:
            return await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
        out = re.sub(r"§.", "", out)[:1900]
        await interaction.followup.send(f"```\n{out or '(no output)'}\n```", ephemeral=True)
        if logs := get_channel(self.bot, "logs"):
            await logs.send(f"🖥️ {interaction.user.mention} ran `/{command[:200]}`.",
                            allowed_mentions=discord.AllowedMentions.none())


async def setup(bot: "RelicBot") -> None:
    await bot.add_cog(Bridge(bot))
