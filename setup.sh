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

# Refuse to continue with a broken config.json (otherwise every question would lose its current value)
if ! python3 - <<'PY'
import json, sys
try:
    json.load(open("config.json", encoding="utf-8"))
except json.JSONDecodeError as e:
    lines = open("config.json", encoding="utf-8").read().splitlines()
    print(f"\n❌ config.json is not valid JSON: {e.msg} (line {e.lineno}, column {e.colno})\n", file=sys.stderr)
    for n in range(max(1, e.lineno - 2), min(len(lines), e.lineno + 1) + 1):
        print(f"{'>>' if n == e.lineno else '  '} {n:3}: {lines[n - 1]}", file=sys.stderr)
    print("\nCommon causes: text without \"quotes\", typographic quotes (“ ” instead of \"), a missing comma\n"
          "at the end of the previous line, or a comma after the last item of a list.\n"
          "Fix it (e.g. nano config.json) and run ./setup.sh again. Nothing was changed.", file=sys.stderr)
    sys.exit(1)
PY
then exit 1; fi

# Rules live in rules.txt (plain text, one rule per line) – migrate them out of config.json once
if [ ! -f rules.txt ]; then
  python3 - <<'PY'
import json
c = json.load(open("config.json", encoding="utf-8"))
if c.get("rules"):
    head = [l for l in open("rules.example.txt", encoding="utf-8").read().splitlines() if l.startswith("#")]
    open("rules.txt", "w", encoding="utf-8").write("\n".join(head) + "\n\n" + "\n".join(c["rules"]) + "\n")
    print("Moved your rules from config.json to rules.txt.")
else:
    open("rules.txt", "w", encoding="utf-8").write(open("rules.example.txt", encoding="utf-8").read())
PY
fi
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
c.pop("rules", None)   # rules are in rules.txt now
# settings added in newer versions (e.g. approved_mods) are copied over from the template
template = json.load(open("config.example.json", encoding="utf-8"))
for key, value in template.items():
    if key != "rules":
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
