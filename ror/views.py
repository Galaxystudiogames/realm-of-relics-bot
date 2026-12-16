"""Persistent buttons (they survive bot restarts) and the panels they sit on."""
from __future__ import annotations

import io
import time
from typing import TYPE_CHECKING

import discord

from ror import common
from ror.common import SELF_ROLES, embed, fill, get_channel, get_role, staff_roles

if TYPE_CHECKING:
    from main import RelicBot


def _bot(interaction: discord.Interaction) -> "RelicBot":
    return interaction.client  # type: ignore[return-value]


# =========================================================================== Rules / verification
class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Accept the rules", emoji="✅", style=discord.ButtonStyle.success,
                       custom_id="ror:verify")
    async def verify(self, interaction: discord.Interaction, _: discord.ui.Button):
        bot = _bot(interaction)
        role = get_role(bot, interaction.guild, "spieler")
        if role is None:
            return await interaction.response.send_message("The server hasn't been set up yet (/setup).",
                                                           ephemeral=True)
        if role in interaction.user.roles:
            return await interaction.response.send_message("You're already verified. ✨", ephemeral=True)
        await interaction.user.add_roles(role, reason="Accepted the rules")
        await interaction.response.send_message(
            fill(bot, "Welcome to the **Realm of Relics**! ⚔️\nGrab your notifications in {roles} "
                      "and check {status} for the server address."),
            ephemeral=True)


def rules_embeds(bot: "RelicBot") -> list[discord.Embed]:
    rules = bot.config.get("rules", [])
    text = "\n\n".join(f"**§{i}** {fill(bot, r)}" for i, r in enumerate(rules, 1))
    e = embed("📜 Rules of the Realm of Relics", text)
    e.add_field(name="Unlock the server", value="By clicking the button below you confirm that you have read "
                                                "and will follow the rules. After that you can see every channel.",
                inline=False)
    return [e]


# =========================================================================== Self roles
class RolesView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for key, (emoji, label, _) in SELF_ROLES.items():
            button = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary,
                                       custom_id=f"ror:role:{key}")
            button.callback = self._make_callback(key)
            self.add_item(button)

    @staticmethod
    def _make_callback(key: str):
        async def callback(interaction: discord.Interaction):
            role = get_role(_bot(interaction), interaction.guild, key)
            if role is None:
                return await interaction.response.send_message("This role no longer exists, please tell the "
                                                               "staff.", ephemeral=True)
            if role in interaction.user.roles:
                await interaction.user.remove_roles(role, reason="Self role")
                await interaction.response.send_message(f"➖ Removed {role.mention}.", ephemeral=True)
            else:
                await interaction.user.add_roles(role, reason="Self role")
                await interaction.response.send_message(f"➕ Added {role.mention}.", ephemeral=True)
        return callback


def roles_embeds() -> list[discord.Embed]:
    lines = [f"{emoji} **{label}** – {desc}" for emoji, label, desc in SELF_ROLES.values()]
    return [embed("🎭 Notifications", "Click a button to toggle the role on or off.\n\n" + "\n".join(lines))]


# =========================================================================== Tickets
class TicketModal(discord.ui.Modal, title="Open a ticket"):
    subject = discord.ui.TextInput(label="What is it about?", max_length=100,
                                   placeholder="e.g. griefing report, lost item, question …")
    details = discord.ui.TextInput(label="Description", style=discord.TextStyle.paragraph, max_length=1500,
                                   required=False, placeholder="Coordinates, player names, time …")

    async def on_submit(self, interaction: discord.Interaction):
        bot = _bot(interaction)
        guild, user = interaction.guild, interaction.user
        tickets: dict = bot.store.get("tickets", {})
        for cid, t in tickets.items():
            if t["user"] == user.id and guild.get_channel(int(cid)):
                return await interaction.response.send_message(f"You already have an open ticket: <#{cid}>",
                                                               ephemeral=True)
        category = get_channel(bot, "cat_support")
        number = bot.store.get("ticket_counter", 0) + 1
        bot.store.set("ticket_counter", number)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(view_channel=True, send_messages=True, attach_files=True,
                                              read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True,
                                                  read_message_history=True),
        }
        for role in staff_roles(bot, guild):
            overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True,
                                                           attach_files=True, read_message_history=True)
        channel = await guild.create_text_channel(
            f"ticket-{number:04d}-{user.name}"[:90], category=category, overwrites=overwrites,
            topic=f"Ticket by {user} · {self.subject.value}", reason="Ticket opened")
        tickets[str(channel.id)] = {"user": user.id, "subject": self.subject.value, "opened": int(time.time()),
                                    "number": number}
        bot.store.set("tickets", tickets)

        e = embed(f"🎫 Ticket #{number:04d} – {self.subject.value}", self.details.value or None)
        e.set_author(name=str(user), icon_url=user.display_avatar.url)
        e.add_field(name="What happens next?", value="A staff member will reply here. Feel free to add "
                                                      "everything important already (screenshots help!).")
        mentions = " ".join(r.mention for r in staff_roles(bot, guild))
        await channel.send(content=f"{user.mention} {mentions}", embed=e, view=TicketControlView())
        await interaction.response.send_message(f"Your ticket is open: {channel.mention}", ephemeral=True)


class TicketPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open a ticket", emoji="🎫", style=discord.ButtonStyle.primary,
                       custom_id="ror:ticket:open")
    async def open(self, interaction: discord.Interaction, _: discord.ui.Button):
        await interaction.response.send_modal(TicketModal())


class _ConfirmClose(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)

    @discord.ui.button(label="Yes, close it", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button):
        await interaction.response.edit_message(content="🔒 Closing ticket …", view=None)
        await close_ticket(_bot(interaction), interaction.channel, interaction.user)


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close ticket", emoji="🔒", style=discord.ButtonStyle.danger,
                       custom_id="ror:ticket:close")
    async def close(self, interaction: discord.Interaction, _: discord.ui.Button):
        bot = _bot(interaction)
        ticket = bot.store.get("tickets", {}).get(str(interaction.channel.id))
        if ticket is None:
            return await interaction.response.send_message("This is not an open ticket.", ephemeral=True)
        if interaction.user.id != ticket["user"] and not common.is_staff(bot, interaction.user):
            return await interaction.response.send_message("Only the ticket author or staff can close it.",
                                                           ephemeral=True)
        await interaction.response.send_message("Really close this ticket?", view=_ConfirmClose(),
                                                ephemeral=True)


async def close_ticket(bot: "RelicBot", channel: discord.TextChannel, closed_by: discord.abc.User) -> None:
    tickets: dict = bot.store.get("tickets", {})
    ticket = tickets.pop(str(channel.id), None)
    bot.store.set("tickets", tickets)

    lines = []
    async for m in channel.history(limit=None, oldest_first=True):
        text = m.content or ""
        for e in m.embeds:
            text += f" [Embed: {e.title or ''} {e.description or ''}]"
        for a in m.attachments:
            text += f" [Attachment: {a.url}]"
        lines.append(f"[{m.created_at:%Y-%m-%d %H:%M}] {m.author}: {text}")
    logs = get_channel(bot, "logs")
    if logs and ticket:
        e = embed(f"🎫 Ticket #{ticket.get('number', 0):04d} closed",
                  f"**Subject:** {ticket['subject']}\n**Author:** <@{ticket['user']}>\n**Closed by:** "
                  f"{closed_by.mention}", color=0x95A5A6)
        file = discord.File(io.BytesIO("\n".join(lines).encode("utf-8")), filename=f"{channel.name}.txt")
        await logs.send(embed=e, file=file)
    await channel.delete(reason=f"Ticket closed by {closed_by}")


def ticket_embeds() -> list[discord.Embed]:
    return [embed("🎫 Support", "Need help from the staff? Reporting a player, lost an item, question about a "
                               "ritual?\n\nClick **Open a ticket** – a private channel is created that only you "
                               "and the staff can see.")]


PERSISTENT_VIEWS = (VerifyView, RolesView, TicketPanelView, TicketControlView)
