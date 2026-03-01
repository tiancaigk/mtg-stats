#!/bin/bash
# 🚗 车车的万智牌统计系统启动脚本

cd "$(dirname "$0")"

echo "🚗 车车的万智牌玩家统计系统"
echo "================================"

# 检查 Python
if ! command -v python3 &> /dev/null; then
    echo "❌ 未找到 Python3，请先安装 Python"
    exit 1
fi

# 安装依赖
echo "📦 检查依赖..."
pip3 install -r requirements.txt -q

# 启动
echo ""
python3 app.py
