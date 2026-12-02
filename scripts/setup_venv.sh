#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV_DIR="$REPO_ROOT/.venv"
REQ_FILE="$REPO_ROOT/requirements.txt"

OS_NAME="$(uname -s)"
case "$OS_NAME" in
    Linux*)  PLATFORM="Linux" ;;
    Darwin*) PLATFORM="macOS" ;;
    *)       PLATFORM="$OS_NAME" ;;
esac

echo "Setting up Python virtual environment for $PLATFORM..."

PYTHON_BIN=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PYTHON_BIN="$(command -v "$candidate")"
        break
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "Error: Python 3 was not found in PATH." >&2
    if [ "$PLATFORM" = "macOS" ]; then
        echo "Install Python 3 via Homebrew: brew install python" >&2
    else
        echo "Install Python 3 using your package manager (e.g., sudo apt install python3 python3-venv)." >&2
    fi
    exit 1
fi

if ! "$PYTHON_BIN" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"; then
    echo "Error: Python 3.11+ is required. Found: $("$PYTHON_BIN" --version)" >&2
    exit 1
fi

if ! "$PYTHON_BIN" -c "import sqlite3" >/dev/null 2>&1; then
    echo "Error: Built-in sqlite3 module is missing from $PYTHON_BIN." >&2
    if [ "$PLATFORM" = "macOS" ]; then
        echo "Reinstall Python with SQLite support: brew install python sqlite" >&2
    else
        echo "Install SQLite library support for Python (e.g., sudo apt install libsqlite3-0)." >&2
    fi
    exit 1
fi

has_requirements() {
    [ -f "$REQ_FILE" ] && grep -Eq '^[[:space:]]*[^#[:space:]]' "$REQ_FILE"
}

if [ ! -d "$VENV_DIR" ]; then
    if ! "$PYTHON_BIN" -m venv "$VENV_DIR" >/dev/null 2>&1; then
        rm -rf "$VENV_DIR"
        if has_requirements; then
            echo "Error: Could not create virtual environment with pip (ensurepip unavailable)." >&2
            if [ "$PLATFORM" = "Linux" ]; then
                PY_MM="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
                echo "On Debian/Ubuntu, run: sudo apt update && sudo apt install -y python${PY_MM}-venv" >&2
            elif [ "$PLATFORM" = "macOS" ]; then
                echo "Reinstall Python via Homebrew: brew install python" >&2
            fi
            exit 1
        fi

        echo "Note: ensurepip is not installed; creating .venv without pip (no external PyPI dependencies are listed yet)."
        if [ "$PLATFORM" = "Linux" ]; then
            PY_MM="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
            echo "To enable pip later on Debian/Ubuntu, run: sudo apt install -y python${PY_MM}-venv"
        fi
        "$PYTHON_BIN" -m venv --without-pip "$VENV_DIR"
    fi
else
    echo "Existing .venv found at $VENV_DIR; reusing it."
fi

VENV_PYTHON="$VENV_DIR/bin/python"

if has_requirements; then
    if [ ! -x "$VENV_DIR/bin/pip" ] && ! "$VENV_PYTHON" -m pip --version >/dev/null 2>&1; then
        echo "Error: requirements.txt has packages, but pip is missing inside .venv." >&2
        echo "Remove .venv, install python3-venv/pip, and re-run this script." >&2
        exit 1
    fi
    echo "Installing dependencies from requirements.txt..."
    "$VENV_PYTHON" -m pip install --upgrade pip
    "$VENV_PYTHON" -m pip install -r "$REQ_FILE"
fi

echo "Verifying virtual environment and SQLite..."
"$VENV_PYTHON" -c "import sys, sqlite3; print(f'Python {sys.version.split()[0]} | SQLite {sqlite3.sqlite_version} ({sys.executable})')"

echo ""
echo "Setup complete! Activate the virtual environment with:"
echo "  source .venv/bin/activate"
