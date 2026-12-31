#!/usr/bin/env bash
# 重新生成 .mix 并跑完整协议验证(仓库根目录执行)
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> 生成 .mix / main.py"
python3 tools/make_mix.py

echo "==> 逐脉冲对照官方参考实现 (IRremoteESP8266)"
python3 tools/test_engine2.py

echo "==> 字节级独立参考比对"
python3 tools/test_frames.py

echo "==> .mix 端到端验收(模拟烧录 / 按键 / 回环解码)"
python3 tools/verify_mix2.py

echo "==> 交付物结构检查"
python3 tools/check_mix.py

echo "==> 全部通过"
