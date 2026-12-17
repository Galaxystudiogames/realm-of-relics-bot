# Realm of Relics – Discord Bot

This bot builds the SMP's Discord server and keeps it running. It handles rule verification, self roles, tickets, a live status of the Minecraft server, weapon events with automatic reminders, logs, and an optional chat bridge to Minecraft.

## 1. Discord Developer Portal (one-time)

1. https://discord.com/developers/applications → your application → **Bot**
   - Under *Privileged Gateway Intents*, enable **Server Members Intent** and **Message Content Intent**, then save.
2. Invite the bot to your (new, empty) server with Administrator permission:
   https://discord.com/oauth2/authorize?client_id=1582859669909667873&scope=bot+applications.commands&permissions=8
3. Discord → Settings → Advanced → enable **Developer Mode**. Right-click your server → *Copy Server ID*
   → put it in `config.json` as `guild_id`. With that, slash commands show up instantly.

## 2. Install on the server (Docker)

Requirements: Docker with the compose plugin, plus `git` and `python3` (used by the setup script).

```bash
git clone https://github.com/Galaxystudiogames/realm-of-relics-bot.git
cd realm-of-relics-bot
./setup.sh
```

`setup.sh` asks for the bot token, the Discord server ID, the Minecraft address and, if you want it, the chat bridge settings. It then writes `.env` and `config.json` and starts the container. You can run it again later to change something, and current values are kept as defaults.
The container restarts by itself after a crash or a reboot (`restart: unless-stopped`).

```bash
docker compose logs -f                      # live logs (should say "Logged in as …")
git pull && docker compose up -d --build    # update
docker compose restart                      # after editing config.json by hand
```

| File | Contents | In git? |
|---|---|---|
| `.env` | `DISCORD_TOKEN`, `RCON_PASSWORD` | ❌ never |
| `config.json` | server ID, Minecraft address, bridge, rules, welcome text | ❌ (template: `config.example.json`) |
| `data/state.json` | IDs of channels/roles/panels, scheduled events, winners, tickets | ❌ – back it up, don't delete |

After editing the rules or welcome text, run `/setup` again in Discord to refresh the panels.

## 3. In Discord

Run **`/setup`**. Then go to Server Settings → Roles and drag the bot's role to the **very top**.
`/setup` can be run as often as you like. It only adds what's missing and refreshes the panels.
`reset_permissions:True` restores all channel permissions, and `remove_default_channels:True` deletes Discord's `general` channels.

## What `/setup` creates

- **Roles:** Admin, Moderator, Event Host, Player
- **Info** *(visible to everyone)*: welcome, rules (button "Accept the rules" → role *Player*), approved-mods
- **Realm of Relics:** announcements, server-status (live embed), weapon-events (release plan, updates itself)
- **Community:** general, ingame-chat (bridge), media, suggestions, bug-reports, tickets
- **Voice:** General, Event, AFK
- **Staff** *(Admin/Mod only)*: staff-chat, logs, Staff voice, plus open ticket channels

Until people accept the rules, they only see the Info category. The bot doesn't ping roles, because players get notified in-game.

If you run `/setup` again after an update, it renames channels to match the current layout. Channels and roles that the bot created earlier and no longer uses are deleted.

Placeholders in `rules` / `welcome_text`: `{channel-name}` becomes a clickable channel link, e.g. `{approved-mods}`, `{bug-reports}`, `{tickets}`.
Edit `config.json` with a UTF-8 editor. Plain `-` is safer than `–`.

## Commands

| Command | Who | What |
|---|---|---|
| `/ip`, `/status`, `/event plan`, `/help` | everyone | address, online players, release plan |
| `/event announce weapon date` | Event Host+ | schedule a release (`2026-12-20 18:00`, in `timezone` from config). Reminders 1 h before and at the start, also in-game |
| `/event ritual weapon x y z dimension` | Event Host+ | post ritual coordinates in #weapon-events |
| `/event winner weapon player` | Event Host+ | announce the new wielder, plan updates |
| `/event cancel weapon` | Event Host+ | cancel a scheduled release |
| `/announce`, `/clear`, `/ticket close/add` | Mod+ | post in #announcements, moderation |
| `/whitelist player` | Mod+ | whitelist via RCON |
| `/mc command` | Admin | any console command (logged in #logs) |

## Chat bridge (optional)

The bridge needs no server mod. The bot tails `logs/latest.log` and sends messages into the game via RCON.
It therefore has to run on the **same machine as the Minecraft server**. The container uses host networking, so `127.0.0.1` points at that machine.

1. In `server.properties`:
   ```
   enable-rcon=true
   rcon.port=25575
   rcon.password=<a long password>
   ```
   Do **not** open port 25575 in your firewall or router.
2. Put the same password in `.env` as `RCON_PASSWORD`.
3. Run `./setup.sh` again and answer **y** for the chat bridge. Give the path to the server's `logs` **folder** and the RCON password.

Everything else works without the bridge. Only `/whitelist`, `/mc` and the in-game release broadcast need RCON.

## Bot avatar

`assets/avatar.png` (1024×1024 pixel art, 48×48 original in `assets/avatar-48px.png`). Upload it in the Developer Portal → Bot → Icon.

## Customizing

`ror/common.py` holds the roles, channel layout and weapon list (name, colour, lore, release order).
