"""Weapon events: scheduling releases, automatic reminders, rituals, winners and the release plan."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ror.common import WEAPON_CHOICES, WEAPONS, embed, ensure_panel, get_channel, get_role, mc_avatar, staff_only

if TYPE_CHECKING:
    from main import RelicBot

log = logging.getLogger("ror.events")
REMINDER_SECONDS = 3600

DIMENSIONS = [
    app_commands.Choice(name="🌍 Overworld", value="Overworld"),
    app_commands.Choice(name="🔥 Nether", value="Nether"),
    app_commands.Choice(name="🌀 End", value="End"),
]


def ts(t: int, style: str = "F") -> str:
    return f"<t:{t}:{style}>"


class Events(commands.Cog):
    event = app_commands.Group(name="event", description="Realm of Relics weapon events", guild_only=True)

    def __init__(self, bot: "RelicBot"):
        self.bot = bot
        self.tz = ZoneInfo(bot.config.get("timezone", "Europe/Berlin"))

    async def cog_load(self) -> None:
        self.scheduler.start()

    async def cog_unload(self) -> None:
        self.scheduler.cancel()

    # ------------------------------------------------------------------ data
    @property
    def scheduled(self) -> list[dict]:
        return self.bot.store.get("events", [])

    def save_scheduled(self, events: list[dict]) -> None:
        self.bot.store.set("events", events)

    @property
    def winners(self) -> dict:
        return self.bot.store.get("winners", {})

    def ping(self, guild: discord.Guild, key: str) -> str:
        role = get_role(self.bot, guild, key)
        return role.mention if role else ""

    # ------------------------------------------------------------------ plan panel
    def plan_embed(self) -> discord.Embed:
        e = embed("🗡️ Relic release plan",
                  "Everyone starts at the same time on release. Whoever completes the **ritual** first gets "
                  "the weapon – the coordinates are made public, so expect visitors.")
        upcoming = {ev["weapon"]: ev["ts"] for ev in self.scheduled}
        for i, w in enumerate(WEAPONS.values(), 1):
            if win := self.winners.get(w.key):
                state = f"👑 Wielded by **{win['player']}** (since {ts(win['ts'], 'D')})"
            elif w.key in upcoming:
                state = f"⏳ Release {ts(upcoming[w.key])} ({ts(upcoming[w.key], 'R')})"
            else:
                state = "🔒 No date yet"
            part = f"\nRequires: *{w.part}*" if w.part else ""
            e.add_field(name=f"{i}. {w.emoji} {w.name}", value=f"{state}{part}", inline=False)
        return e

    async def refresh_plan(self) -> None:
        if ch := get_channel(self.bot, "weapon_events"):
            try:
                await ensure_panel(self.bot, "plan", ch, embeds=[self.plan_embed()])
            except discord.HTTPException as e:
                log.warning("Could not update plan: %s", e)

    # ------------------------------------------------------------------ commands
    @event.command(name="plan", description="Shows the release plan of the legendary weapons.")
    async def plan(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=self.plan_embed(), ephemeral=True)

    @event.command(name="announce", description="Schedules a weapon release (with automatic reminders).")
    @app_commands.describe(weapon="Which weapon gets unlocked?",
                           date="Start in server time, e.g. 2026-12-20 18:00", note="Extra info (optional)")
    @app_commands.choices(weapon=WEAPON_CHOICES)
    @staff_only(include_eventleiter=True)
    async def announce(self, interaction: discord.Interaction, weapon: app_commands.Choice[str], date: str,
                       note: str | None = None):
        try:
            start = datetime.strptime(date.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=self.tz)
        except ValueError:
            return await interaction.response.send_message("Please use this date format: `2026-12-20 18:00`", ephemeral=True)
        start_ts = int(start.timestamp())
        if start_ts <= time.time():
            return await interaction.response.send_message("That date is in the past.", ephemeral=True)
        channel = get_channel(self.bot, "weapon_events")
        if channel is None:
            return await interaction.response.send_message("Channel missing – run /setup first.", ephemeral=True)

        w = WEAPONS[weapon.value]
        e = embed(f"{w.emoji} {w.name} awakens!", f"*{w.lore}*", color=w.color)
        e.add_field(name="🕒 Release", value=f"{ts(start_ts)}\n{ts(start_ts, 'R')}", inline=True)
        if w.part:
            e.add_field(name="🧩 Required part", value=w.part, inline=True)
        e.add_field(name="How it works", inline=False, value=(
            "The recipe unlocks at the start – everyone grinds at the same time. The **ritual** is unique "
            "and its coordinates are broadcast to everyone. Whoever finishes at the altar first wins."))
        if note:
            e.add_field(name="📝 Note", value=note, inline=False)
        msg = await channel.send(content=self.ping(interaction.guild, "event_ping"), embed=e)

        events = [ev for ev in self.scheduled if ev["weapon"] != w.key]
        events.append({"weapon": w.key, "ts": start_ts, "guild": interaction.guild.id, "message": msg.id,
                       "reminded": False})
        self.save_scheduled(events)
        await self.refresh_plan()
        await interaction.response.send_message(
            f"✅ {w.name} announced for {ts(start_ts)} – reminders follow 1 h before and at the start.",
            ephemeral=True)

    @event.command(name="cancel", description="Cancels a scheduled release.")
    @app_commands.choices(weapon=WEAPON_CHOICES)
    @staff_only(include_eventleiter=True)
    async def cancel(self, interaction: discord.Interaction, weapon: app_commands.Choice[str],
                     reason: str | None = None):
        events = self.scheduled
        remaining = [ev for ev in events if ev["weapon"] != weapon.value]
        if len(remaining) == len(events):
            return await interaction.response.send_message("Nothing is scheduled for this weapon.", ephemeral=True)
        self.save_scheduled(remaining)
        w = WEAPONS[weapon.value]
        if ch := get_channel(self.bot, "weapon_events"):
            await ch.send(content=self.ping(interaction.guild, "event_ping"),
                          embed=embed(f"❌ {w.name}: release postponed",
                                      reason or "A new date will follow.", color=0x95A5A6))
        await self.refresh_plan()
        await interaction.response.send_message("Cancelled.", ephemeral=True)

    @event.command(name="ritual", description="Posts the coordinates of a ritual.")
    @app_commands.describe(player="Who is performing the ritual? (Minecraft name, optional)")
    @app_commands.choices(weapon=WEAPON_CHOICES, dimension=DIMENSIONS)
    @staff_only(include_eventleiter=True)
    async def ritual(self, interaction: discord.Interaction, weapon: app_commands.Choice[str], x: int, y: int, z: int,
                     dimension: app_commands.Choice[str], player: str | None = None):
        channel = get_channel(self.bot, "rituals")
        if channel is None:
            return await interaction.response.send_message("Channel missing – run /setup first.", ephemeral=True)
        w = WEAPONS[weapon.value]
        who = f"**{player}** has" if player else "Someone has"
        e = embed(f"🔮 Ritual for {w.name} started!", f"{who} begun the ritual. Now or never!",
                  color=w.color)
        e.add_field(name="📍 Coordinates", value=f"```{x} {y} {z}```", inline=True)
        e.add_field(name="🌐 Dimension", value=dimension.value, inline=True)
        if player:
            e.set_thumbnail(url=mc_avatar(player))
        e.timestamp = discord.utils.utcnow()
        pings = " ".join(p for p in (self.ping(interaction.guild, "ritual_ping"),) if p)
        await channel.send(content=pings or None, embed=e)
        await interaction.response.send_message("✅ Ritual posted.", ephemeral=True)

    @event.command(name="winner", description="Announces who has claimed a relic.")
    @app_commands.describe(player="Minecraft name of the new wielder")
    @app_commands.choices(weapon=WEAPON_CHOICES)
    @staff_only(include_eventleiter=True)
    async def winner(self, interaction: discord.Interaction, weapon: app_commands.Choice[str], player: str):
        w = WEAPONS[weapon.value]
        winners = self.winners
        winners[w.key] = {"player": player, "ts": int(time.time())}
        self.bot.store.set("winners", winners)
        self.save_scheduled([ev for ev in self.scheduled if ev["weapon"] != w.key])
        e = embed(f"👑 {player} now wields {w.name}!",
                  f"The ritual is complete. {w.emoji} **{w.name}** has found its wielder.\n\n"
                  f"*Anyone who wants to claim the relic now knows their target.*", color=w.color)
        e.set_thumbnail(url=mc_avatar(player))
        if ch := get_channel(self.bot, "weapon_events"):
            await ch.send(content=self.ping(interaction.guild, "event_ping"), embed=e)
        await self.refresh_plan()
        await interaction.response.send_message("✅ Announced.", ephemeral=True)

    # ------------------------------------------------------------------ reminders
    @tasks.loop(seconds=30)
    async def scheduler(self):
        now = time.time()
        events = self.scheduled
        changed = False
        for ev in list(events):
            guild = self.bot.get_guild(ev["guild"])
            channel = get_channel(self.bot, "weapon_events")
            if guild is None or channel is None:
                continue
            w = WEAPONS[ev["weapon"]]
            if not ev["reminded"] and now >= ev["ts"] - REMINDER_SECONDS and now < ev["ts"]:
                await channel.send(content=self.ping(guild, "event_ping"),
                                   embed=embed(f"⏰ {w.name} – 1 hour to go!",
                                               f"Release {ts(ev['ts'], 'R')}. Check your gear, coordinate "
                                               f"with your team, pack supplies.", color=w.color))
                ev["reminded"] = True
                changed = True
            if now >= ev["ts"]:
                await channel.send(content=self.ping(guild, "event_ping"),
                                   embed=embed(f"{w.emoji} {w.name} is unlocked NOW!",
                                               "The race is on. Good luck – and watch your back.",
                                               color=w.color))
                if bridge := self.bot.get_cog("Bridge"):
                    await bridge.broadcast_ingame(f"{w.name} is now unlocked! The race begins.",
                                                  color="gold")
                events.remove(ev)
                changed = True
        if changed:
            self.save_scheduled(events)
            await self.refresh_plan()

    @scheduler.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    @scheduler.error
    async def _scheduler_error(self, error: BaseException):
        log.exception("Error in event scheduler", exc_info=error)
        self.scheduler.restart()


async def setup(bot: "RelicBot") -> None:
    await bot.add_cog(Events(bot))
