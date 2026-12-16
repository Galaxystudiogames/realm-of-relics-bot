"""Moderation: announcements via a form, bulk delete."""
from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ror.common import embed, get_channel, get_role, staff_only

if TYPE_CHECKING:
    from main import RelicBot

TARGETS = [
    app_commands.Choice(name="📢 Announcements", value="announcements"),
    app_commands.Choice(name="🛠️ Updates", value="updates"),
]


class AnnouncementModal(discord.ui.Modal, title="Announcement"):
    heading = discord.ui.TextInput(label="Title", max_length=200)
    body = discord.ui.TextInput(label="Text", style=discord.TextStyle.paragraph, max_length=4000)

    def __init__(self, bot: "RelicBot", target: str, ping: bool):
        super().__init__()
        self.bot, self.target, self.do_ping = bot, target, ping

    async def on_submit(self, interaction: discord.Interaction):
        channel = get_channel(self.bot, self.target)
        if channel is None:
            return await interaction.response.send_message("Channel missing – run /setup first.", ephemeral=True)
        e = embed(self.heading.value, self.body.value)
        e.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
        e.timestamp = discord.utils.utcnow()
        content = None
        if self.do_ping:
            role = get_role(self.bot, interaction.guild, "update_ping")
            content = role.mention if role else None
        msg = await channel.send(content=content, embed=e)
        await interaction.response.send_message(f"✅ Posted: {msg.jump_url}", ephemeral=True)


class Moderation(commands.Cog):
    def __init__(self, bot: "RelicBot"):
        self.bot = bot

    @app_commands.command(name="announce", description="Posts an announcement as an embed.")
    @app_commands.describe(channel="Where to post it", ping="Mention the Update Ping role?")
    @app_commands.choices(channel=TARGETS)
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.guild_only()
    @staff_only()
    async def announce(self, interaction: discord.Interaction, channel: app_commands.Choice[str],
                       ping: bool = False):
        await interaction.response.send_modal(AnnouncementModal(self.bot, channel.value, ping))

    @app_commands.command(name="clear", description="Deletes the most recent messages in this channel.")
    @app_commands.describe(amount="1–100")
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.guild_only()
    @staff_only()
    async def clear(self, interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100]):
        await interaction.response.defer(ephemeral=True)
        deleted = await interaction.channel.purge(limit=amount)
        await interaction.followup.send(f"🧹 Deleted {len(deleted)} messages.", ephemeral=True)


async def setup(bot: "RelicBot") -> None:
    await bot.add_cog(Moderation(bot))
