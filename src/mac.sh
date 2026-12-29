# iDLP on macOS. Runs inside the shortcut's "Run Shell Script" action.
# stdin: one job as base64 JSON. stdout: one result as base64 JSON.
set -u
D="${IDLP_HOME:-$HOME/Library/Application Support/iDLP}"
ID="$(date +%s)-$$"
mkdir -p "$D"
cat > "$D/job-$ID.b64"
base64 -d <<'ENGINE' | gzip -dc > "$D/.idlp-$ID.py" && mv -f "$D/.idlp-$ID.py" "$D/idlp.py"
@@ENGINE@@
ENGINE
cat > "$D/run-$ID.command" <<'RUNNER'
#!/bin/zsh
cd "${0:h}"
export IDLP_HOME="$PWD"
ID="${${0:t}#run-}"; ID="${ID%.command}"
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
echo $$ > "pid-$ID"
good() { "$1" -c 'import sys, ssl, ctypes; sys.exit(sys.version_info < (3, 11))' 2>/dev/null }
py=""
for v in 3.14 3.13 3.12 3.11 3; do
  p="$(command -v python$v)" || continue
  # Apple's stub is too old, and running it can pop up an installer.
  [ "$p" = /usr/bin/python3 ] && continue
  good "$p" && { py="$p"; break }
done
if [ -z "$py" ]; then
  export UV_PYTHON_INSTALL_DIR="$PWD/python" UV_CACHE_DIR="$PWD/uv-cache"
  if [ ! -x uv/uv ]; then
    echo "  Setting up Python, this happens once"
    curl -LsSf https://astral.sh/uv/install.sh | UV_UNMANAGED_INSTALL="$PWD/uv" sh >/dev/null 2>&1
  fi
  [ -x uv/uv ] && uv/uv python install --quiet 3.13 && py="$(uv/uv python find --managed-python 3.13)"
fi
if [ -n "$py" ]; then
  "$py" idlp.py run "$ID"
  "$py" idlp.py finish "$ID"
else
  echo "  Python could not be installed. Check your connection and try again."
fi
rm -f "pid-$ID" "$0"
RUNNER
chmod +x "$D/run-$ID.command"
if [ "@@TERMINAL@@" = off ] || ! open -a Terminal "$D/run-$ID.command"; then
  "$D/run-$ID.command" >/dev/null 2>&1
else
  # Wait for the window. Closing it ends the wait too.
  n=0
  while [ ! -e "$D/pid-$ID" ] && [ -e "$D/run-$ID.command" ] && [ $n -lt 60 ]; do sleep 0.5; n=$((n + 1)); done
  while [ -e "$D/pid-$ID" ] && kill -0 "$(cat "$D/pid-$ID")" 2>/dev/null; do sleep 0.3; done
fi
[ -f "$D/result-$ID.b64" ] && cat "$D/result-$ID.b64"
rm -f "$D/job-$ID.b64" "$D/result-$ID.b64" "$D/run-$ID.command" "$D/pid-$ID"
exit 0
