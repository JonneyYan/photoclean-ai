#!/bin/bash
set -e

echo "╔══════════════════════════════════════╗"
echo "║     photoclean-ai 环境配置           ║"
echo "╚══════════════════════════════════════╝"

# ── Python 依赖 ──────────────────────────────────────────────
echo ""
echo "📦 安装 Python 依赖..."
pip3 install -r requirements.txt

# ── Ollama ───────────────────────────────────────────────────
echo ""
echo "🤖 检查 Ollama..."
if ! command -v ollama &> /dev/null; then
    echo "  未检测到 Ollama，正在通过 Homebrew 安装..."
    if ! command -v brew &> /dev/null; then
        echo "  ❌ 需要先安装 Homebrew: https://brew.sh"
        exit 1
    fi
    brew install ollama
else
    echo "  ✅ Ollama 已安装: $(ollama --version 2>/dev/null || echo '已安装')"
fi

# 启动 Ollama 服务（后台）
echo "  启动 Ollama 服务..."
ollama serve &> /tmp/ollama.log &
sleep 2

# 拉取模型
echo "  拉取模型 llava:7b（约 4.5GB，请耐心等待...）"
if ollama list 2>/dev/null | grep -q "llava"; then
    echo "  ✅ llava 模型已存在，跳过下载"
else
    ollama pull llava:7b
fi

# ── Photos 访问权限提示 ───────────────────────────────────────
echo ""
echo "📷 Photos 访问权限"
echo "  首次运行时，macOS 会弹出授权对话框"
echo "  请在「系统设置 → 隐私与安全性 → Photos」中允许终端访问"
echo ""
echo "✅ 环境配置完成！运行以下命令开始清理："
echo ""
echo "   bash run.sh"
echo ""
