# MixGo CE 发红外 / 收红外的硬件与固件要点

> 这些结论来自 MixGo CE 固件（Mixly 自编译的 MicroPython v1.23，ESP32-S2）源码与
> ESP-IDF v4.4 驱动源码，改动 RMT 相关代码前请先读这份。

## 引脚

| 功能 | 引脚 | 说明 |
|---|---|---|
| 红外发射 | **IO39** | 与"红外接近传感器"共用，Mixly 官方红外示例也用 39 发 |
| 红外接收 | **IO38** | 板载接收头（正面的小眼睛），可用来做自检回环 / 学习原遥控器 |

按键：`A1=IO14 A2=IO21 A3=IO36 A4=IO37 B1=IO0 B2=IO35`。
点阵：`onboard_matrix`（16×8，I2C scl=41/sda=42）。
LED：`onboard_led`（IO33/34），RGB：`onboard_rgb`（IO8）。

## 固件里的模块名是 `mixgo_ce`，不是 `mixgo`

Mixly 主线的「板载按键」积木生成的是 `import mixgo` + `mixgo.B1key.was_pressed()`，
在 MixGo CE 上会 **ImportError**（固件里没有 `mixgo.py`）。
稳妥做法：在自定义代码块里 `from mixgo_ce import B1key, ...` 自己读键。

## RMT 发红外的正确姿势

```python
from esp32 import RMT
from machine import Pin

_rmt = RMT(0, pin=Pin(39), clock_div=80,
           tx_carrier=(38000, 40, 1))
_rmt.write_pulses(durations, levels)
```

| 参数 | 含义 | 注意 |
|---|---|---|
| `clock_div=80` | 80MHz / 80 = **1µs 分辨率** | 单脉冲上限 32767µs（15 bit） |
| `tx_carrier=(freq, duty%, level)` | 载波 | 第三参 **必须是 1**，见下 |
| `write_pulses(durations, levels)` | 三种模式 | 只给 durations = 电平自动翻转（Mode 1）；同时给两者 = 显式电平（Mode 3） |

### 载波极性：第三参传 1

ESP-IDF v4.4 `components/hal/include/hal/rmt_types.h`：

```c
typedef enum {
    RMT_CARRIER_LEVEL_LOW,  /*!< RMT carrier wave is modulated for low Level output */
    RMT_CARRIER_LEVEL_HIGH, /*!< RMT carrier wave is modulated for high Level output */
    RMT_CARRIER_LEVEL_MAX
} rmt_carrier_level_t;
```

→ `carrier_level = 1` 才是把 38kHz 载波加在**高电平（mark）**上，这才是红外要的。

> ⚠️ `rmt.h` 里 `rmt_set_tx_carrier()` 的注释写着 "1'b1: transmit on low output level"，
> 与上面的枚举**相反**，那是官方文档笔误，别被它带偏。

交叉印证：Mixly 官方固件里的 `irremote.py`：

```python
class IR_TX:
    def __init__(self, pin, cfreq=38000, power=60):
        self._rmt = RMT(0, pin=Pin(pin), clock_div=80,
                        tx_carrier=(cfreq, round(power * 0.75), 1))
```

而且它只传 `write_pulses(durations)`（**首段即 mark**，电平自动翻转），
说明官方实现的约定与上面一致。

载波占空比建议 30~45%（Mixly 默认 `power=100` → duty 75%，偏高，会让接收端更难解调）。

## 写入长度限制

* 通道只有 **1 个 mem block = 64 个 item**（每 item 装 2 个脉冲 = 128 脉冲）。
* 超过 64 item 时，IDF v4.4 的 `rmt_write_items()` 会走 TX 中断续传路径（可用、无时序断裂）。
* 但更稳妥的做法是**在协议的长间隔处**把帧切成 ≤64 item 的多段分别 `write_pulses()`。
  ⚠️ 切点不能落在位中间——否则会把 510/1530µs 的空隙拉长，接收端可能解错。
  本工程的切法：YAP0F16 切 4 段、Gree8 切 2 段，切点都在 20ms / 40ms 长间隔处。
* 连续两次 `write_pulses()` 之间 IDF 的信号量会串行化，不用自己 sleep。

## 接收 / 自检

固件里的 `irremote.py` 也可以收（`NEC_RX(38, ...)`），但它是 NEC 专用，解不了空调协议。
本工程直接用 `Pin.irq` 抓边沿记录 (宽度, 电平)，自己写状态机解协议，好处是能适配任意协议。

## 参考

* Mixly 官方 IR 示例（已知可用）：`boards/default_src/micropython_esp32s2/` 下的
  `23-1-红外遥控-数据收发.mix`、`23-2-红外遥控-遥控点灯.mix`
* Mixly 官方固件库：`boards/default_src/micropython_esp32s2/origin/build/lib/mixgo_ce.py`
