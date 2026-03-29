#!/bin/bash
set -e

echo "╔══════════════════════════════════════╗"
echo "║     photoclean-ai  setup             ║"
echo "╚══════════════════════════════════════╝"

# ── Python dependencies ───────────────────────────────────────
echo ""
echo "📦 Installing Python dependencies..."
pip3 install -r requirements.txt

# ── Ollama ────────────────────────────────────────────────────
echo ""
echo "🤖 Checking Ollama..."
if ! command -v ollama &> /dev/null; then
    echo "  Ollama not found. Installing via Homebrew..."
    if ! command -v brew &> /dev/null; then
        echo "  ❌ Homebrew is required: https://brew.sh"
        exit 1
    fi
    brew install ollama
else
    echo "  ✅ Ollama installed: $(ollama --version 2>/dev/null || echo 'found')"
fi

# Start Ollama in the background
echo "  Starting Ollama service..."
ollama serve &> /tmp/ollama.log &
sleep 2

# Pull the vision model
echo "  Pulling llava:7b (~4.5 GB, this may take a while)..."
if ollama list 2>/dev/null | grep -q "llava"; then
    echo "  ✅ llava model already present, skipping download"
else
    ollama pull llava:7b
fi

# ── Photos access ─────────────────────────────────────────────
echo ""
echo "📷 Photos library access"
echo "  On first run macOS will prompt for permission."
echo "  Allow access in: System Settings → Privacy & Security → Photos"
echo ""
echo "✅ Setup complete! Start the cleaner with:"
echo ""
echo "   bash run.sh"
echo ""
