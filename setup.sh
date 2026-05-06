#!/usr/bin/env bash
# setup.sh — install dependencies and register the habitica MCP server with
# Claude Code in one shot. Re-runnable: existing venvs and registrations are
# refreshed rather than duplicated.
#
# Usage:
#   ./setup.sh            # registers at user scope (available in any directory)
#   ./setup.sh local      # registers at local scope (this project only)
#   ./setup.sh --no-claude  # only install deps, skip registration
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
CONFIG_FILE="$SCRIPT_DIR/config.ini"
EXAMPLE_FILE="$SCRIPT_DIR/config.ini.example"

SCOPE="user"
SKIP_CLAUDE=0
for arg in "$@"; do
    case "$arg" in
        user|local|project) SCOPE="$arg" ;;
        --no-claude) SKIP_CLAUDE=1 ;;
        -h|--help)
            sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "Unknown argument: $arg" >&2
            exit 2
            ;;
    esac
done

echo "habitica-mcp setup"
echo "  directory: $SCRIPT_DIR"
echo "  scope:     $SCOPE"
echo

# 1. Verify Python 3 ------------------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 not found in PATH." >&2
    exit 1
fi
echo "[1/4] python3: $(python3 --version)"

# 2. Create or reuse venv -------------------------------------------------
if [[ -d "$VENV_DIR" ]]; then
    echo "[2/4] virtualenv exists, reusing: $VENV_DIR"
else
    echo "[2/4] creating virtualenv: $VENV_DIR"
    python3 -m venv "$VENV_DIR"
fi

# 3. Install dependencies -------------------------------------------------
echo "[3/4] installing dependencies"
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -r "$SCRIPT_DIR/requirements.txt"

# 4. Check config.ini -----------------------------------------------------
if [[ ! -f "$CONFIG_FILE" ]]; then
    echo
    echo "Warning: config.ini not found."
    if [[ -f "$EXAMPLE_FILE" ]]; then
        echo "  Copy config.ini.example to config.ini and fill in your Habitica"
        echo "  user_id and api_token (see README for where to find them):"
        echo "    cp $EXAMPLE_FILE $CONFIG_FILE"
    fi
    echo "  The server will refuse to start until config.ini is populated."
    echo
fi

# 5. Register with Claude Code -------------------------------------------
if [[ "$SKIP_CLAUDE" -eq 1 ]]; then
    echo "[4/4] --no-claude given, skipping registration."
    exit 0
fi

if ! command -v claude >/dev/null 2>&1; then
    echo "[4/4] 'claude' CLI not found, skipping registration."
    echo
    echo "To register manually once Claude Code is installed:"
    echo "  claude mcp add habitica --scope $SCOPE -- \\"
    echo "      \"$VENV_DIR/bin/python\" \"$SCRIPT_DIR/server.py\""
    exit 0
fi

echo "[4/4] registering MCP server with Claude Code (scope: $SCOPE)"
# Remove any prior registration at this scope so paths get refreshed if the
# project was moved. Failure is fine — it usually means there was nothing to
# remove.
claude mcp remove habitica --scope "$SCOPE" >/dev/null 2>&1 || true
claude mcp add habitica --scope "$SCOPE" -- \
    "$VENV_DIR/bin/python" "$SCRIPT_DIR/server.py"

echo
echo "Done. Restart Claude Code (or run /mcp inside it) to load the"
echo "habitica_* tools."
