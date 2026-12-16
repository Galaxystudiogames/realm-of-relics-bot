"""Shared definitions: roles, channel layout, weapons, helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import discord
from discord import app_commands

if TYPE_CHECKING:
    from main import RelicBot

BRAND = 0xC9A227  # relic gold
SERVER_NAME = "Realm of Relics"


# --------------------------------------------------------------------------- Roles
@dataclass
class RoleSpec:
    name: str
    color: int
    hoist: bool = False
    mentionable: bool = False
    perms: discord.Permissions = field(default_factory=discord.Permissions.none)


# Order = hierarchy (first = highest role)
ROLES: dict[str, RoleSpec] = {
    "admin": RoleSpec("Admin", 0xE74C3C, hoist=True, perms=discord.Permissions(administrator=True)),
    "mod": RoleSpec("Moderator", 0x3498DB, hoist=True, perms=discord.Permissions(
        kick_members=True, ban_members=True, manage_messages=True, moderate_members=True,
        manage_nicknames=True, move_members=True, mute_members=True, deafen_members=True,
        manage_threads=True, manage_events=True, view_audit_log=True)),
    "eventleiter": RoleSpec("Event Host", BRAND, hoist=True, mentionable=True,
                            perms=discord.Permissions(manage_events=True)),
    "spieler": RoleSpec("Player", 0x2ECC71),
    "event_ping": RoleSpec("Event Ping", 0xE67E22, mentionable=True),
    "ritual_ping": RoleSpec("Ritual Ping", 0x9B59B6, mentionable=True),
    "update_ping": RoleSpec("Update Ping", 0x95A5A6, mentionable=True),
}

# Roles players can toggle themselves in #roles
SELF_ROLES = {
    "event_ping": ("⚔️", "Event Ping", "Weapon releases & events"),
    "ritual_ping": ("🔮", "Ritual Ping", "Get ritual coordinates instantly"),
    "update_ping": ("📢", "Update Ping", "Server updates & maintenance"),
}


# --------------------------------------------------------------------------- Channels
@dataclass
class ChannelSpec:
    key: str
    name: str
    kind: str = "text"          # text | voice
    readonly: bool = False      # players can only read
    topic: str | None = None


@dataclass
class CategorySpec:
    key: str
    name: str
    visibility: str             # public (everyone) | member (players only) | staff
    channels: list[ChannelSpec]


LAYOUT: list[CategorySpec] = [
    CategorySpec("cat_info", "📜 INFO", "public", [
        ChannelSpec("welcome", "👋・welcome", readonly=True, topic="Welcome to the Realm of Relics!"),
        ChannelSpec("rules", "📜・rules", readonly=True, topic="Read the rules and unlock the server."),
    ]),
    CategorySpec("cat_news", "📢 NEWS", "member", [
        ChannelSpec("announcements", "📢・announcements", readonly=True, topic="Important announcements"),
        ChannelSpec("updates", "🛠️・updates", readonly=True, topic="Server updates, maintenance, patch notes"),
        ChannelSpec("status", "🟢・server-status", readonly=True, topic="Live status of the Minecraft server"),
        ChannelSpec("roles", "🎭・roles", readonly=True, topic="Pick your notifications"),
    ]),
    CategorySpec("cat_relics", "⚔️ RELICS", "member", [
        ChannelSpec("weapon_events", "⚔️・weapon-events", readonly=True,
                    topic="Release dates of the legendary weapons"),
        ChannelSpec("rituals", "🔮・rituals", readonly=True, topic="Ritual coordinates — first come, first served…"),
        ChannelSpec("relic_talk", "🗡️・relic-talk", topic="Theories, strategies, recipes"),
        ChannelSpec("trading", "💰・trading", topic="Buy, sell, trade"),
    ]),
    CategorySpec("cat_community", "💬 COMMUNITY", "member", [
        ChannelSpec("general", "💬・general"),
        ChannelSpec("ingame_chat", "🎮・ingame-chat", topic="Linked to the Minecraft chat"),
        ChannelSpec("media", "📸・media", topic="Screenshots & builds"),
        ChannelSpec("suggestions", "💡・suggestions", topic="Ideas for the server"),
        ChannelSpec("bugs", "🐛・bug-reports", topic="Please include coordinates & a description"),
    ]),
    CategorySpec("cat_support", "🎫 SUPPORT", "member", [
        ChannelSpec("tickets", "🎫・open-a-ticket", readonly=True, topic="Get help from the staff"),
    ]),
    CategorySpec("cat_voice", "🔊 VOICE", "member", [
        ChannelSpec("vc_lobby", "🔊 Lobby", kind="voice"),
        ChannelSpec("vc_1", "⛏️ Group 1", kind="voice"),
        ChannelSpec("vc_2", "⛏️ Group 2", kind="voice"),
        ChannelSpec("vc_event", "⚔️ Event", kind="voice"),
        ChannelSpec("vc_afk", "💤 AFK", kind="voice"),
    ]),
    CategorySpec("cat_team", "🛡️ STAFF", "staff", [
        ChannelSpec("team_chat", "🛡️・staff-chat"),
        ChannelSpec("logs", "📋・logs", topic="Joins, leaves, deleted messages, ticket transcripts"),
        ChannelSpec("vc_team", "🛡️ Staff", kind="voice"),
    ]),
]


# --------------------------------------------------------------------------- Weapons
@dataclass
class Weapon:
    key: str
    name: str
    emoji: str
    color: int
    lore: str
    part: str | None


# Release order
WEAPONS: dict[str, Weapon] = {w.key: w for w in [
    Weapon("thornfang", "Thornfang", "🌿", 0x55FF55,
           "Carved from the oldest bamboo of the jungle.\nIts bite carries the venom of a thousand vines.",
           "Ancient Thorn"),
    Weapon("tide_ruler", "Ruler of the Tides", "🌊", 0x55FFFF,
           "The Weapon of the Ruler of the Sea.", None),
    Weapon("infernal_reaver", "Infernal Reaver", "🔥", 0xFFAA00,
           "Forged in the heart of the Nether.\nWhatever it cleaves, it burns.", "Molten Heart"),
    Weapon("voidbreaker", "Voidbreaker", "🌀", 0xFF55FF,
           "A shard of the End, bound to a hammer.\nThe void answers every fall.", "Heart of the Void"),
    Weapon("aetherion", "Aetherion, the Last Dawn", "☀️", 0xFFFF55,
           "Forged from the light of every realm.\nThe strongest blade ever made.", "Shard of Dawn"),
]}

WEAPON_CHOICES = [app_commands.Choice(name=f"{w.emoji} {w.name}", value=w.key) for w in WEAPONS.values()]


# --------------------------------------------------------------------------- Helpers
def get_channel(bot: "RelicBot", key: str) -> discord.abc.GuildChannel | None:
    cid = bot.store.get("channels", {}).get(key)
    return bot.get_channel(cid) if cid else None


def get_role(bot: "RelicBot", guild: discord.Guild, key: str) -> discord.Role | None:
    rid = bot.store.get("roles", {}).get(key)
    return guild.get_role(rid) if rid else None


def staff_roles(bot: "RelicBot", guild: discord.Guild, include_eventleiter: bool = False) -> list[discord.Role]:
    keys = ["admin", "mod"] + (["eventleiter"] if include_eventleiter else [])
    return [r for k in keys if (r := get_role(bot, guild, k))]


def is_staff(bot: "RelicBot", member: discord.Member, include_eventleiter: bool = False) -> bool:
    if member.guild_permissions.administrator or member.guild_permissions.manage_guild:
        return True
    ids = {r.id for r in staff_roles(bot, member.guild, include_eventleiter)}
    return any(r.id in ids for r in member.roles)


def staff_only(include_eventleiter: bool = False):
    async def predicate(interaction: discord.Interaction) -> bool:
        if isinstance(interaction.user, discord.Member) and is_staff(interaction.client, interaction.user,
                                                                      include_eventleiter):
            return True
        raise app_commands.CheckFailure("This command is for staff only.")
    return app_commands.check(predicate)


def embed(title: str | None = None, description: str | None = None, color: int = BRAND) -> discord.Embed:
    e = discord.Embed(title=title, description=description, color=color)
    e.set_footer(text=SERVER_NAME)
    return e


async def ensure_panel(bot: "RelicBot", key: str, channel: discord.TextChannel, *,
                       content: str | None = None, embeds: list[discord.Embed],
                       view: discord.ui.View | None = None) -> discord.Message:
    """Posts a panel once; if it already exists it gets updated in place."""
    panels = bot.store.get("panels", {})
    ref = panels.get(key)
    if ref and ref[0] == channel.id:
        try:
            msg = await channel.fetch_message(ref[1])
            await msg.edit(content=content, embeds=embeds, view=view)
            return msg
        except discord.NotFound:
            pass
    msg = await channel.send(content=content, embeds=embeds, view=view)
    panels[key] = [channel.id, msg.id]
    bot.store.set("panels", panels)
    return msg


def mc_avatar(name: str) -> str:
    return f"https://mc-heads.net/avatar/{name}/64"


class _Mentions(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def fill(bot: "RelicBot", text: str, **extra: str) -> str:
    """Replaces {channel_key} with the channel mention, e.g. {rules} -> #📜・rules."""
    values = _Mentions({k: f"<#{cid}>" for k, cid in bot.store.get("channels", {}).items()})
    values.update(extra)
    return text.format_map(values)
