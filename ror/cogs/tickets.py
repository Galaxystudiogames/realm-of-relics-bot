"""Ticket commands (the buttons themselves live in ror/views.py)."""
from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ror.common import staff_only
from ror.views import close_ticket

if TYPE_CHECKING:
    from main import RelicBot


class Tickets(commands.Cog):
    ticket = app_commands.Group(name="ticket", description="Manage tickets", guild_only=True,
                                default_permissions=discord.Permissions(manage_messages=True))

    def __init__(self, bot: "RelicBot"):
        self.bot = bot

    def _is_ticket(self, channel) -> bool:
        return str(channel.id) in self.bot.store.get("tickets", {})

    @ticket.command(name="close", description="Closes this ticket and saves the transcript to #logs.")
    @staff_only()
    async def close(self, interaction: discord.Interaction):
        if not self._is_ticket(interaction.channel):
            return await interaction.response.send_message("This is not an open ticket.", ephemeral=True)
        await interaction.response.send_message("🔒 Closing ticket …")
        await close_ticket(self.bot, interaction.channel, interaction.user)

    @ticket.command(name="add", description="Adds someone to this ticket.")
    @staff_only()
    async def add(self, interaction: discord.Interaction, member: discord.Member):
        if not self._is_ticket(interaction.channel):
            return await interaction.response.send_message("This is not an open ticket.", ephemeral=True)
        await interaction.channel.set_permissions(member, view_channel=True, send_messages=True,
                                                  read_message_history=True)
        await interaction.response.send_message(f"➕ Added {member.mention}.")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        tickets = self.bot.store.get("tickets", {})
        if tickets.pop(str(channel.id), None) is not None:
            self.bot.store.set("tickets", tickets)


async def setup(bot: "RelicBot") -> None:
    await bot.add_cog(Tickets(bot))
