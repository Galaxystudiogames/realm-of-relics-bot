#!/usr/bin/env bash
# Realm of Relics bot – one-shot setup: asks for the token & settings, then starts the Docker container.
# Run again at any time to change settings; existing values are kept as defaults.
set -euo pipefail
cd "$(dirname "$0")"

if docker compose version >/dev/null 2>&1; then COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then COMPOSE="docker-compose"
else echo "Docker with the compose plugin is required: https://docs.docker.com/engine/install/" >&2; exit 1; fi

old_token=""
[ -f .env ] && old_token=$(grep -E '^DISCORD_TOKEN=' .env | cut -d= -f2- || true)
[ -f config.json ] || cp config.example.json config.json
cfg() { python3 -c "import json,sys;c=json.load(open('config.json',encoding='utf-8'));print(eval('c'+sys.argv[1]))" "$1" 2>/dev/null || true; }

ask() {  # ask <prompt> <default> [secret]
  local prompt=$1 def=$2 reply shown=$2
  [ "${3:-}" = secret ] && [ -n "$def" ] && shown="(keep current)"
  if [ "${3:-}" = secret ]; then read -rsp "$prompt${shown:+ [$shown]}: " reply; echo >&2
  else read -rp "$prompt${shown:+ [$shown]}: " reply; fi
  echo "${reply:-$def}"
}

echo "== Realm of Relics bot setup =="
token=$(ask "Discord bot token" "$old_token" secret)
[ -n "$token" ] || { echo "A bot token is required." >&2; exit 1; }
guild=$(ask "Discord server ID (right-click server → Copy Server ID)" "$(cfg "['guild_id']" | sed 's/^0$//')")
address=$(ask "Minecraft address shown to players" "$(cfg "['minecraft']['display_address']")")
host=$(ask "Address the bot uses to check if the server is online" "$(cfg "['minecraft']['host']" | sed -E 's/^(play.your-domain.com|127.0.0.1|localhost)$//')")
host=${host:-$address}
mc_port=$(ask "Minecraft port" "$(cfg "['minecraft']['port']")")
mods_differ=$(python3 -c "import json;a=json.load(open('config.json',encoding='utf-8'));b=json.load(open('config.example.json',encoding='utf-8'));print(int(any(k in a and a[k]!=b[k] for k in ('approved_mods','approved_mods_note'))))")
update_mods=n
if [ "$mods_differ" = 1 ]; then
  update_mods=$(ask "Your approved-mods list differs from the one in the repo. Replace it with the repo version? y/n" "n")
fi

umask 077
printf 'DISCORD_TOKEN=%s\n' "$token" > .env
umask 022

python3 - "$guild" "$address" "$host" "$mc_port" "$update_mods" <<'PY'
import json, sys
guild, address, host, port, update_mods = sys.argv[1:]
c = json.load(open("config.json", encoding="utf-8"))
c["guild_id"] = int(guild) if guild.strip().isdigit() else 0
c["minecraft"]["display_address"] = address
c["minecraft"]["host"] = host
c["minecraft"]["port"] = int(port or 25565)
c.pop("bridge", None)  # chat bridge was removed
# settings added in newer versions (e.g. approved_mods) are copied over from the template
template = json.load(open("config.example.json", encoding="utf-8"))
for key, value in template.items():
    c.setdefault(key, value)
if update_mods[:1].lower() in ("y", "j"):
    c["approved_mods"], c["approved_mods_note"] = template["approved_mods"], template["approved_mods_note"]
json.dump(c, open("config.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
PY

mkdir -p data
if [ "$(stat -c %u data)" != 1000 ]; then
  echo "The container runs as uid 1000 and needs to write to ./data."
  chown 1000:1000 data 2>/dev/null || sudo chown 1000:1000 data
fi

$COMPOSE up -d --build
echo
echo "✅ Bot is starting. Follow the logs with:  $COMPOSE logs -f"
echo "   Then run /setup in Discord and drag the bot role to the top of the role list."
