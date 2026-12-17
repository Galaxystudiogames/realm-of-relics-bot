#!/usr/bin/env bash
# Realm of Relics bot – one-shot setup: asks for the token & settings, then starts the Docker container.
# Run again at any time to change settings; existing values are kept as defaults.
set -euo pipefail
cd "$(dirname "$0")"

if docker compose version >/dev/null 2>&1; then COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then COMPOSE="docker-compose"
else echo "Docker with the compose plugin is required: https://docs.docker.com/engine/install/" >&2; exit 1; fi

# ---- read existing values --------------------------------------------------------------------
old_token=""; old_rcon=""
if [ -f .env ]; then
  old_token=$(grep -E '^DISCORD_TOKEN=' .env | cut -d= -f2- || true)
  old_rcon=$(grep -E '^RCON_PASSWORD=' .env | cut -d= -f2- || true)
fi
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
mc_port=$(ask "Minecraft port on this machine" "$(cfg "['minecraft']['port']")")

bridge=$(ask "Enable chat bridge (bot must run on the Minecraft machine)? y/n" "$( [ "$(cfg "['bridge']['enabled']")" = True ] && echo y || echo n)")
logs_dir=""; rcon_pw="$old_rcon"; rcon_port=$(cfg "['bridge']['rcon_port']")
if [[ $bridge =~ ^[yYjJ] ]]; then
  logs_dir=$(ask "Path to the Minecraft server's logs folder" "$(grep -oE '^\s*- (.+):/minecraft/logs:ro' docker-compose.yml | sed -E 's/^\s*- (.+):\/minecraft.*/\1/' || true)")
  rcon_port=$(ask "RCON port (server.properties rcon.port)" "$rcon_port")
  rcon_pw=$(ask "RCON password (server.properties rcon.password)" "$old_rcon" secret)
fi

# ---- write .env / config.json / compose -----------------------------------------------------
umask 077
printf 'DISCORD_TOKEN=%s\nRCON_PASSWORD=%s\n' "$token" "$rcon_pw" > .env
umask 022

python3 - "$guild" "$address" "$mc_port" "$bridge" "$rcon_port" <<'EOF'
import json, sys
guild, address, port, bridge, rcon_port = sys.argv[1:]
c = json.load(open("config.json", encoding="utf-8"))
c["guild_id"] = int(guild) if guild.strip().isdigit() else 0
c["minecraft"]["display_address"] = address
c["minecraft"]["port"] = int(port or 25565)
c["bridge"]["enabled"] = bridge[:1].lower() in ("y", "j")
c["bridge"]["rcon_port"] = int(rcon_port or 25575)
json.dump(c, open("config.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
EOF

if [ -n "$logs_dir" ]; then
  python3 - "$logs_dir" <<'EOF'
import re, sys
p = "docker-compose.yml"; s = open(p).read()
s = re.sub(r"\n\s*#?\s*- \S+:/minecraft/logs:ro", "", s)
s = s.rstrip("\n") + f"\n      - {sys.argv[1]}:/minecraft/logs:ro\n"
open(p, "w").write(s)
EOF
  if ! grep -q '^enable-rcon=true' "$(dirname "$logs_dir")/server.properties" 2>/dev/null; then
    echo "⚠  Remember: set enable-rcon=true, rcon.port and rcon.password in server.properties and restart Minecraft."
  fi
fi

mkdir -p data
if [ "$(stat -c %u data)" != 1000 ]; then
  echo "The container runs as uid 1000 and needs to write to ./data."
  chown 1000:1000 data 2>/dev/null || sudo chown 1000:1000 data
fi

$COMPOSE up -d --build
echo
echo "✅ Bot is starting. Follow the logs with:  $COMPOSE logs -f"
echo "   Then run /setup in Discord and drag the bot role to the top of the role list."
