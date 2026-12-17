"""/setup – creates roles, categories, channels and panels. Safe to run repeatedly."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ror import views
from ror.common import LAYOUT, ROLES, WEAPONS, CategorySpec, ChannelSpec, embed, ensure_panel, fill

if TYPE_CHECKING:
    from main import RelicBot

log = logging.getLogger("ror.setup")
DEFAULT_CHANNEL_NAMES = {"general", "text channels", "voice channels", "allgemein", "textkanäle", "sprachkanäle"}


def _overwrites(guild: discord.Guild, roles: dict[str, discord.Role], visibility: str, readonly: bool,
                ) -> dict[discord.abc.Snowflake, discord.PermissionOverwrite]:
    ow: dict = {guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, connect=True,
                                                      manage_messages=True, embed_links=True,
                                                      manage_webhooks=True, read_message_history=True)}
    staff = discord.PermissionOverwrite(view_channel=True, send_messages=True, connect=True, speak=True)
    if visibility == "staff":
        ow[guild.default_role] = discord.PermissionOverwrite(view_channel=False)
        ow[roles["admin"]] = staff
        ow[roles["mod"]] = staff
        return ow

    if visibility == "public":
        ow[guild.default_role] = discord.PermissionOverwrite(view_channel=True, send_messages=False,
                                                             add_reactions=False, create_public_threads=False)
    else:
        ow[guild.default_role] = discord.PermissionOverwrite(view_channel=False)

    member = discord.PermissionOverwrite(view_channel=True, connect=True, speak=True)
    if readonly:
        member.update(send_messages=False, create_public_threads=False, create_private_threads=False,
                      add_reactions=True)
    else:
        member.update(send_messages=True)
    ow[roles["spieler"]] = member
    for key in ("admin", "mod", "eventleiter"):
        ow[roles[key]] = staff
    return ow


class Setup(commands.Cog):
    def __init__(self, bot: "RelicBot"):
        self.bot = bot

    async def cog_load(self) -> None:
        for view_cls in views.PERSISTENT_VIEWS:
            self.bot.add_view(view_cls())

    # ------------------------------------------------------------------ building blocks
    async def ensure_roles(self, guild: discord.Guild, created: list[str]) -> dict[str, discord.Role]:
        stored = self.bot.store.get("roles", {})
        result: dict[str, discord.Role] = {}
        for key, spec in ROLES.items():
            role = guild.get_role(stored.get(key, 0)) or discord.utils.get(guild.roles, name=spec.name)
            if role is None:
                role = await guild.create_role(name=spec.name, colour=discord.Colour(spec.color), hoist=spec.hoist,
                                               mentionable=spec.mentionable, permissions=spec.perms,
                                               reason="Realm of Relics setup")
                created.append(f"Role **{spec.name}**")
            result[key] = role
        # roles this bot created in an older version and that are no longer part of the layout
        for key, rid in stored.items():
            if key not in ROLES and (old := guild.get_role(rid)) and not old.managed:
                await old.delete(reason="Realm of Relics setup: role no longer used")
                created.append(f"🗑️ Removed role **{old.name}**")
        self.bot.store.set("roles", {k: r.id for k, r in result.items()})
        return result

    async def ensure_channels(self, guild: discord.Guild, roles: dict[str, discord.Role], reset_perms: bool,
                              created: list[str]) -> None:
        stored: dict = self.bot.store.get("channels", {})

        for position, cat_spec in enumerate(LAYOUT):
            ow = _overwrites(guild, roles, cat_spec.visibility, readonly=False)
            category = (guild.get_channel(stored.get(cat_spec.key, 0))
                        or discord.utils.get(guild.categories, name=cat_spec.name))
            if category is None:
                category = await guild.create_category(cat_spec.name, overwrites=ow, reason="Realm of Relics setup")
                created.append(f"Category **{cat_spec.name}**")
            else:
                changes = {"overwrites": ow} if reset_perms else {}
                if category.name != cat_spec.name:
                    changes["name"] = cat_spec.name
                if changes:
                    await category.edit(**changes)
            stored[cat_spec.key] = category.id
            if category.position != position:
                try:
                    await category.edit(position=position)
                except discord.HTTPException:
                    pass
            for ch_spec in cat_spec.channels:
                await self._ensure_channel(guild, category, cat_spec, ch_spec, roles, reset_perms, stored, created)

        # channels/categories this bot created in an older version and that are no longer part of the layout
        wanted = {c.key for cat in LAYOUT for c in cat.channels} | {cat.key for cat in LAYOUT}
        obsolete = [k for k in stored if k not in wanted]
        # channels first, categories last (a category must be empty to look tidy)
        for key in sorted(obsolete, key=lambda k: k.startswith("cat_")):
            old = guild.get_channel(stored.pop(key))
            if old is None:
                continue
            if isinstance(old, discord.CategoryChannel) and old.channels:
                continue  # still holds channels someone added by hand – leave it alone
            await old.delete(reason="Realm of Relics setup: channel no longer used")
            created.append(f"🗑️ Removed #{old.name}")
        panels = self.bot.store.get("panels", {})
        for key in [k for k in panels if k not in {"welcome", "rules", "mods", "tickets", "plan", "status"}]:
            panels.pop(key)
        self.bot.store.set("panels", panels)
        self.bot.store.set("channels", stored)

    async def _ensure_channel(self, guild: discord.Guild, category: discord.CategoryChannel, cat_spec: CategorySpec,
                              spec: ChannelSpec, roles, reset_perms: bool, stored: dict, created: list[str]):
        ow = _overwrites(guild, roles, cat_spec.visibility, spec.readonly)
        channel = guild.get_channel(stored.get(spec.key, 0)) or discord.utils.get(category.channels, name=spec.name)
        if channel is None:
            if spec.kind == "voice":
                channel = await guild.create_voice_channel(spec.name, category=category, overwrites=ow,
                                                           reason="Realm of Relics setup")
            else:
                channel = await guild.create_text_channel(spec.name, category=category, overwrites=ow,
                                                          topic=spec.topic, reason="Realm of Relics setup")
            created.append(f"Channel {channel.mention}")
        else:
            changes: dict = {"overwrites": ow} if reset_perms else {}
            if channel.name != spec.name:
                changes["name"] = spec.name
            if channel.category_id != category.id:
                changes["category"] = category
                changes["overwrites"] = ow
            if spec.kind == "text" and spec.topic and channel.topic != spec.topic:
                changes["topic"] = spec.topic
            if changes:
                await channel.edit(**changes)
        stored[spec.key] = channel.id

    async def ensure_panels(self) -> None:
        def get(key: str):
            return self.bot.get_channel(self.bot.store.get("channels", {}).get(key, 0))

        if ch := get("welcome"):
            mc = self.bot.config.get("minecraft", {})
            e = embed("Welcome to the Realm of Relics",
                      "A survival SMP with **legendary weapons** that get unlocked one by one. Whoever completes "
                      "the ritual first holds the relic in their hands – and everyone else may try to take it.")
            e.add_field(name="🌍 Address", value=f"`{mc.get('display_address', '—')}`", inline=True)
            e.add_field(name="🧩 Version", value=mc.get("version_hint", "—"), inline=True)
            e.add_field(name="🗡️ The relics",
                        value="\n".join(f"{w.emoji} **{w.name}**" for w in WEAPONS.values()), inline=False)
            e.add_field(name="Getting started",
                        value=fill(self.bot, "1. Read the rules in {rules}\n2. Check the allowed mods in "
                                             "{approved_mods}\n3. Join the server and have fun"), inline=False)
            await ensure_panel(self.bot, "welcome", ch, embeds=[e])
        if ch := get("rules"):
            await ensure_panel(self.bot, "rules", ch, embeds=views.rules_embeds(self.bot), view=views.VerifyView())
        if ch := get("approved_mods"):
            await ensure_panel(self.bot, "mods", ch, embeds=[self.mods_embed()])
        if ch := get("tickets"):
            await ensure_panel(self.bot, "tickets", ch, embeds=views.ticket_embeds(), view=views.TicketPanelView())
        if events := self.bot.get_cog("Events"):
            await events.refresh_plan()
        if status := self.bot.get_cog("Status"):
            await status.refresh()

    def mods_embed(self) -> discord.Embed:
        groups: dict = self.bot.config.get("approved_mods", {})
        e = embed("Approved mods", "Client mods that change gameplay and are allowed on the Realm of Relics. "
                                   "**Any other gameplay mod can get you punished.**")
        for group, mods in groups.items():
            e.add_field(name=group, value="\n".join(f"• {m}" for m in mods)[:1024] or "—", inline=False)
        if note := self.bot.config.get("approved_mods_note"):
            e.add_field(name="Good to know", value=fill(self.bot, note), inline=False)
        return e

    # ------------------------------------------------------------------ command
    @app_commands.command(name="setup", description="Sets up the Realm of Relics server (safe to run again).")
    @app_commands.describe(remove_default_channels="Deletes Discord's default 'general' channels",
                           reset_permissions="Resets the permissions of all bot channels to the defaults")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def setup(self, interaction: discord.Interaction, remove_default_channels: bool = False,
                    reset_permissions: bool = False):
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        if not guild.me.guild_permissions.administrator:
            return await interaction.followup.send(
                "⚠️ I need the **Administrator** permission to create roles and channels.\n"
                "Server Settings → Roles → my bot role → enable Administrator.", ephemeral=True)

        created: list[str] = []
        roles = await self.ensure_roles(guild, created)
        await self.ensure_channels(guild, roles, reset_permissions, created)

        removed = []
        if remove_default_channels:
            ours = set(self.bot.store.get("channels", {}).values())
            for ch in list(guild.channels):
                if ch.id not in ours and ch.name.lower() in DEFAULT_CHANNEL_NAMES:
                    removed.append(ch.name)
                    await ch.delete(reason="Realm of Relics setup: default channel")

        await self.ensure_panels()

        bot_role = guild.me.top_role
        warn = ""
        if any(r.position >= bot_role.position for k, r in roles.items() if k != "admin"):
            warn = ("\n\n⚠️ Drag my bot role to the **very top** in Server Settings → Roles, otherwise I can't "
                    "hand out roles.")
        summary = "\n".join(f"• {c}" for c in created[:40]) or "Everything already existed – panels refreshed."
        if removed:
            summary += "\n\n🗑️ Removed: " + ", ".join(removed)
        await interaction.followup.send(f"✅ **Setup complete.**\n{summary}{warn}\n\n"
                                        f"Now give yourself the **Admin** role and your team **Moderator** "
                                        f"or **Event Host**.", ephemeral=True)
        log.info("Setup run by %s (%d created)", interaction.user, len(created))


async def setup(bot: "RelicBot") -> None:
    await bot.add_cog(Setup(bot))
