"""Realm of Relics – Discord bot. Start: python main.py"""
import json
import logging
import os
import sys
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from ror.storage import Store

BASE = Path(__file__).resolve().parent
EXTENSIONS = [
    "ror.cogs.setup",
    "ror.cogs.community",
    "ror.cogs.tickets",
    "ror.cogs.status",
    "ror.cogs.events",
    "ror.cogs.bridge",
    "ror.cogs.moderation",
]

log = logging.getLogger("ror")


class RelicBot(commands.Bot):
    def __init__(self, config: dict):
        intents = discord.Intents.default()
        intents.members = True          # welcome / logs  (enable in the Developer Portal!)
        intents.message_content = True  # chat bridge     (enable in the Developer Portal!)
        super().__init__(command_prefix=commands.when_mentioned, intents=intents,
                         allowed_mentions=discord.AllowedMentions(everyone=False, users=True, roles=True))
        self.config = config
        self.store = Store(BASE / "data" / "state.json")

    async def setup_hook(self) -> None:
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        self.tree.on_error = self.on_app_command_error
        guild_id = int(self.config.get("guild_id") or 0)
        if guild_id:
            guild = discord.Object(id=guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
        else:
            synced = await self.tree.sync()
        log.info("Synced %d slash commands", len(synced))

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s) – %d guild(s)", self.user, self.user.id, len(self.guilds))

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CheckFailure):
            msg = str(error) or "You don't have permission to do that."
        elif isinstance(error, app_commands.CommandInvokeError) and isinstance(error.original, discord.Forbidden):
            msg = "I'm missing Discord permissions for that. Is my bot role at the top of the role list?"
        else:
            log.exception("Error in /%s", interaction.command and interaction.command.qualified_name,
                          exc_info=error)
            msg = "Something went wrong. Details are in the bot log."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(f"⚠️ {msg}", ephemeral=True)
            else:
                await interaction.response.send_message(f"⚠️ {msg}", ephemeral=True)
        except discord.HTTPException:
            pass


def main() -> None:
    load_dotenv(BASE / ".env")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        sys.exit("DISCORD_TOKEN missing – set it in .env or the container environment.")
    config_path = BASE / "config.json"
    if not config_path.exists():
        sys.exit(f"{config_path} missing – copy config.example.json to config.json.")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    RelicBot(config).run(token, log_handler=None)


if __name__ == "__main__":
    main()
