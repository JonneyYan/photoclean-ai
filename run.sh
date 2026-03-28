#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 确保 Ollama 在运行
if ! curl -s http://localhost:11434/api/tags &>/dev/null; then
    echo "🚀 启动 Ollama 服务..."
    ollama serve &>/tmp/ollama.log &
    sleep 3
fi

# 运行主程序
cd src
python3 main.py --config ../config.yaml "$@"
