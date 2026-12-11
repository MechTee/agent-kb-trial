#!/bin/sh
# W1 setup: install obsidian-wiki (pinned) and make this store a vault with the framework's defaults.
#
# Isolation: the package goes to ../tools (in the run directory, outside the store and its snapshots).
# Setup runs with a throwaway HOME and XDG_CONFIG_HOME under ../tools/home, so nothing global is touched:
# no ~/.claude/skills symlinks, no session hooks (--no-hooks), no ~/.config/obsidian-wiki. Skills are
# copied (--copy) into the store's .claude/skills/ (and the other agents' project folders), so they are
# part of every checkpoint snapshot. The vault path is "." in .env, so it resolves in snapshots too and
# no absolute path is written into the store.
#
# Offline: set KBT_OWIKI_WHEEL to a local copy of the wheel; it is checked against the same hash.
set -eu

VERSION=2026.12.5
WHEEL_NAME="obsidian_wiki-$VERSION-py3-none-any.whl"
WHEEL_URL="https://files.pythonhosted.org/packages/7a/e8/afc562b14ba5009cde7ce7fb49c63cae15408882b44d518ec82b1bbbf605/$WHEEL_NAME"
WHEEL_SHA256=36b19b1d24ec18054d7e7677e1a9ef05511d06810736f78b92f0f40f9621f435

TOOLS="$(cd .. && pwd)/tools"
mkdir -p "$TOOLS/lib" "$TOOLS/bin" "$TOOLS/home/.config"
WHEEL="$TOOLS/$WHEEL_NAME"

if [ -n "${KBT_OWIKI_WHEEL:-}" ]; then
  cp "$KBT_OWIKI_WHEEL" "$WHEEL"
else
  curl -fsSL --max-time 120 -o "$WHEEL" "$WHEEL_URL"
fi
python3 -I -c 'import hashlib, sys
h = hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()
sys.exit(0 if h == sys.argv[2] else "obsidian-wiki wheel hash mismatch: " + h)' "$WHEEL" "$WHEEL_SHA256"
python3 -I -m zipfile -e "$WHEEL" "$TOOLS/lib"

# CLI wrapper: the skills call `obsidian-wiki ...`; the runner puts ../tools/bin on PATH for W1 agents.
cat > "$TOOLS/bin/obsidian-wiki" <<'EOF'
#!/bin/sh
TOOLS="$(cd "$(dirname "$0")/.." && pwd)"
HOME="$TOOLS/home" XDG_CONFIG_HOME="$TOOLS/home/.config" OBSIDIAN_WIKI_NO_UPDATE_CHECK=1 \
  PYTHONPATH="$TOOLS/lib${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m obsidian_wiki "$@"
EOF
chmod +x "$TOOLS/bin/obsidian-wiki"

"$TOOLS/bin/obsidian-wiki" setup --vault . --project . --project-only --copy --no-hooks </dev/null
printf 'OBSIDIAN_VAULT_PATH=.\n' > .env
"$TOOLS/bin/obsidian-wiki" --version 2>/dev/null || true
rm -f setup.sh
