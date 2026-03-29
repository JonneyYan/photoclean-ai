#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Ensure the virtual environment exists
if [ ! -f ".venv/bin/python" ]; then
    echo "❌ Virtual environment not found. Run: bash setup.sh"
    exit 1
fi

PYTHON=".venv/bin/python"

# Raise the file descriptor limit (needed when scanning large Photos libraries)
ulimit -n 4096 2>/dev/null || true

# Start Ollama if it is not already running
if ! curl -s http://localhost:11434/api/tags &>/dev/null; then
    echo "🚀 Starting Ollama..."
    ollama serve &>/tmp/ollama.log &
    sleep 3
fi

# Run the main program
cd src
"$SCRIPT_DIR/$PYTHON" main.py --config ../config.yaml "$@"
