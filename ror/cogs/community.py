"""Welcome messages, logs and general commands (/ip, /help)."""
from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ror.common import embed, fill, get_channel

if TYPE_CHECKING:
    from main import RelicBot


class Community(commands.Cog):
    def __init__(self, bot: "RelicBot"):
        self.bot = bot

    async def _log(self, e: discord.Embed) -> None:
        if logs := get_channel(self.bot, "logs"):
            await logs.send(embed=e)

    # ------------------------------------------------------------------ events
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if ch := get_channel(self.bot, "welcome"):
            e = embed(f"👋 Welcome, {member.display_name}!",
                      fill(self.bot, self.bot.config.get("welcome_text", "Read {rules}.")))
            e.set_thumbnail(url=member.display_avatar.url)
            e.set_footer(text=f"Member #{member.guild.member_count} · Realm of Relics")
            await ch.send(content=member.mention, embed=e)
        await self._log(embed("📥 Joined", f"{member.mention} `{member}`\nAccount created: "
                                          f"{discord.utils.format_dt(member.created_at, 'R')}", color=0x2ECC71))

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        await self._log(embed("📤 Left", f"{member.mention} `{member}`", color=0xE67E22))

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.author.bot or not message.guild or message.channel.id == getattr(
                get_channel(self.bot, "logs"), "id", None):
            return
        await self._log(embed("🗑️ Message deleted", f"**By:** {message.author.mention} in "
                                                    f"{message.channel.mention}\n"
                                                    f"{message.content[:1500] or '*(no text)*'}", color=0xE74C3C))

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if before.author.bot or not before.guild or before.content == after.content:
            return
        e = embed("✏️ Message edited", f"**By:** {before.author.mention} in {before.channel.mention} "
                                      f"([jump]({after.jump_url}))", color=0xF1C40F)
        e.add_field(name="Before", value=before.content[:1000] or "—", inline=False)
        e.add_field(name="After", value=after.content[:1000] or "—", inline=False)
        await self._log(e)

    # ------------------------------------------------------------------ commands
    @app_commands.command(name="ip", description="Shows the Minecraft server address.")
    async def ip(self, interaction: discord.Interaction):
        mc = self.bot.config.get("minecraft", {})
        await interaction.response.send_message(
            f"🌍 **Realm of Relics:** `{mc.get('display_address', '—')}` ({mc.get('version_hint', '')})")

    @app_commands.command(name="help", description="All bot commands.")
    async def help(self, interaction: discord.Interaction):
        e = embed("📖 Commands")
        e.add_field(name="Everyone", inline=False, value=(
            "`/ip` – server address\n`/status` – who's online right now?\n`/event plan` – relic release plan"))
        e.add_field(name="Event Hosts & staff", inline=False, value=(
            "`/event announce` – schedule a weapon release (reminders 1 h before and at the start)\n"
            "`/event ritual` – post ritual coordinates\n`/event winner` – announce a relic's new wielder\n"
            "`/event cancel` – cancel a scheduled release"))
        e.add_field(name="Moderation", inline=False, value=(
            "`/announce` – embed in #announcements or #updates\n`/clear` – delete messages\n"
            "`/whitelist` – whitelist a player (RCON)\n`/mc` – console command (admins only)\n"
            "`/ticket close` / `/ticket add` – manage tickets\n`/setup` – (re)build the server (admins only)"))
        await interaction.response.send_message(embed=e, ephemeral=True)


async def setup(bot: "RelicBot") -> None:
    await bot.add_cog(Community(bot))
