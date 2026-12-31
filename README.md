# MixGo CE 格力空调遥控器

用 [Mixly](https://mixly.qq.com/)（米思齐）工程 + MixGo CE 板子遥控格力空调的完整方案：
红外协议实现、Mixly 工程文件生成器、以及一套能复现的验证脚本。

> 当前版本：**v3.0.0**（见 [`releases/v3.0.0/`](releases/v3.0.0/)）

## 快速开始

1. 打开 **Mixly 2.0 / 3.0**，板卡选择 **MixGo CE**；
2. 「打开」→ 选 `releases/v3.0.0/格力空调遥控器-YAP0F20-MixGoCE.mix`；
3. 连接板卡 → 「上传」（首次使用需要先「初始化固件」）；
4. 板载 16×8 点阵显示当前状态，按键即可遥控。

不想用 Mixly 的话，`releases/v3.0.0/gree_ac_main.py` 是等价的纯 Python 版，
改名为 `main.py` 用 ampy / Mixly 烧录即可。

## 按键

| 按键 | 功能 | 长按（≥1.2 秒） |
|---|---|---|
| **B1** | 开 / 关 | 红外自检（发一帧并用板载接收头回环，串口打印） |
| **B2** | 温度 +1（16~30 循环） | 切换协议（0→1→2→3→0…） |
| **A1** | 温度 −1（16~30 循环） | |
| **A2** | 模式：自动→制冷→除湿→送风→制热 | |
| **A3** | 风速：自动→1→2→3→4→5 | |
| **A4** | 上下扫风：关→自动→上→中→下 | 学习原遥控器（抓波形并自动识别协议） |

点阵：左两位 = 温度，第三位 = 模式字母（A 自动 / C 制冷 / D 除湿 / F 送风 / H 制热），
第四位 = 风速（自动显示 A），底行是电源 / 扫风 / 睡眠 / 灯光指示点，
**右下角小数字 = 当前协议号**。

串口 **115200** 查看日志：启动信息、每次按键、自检与学习结果都会打印。

## 支持的协议

| 协议号 | 名称 | 适用 | 帧结构 |
|---|---|---|---|
| 0 | YAP0F 16 字节 | YAP0F20 / YAP0F3 / YAP0F8 / YAP2F 等 | 帧头 9010/4505，位标 680，1=1530 / 0=510 |
| 1 | 格力 8 字节 YAW1F | 部分老机型 | 帧头 9000/4500，位标 620，1=1600 / 0=540 |
| 2 | 格力 8 字节 YBOFB | 部分老机型（同上，ModelA 位不同） | 同上 |
| 3 | **兼容模式（默认）** | 不确定机型时用 | 三套协议各发一遍，空调只认自己那套 |

协议的完整位域、时序、校验与出处见 [`docs/protocol-yap0f.md`](docs/protocol-yap0f.md)。

## 从源码构建 & 验证

```bash
git clone https://github.com/Aaron-Fong/mixgo-ce-gree-ac.git
cd mixgo-ce-gree-ac
bash ci/build-mix.sh
```

`ci/build-mix.sh` 会重新生成 `.mix`，并依次跑：

| 脚本 | 验什么 |
|---|---|
| `tools/test_engine2.py` | 逐脉冲对照 IRremoteESP8266 官方 `sendKelvinator()`/`sendGree()`（1200 组状态，0 差异）；与真机抓包逐字节比对；回环解码 |
| `tools/test_frames.py` | 照抄官方 `union` 结构体**另写一遍**帧编码再比对（防"自己和自己比"的自证陷阱）；RMT 参数与分段长度约束 |
| `tools/verify_mix2.py` | 端到端：解析 `.mix` → 模拟烧录 → 按键（含长按）→ 抓实际脉冲 → 回环解码 |
| `tools/check_mix.py` | `.mix` 结构 / XML 转义往返 / code 段可编译 / 内核无沙箱依赖 |

只用标准库，`python3` 直接跑，不需要装任何依赖。

## 仓库结构

```
.
├── README.md
├── LICENSE                     MIT
├── docs/
│   ├── protocol-yap0f.md       协议逆向笔记（时序/位域/校验/踩坑）
│   ├── mixgo-ce-ir.md          MixGo CE 硬件与 RMT 发红外要点
│   └── mix-format.md           .mix 工程文件格式
├── releases/
│   └── v3.0.0/                 已发布的可直接使用的产物
│       ├── 格力空调遥控器-YAP0F20-MixGoCE.mix
│       ├── gree_ac_main.py
│       └── 使用说明.md
├── tools/
│   ├── gree_engine.py          协议内核（唯一真源，板子上跑的就是它）
│   ├── make_mix.py             内核 → .mix 生成器
│   ├── test_engine2.py / test_frames.py / verify_mix2.py / check_mix.py
└── ci/
    ├── build-mix.sh            构建 + 验证脚本
    ├── release-notes/          各版本发布说明
    └── workflows/build.yml     GitHub Actions 工作流（副本）
```

## 版本策略

* **单仓多分支**：`main` 是最新稳定版本；旧版本用同名分支（如 `v3`）维护，
  两个分支的文件树保持完全一致。
* 每个版本在 `releases/<tag>/` 放可直接使用的产物，
  发布说明写在 `ci/release-notes/<tag>.md`。
* 协议内核只有一份（`tools/gree_engine.py`），`.mix` 由它生成——
  改协议只改内核，然后跑 `ci/build-mix.sh` 重新生成并验证。

## 已知限制

* **对码机型**：部分新机 / 一拖三机型必须先用原遥控器对码才接受红外指令，
  这时红外重放无效，需要用原遥控器对码，或改用专用温控器。
* YAP0F20 的「8 档风速」「凉感」「辅热」等新功能位在公开协议里没有定义，
  本工程按公开可查的 5 档风速 + 强风 / 灯光 / 睡眠 / 自吹风实现，个别按键可能无反应。
* 「自动扫风」的编码在两个协议族里不同（YAP0F = `b4=0`，格力 8 字节 = `b4=1`），
  分别按各自约定实现。
* 空调的「自动 / 除湿」模式主机固定 25℃，与原厂遥控器一致。

## 排错

1. **长按 B1 自检** —— 串口应出现"回环收到 N 个脉冲"。收不到 = 发射/接收通路问题
   （电池、IO39 发射管、IO38 接收头被遮挡），与协议无关。
2. **长按 A4 学习原遥控器** —— 把原遥控器对准接收头按任意键，串口会打印识别结果。
   识别成"YAP0F 16字节帧"说明协议 0 就对；识别成"格力 8字节帧"就切到协议 1/2；
   都不认识就把打印的脉冲序列发到 [Issues](https://github.com/Aaron-Fong/mixgo-ce-gree-ac/issues)。
3. **长按 B2 逐个协议试**。

更详细的说明见 [`releases/v3.0.0/使用说明.md`](releases/v3.0.0/使用说明.md)。

## License

[MIT](LICENSE) © 2026 Aaron-Fong
