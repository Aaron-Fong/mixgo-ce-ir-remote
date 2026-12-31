# 格力红外协议笔记（YAP0F 16 字节 / 格力 8 字节）

> 本文件是把协议逆向过程沉淀下来的地方，**新增机型或新协议时先读这里**。
> 所有结论都能在 `tools/` 下的验证脚本里复现。

## 0. 权威出处

| 来源 | 作用 |
|---|---|
| [IRremoteESP8266](https://github.com/crankyoldgit/IRremoteESP8266) `src/ir_Kelvinator.{h,cpp}` | YAP0F 16 字节帧的结构、时序常量、状态位域、校验 |
| 同上 `src/ir_Gree.{h,cpp}` | 格力 8 字节帧（`YAW1F` / `YBOFB` / `YX1FSF`） |
| 同上 `src/IRsend.h` / `IRsend.cpp` | `sendGeneric()` 的逐脉冲行为（页脚、间隔怎么发） |
| [ESPHome](https://github.com/esphome/esphome) `components/gree/` | 另一套 8 字节简化布局（YAA/YAC），**与上面那套不能混用** |
| 真机抓包（YAP0F3 遥控器） | 最终裁判：`71 0A 00 50 00 00 00 50 71 0A 00 70 00 00 30 80` |

IRremoteESP8266 的 `ir_Kelvinator.h` 头部注释里明确列了
`Brand: Gree, Model: YAPOF3 / YAP0F8 / YAP2F remote` —— **格力 YAP0F 家族走 Kelvinator 协议**。

## 1. 最大的坑：字节内是低位在前

> ⚠️ **数据字节低位在前 (LSB-first)**，不是常见的 MSB-first。

证据三件套：

1. `ir_Kelvinator.cpp` → `sendKelvinator()` 里数据块的 `MSBfirst` 参数是 **`false`**；
2. `ir_Gree.cpp` → `sendGree()` 同样是 **`false`**；
3. 真机抓包解出来的字节按低位在前才能对上。

**这个错误会让空调完全没有反应**，而且波形"看起来"完全正常（脉宽都对），极难靠肉眼看波形发现。
v1 就是栽在这里：当时比对用的"参考实现"是自己转写的，转写时把 `MSBfirst` 也抄成了 `true`，
于是脉冲级比对全绿、协议却是错的。
→ **教训见 [第 6 节](#6-自证陷阱)**。

页脚的 `0b010`（3 bit）同样低位在前。

## 2. 协议 A：YAP0F 16 字节（Kelvinator 系）

对应 YAP0F20 / YAP0F3 / YAP0F8 / YAP2F 等。

### 波形

```
帧头      高 9010us / 低 4505us          (85us tick: 106 / 53)
位标      高 680us
数据位    1 → 低 1530us / 0 → 低 510us   (18 / 6 ticks)
页脚      0b010 (3 bit, 低位在前) + 高 680us + 低 19975us   (235 ticks)
数据块尾  高 680us + 低 39950us         (2 × 235 ticks)
```

整帧顺序（与 `sendKelvinator()` 一致）：

```
命令块1  bytes 0~3   (低位在前)
页脚     0b010 + 680/19975
数据块1  bytes 4~7   + 680/39950
命令块2  帧头 + bytes 8~11 + 页脚      (bytes 8~10 = bytes 0~2 的重复)
数据块2  bytes 12~15 + 680/39950
```

一帧共 **282 个脉冲**。

### 16 字节位域

| 字节 | 内容 |
|---|---|
| 0 | Mode(3: 0自动/1制冷/2除湿/3送风/4制热) | Power(bit3) | BasicFan(2, =min(3,fan)) | SwingAuto(bit6) | Sleep(bit7) |
| 1 | 目标温度 = 摄氏度 − 16（低 4 bit） |
| 2 | Turbo 0x10 | Light 0x20 | IonFilter 0x40 | XFan 0x80 |
| 3 | 固定 0x50（命令块结束标志 B01） |
| 4 | SwingV(4: 上=2 / 中=4 / 下=6) | SwingH(0x10) |
| 5,6 | 定时（未用） |
| 7 | 第 1 组校验（高 4 位） |
| 8~10 | bytes 0~2 的重复 |
| 11 | 固定 0x70（B11） |
| 12 | SleepMode2(bit0) | Quiet(bit7) |
| 13 | 睡眠模式 3 相关 |
| 14 | 实际风速档位 Fan(3 bit, 高位, 0~7) |
| 15 | 第 2 组校验（高 4 位） |

### 自动扫风

```
b0 bit6 (SwingAuto) = 1, b4 (SwingV) = 0
```

注意这与 IRremoteESP8266 的 Kelvinator 约定（`SwingV=1`）不同，**以真机抓包为准**。
格力 8 字节协议的自动则是 `SwingV=0b0001`，两套协议要分开处理。

## 3. 协议 B：格力 8 字节（YAW1F / YBOFB / YX1FSF）

### 波形

```
帧头      高 9000us / 低 4500us
位标      高 620us
数据位    1 → 低 1600us / 0 → 低 540us
页脚      0b010 (3 bit, 低位在前) + 高 620us + 低 19980us
```

```
bytes 0~3 + 页脚 + 620/19980 + bytes 4~7 + 620/19980
```

### 8 字节位域

| 字节 | 内容 |
|---|---|
| 0 | Mode(3) | Power(bit3) | Fan(2, 0~3) | SwingAuto(bit6) | Sleep(bit7) |
| 1 | 温度 − 16 |
| 2 | Turbo 0x10 | Light 0x20 | **ModelA 0x40** | XFan 0x80 |
| 3 | 0x50 |
| 4 | SwingV(4: 自动=1 / 上=2 / 中=4 / 下=6) |
| 5 | 0x20 |
| 6 | 0x00 |
| 7 | 校验（高 4 位） |

**ModelA（byte2 bit6）** —— 官方 `setPower()`：

```c
_.ModelA = (on && _model == gree_ac_remote_model_t::YAW1F);
```

即：**只有 YAW1F 且开机时置 1**；YBOFB / YX1FSF 恒为 0。
所以本工程给了两个 8 字节变体（协议 1 / 协议 2）来覆盖不同机型。

## 4. 校验算法

两个协议共用同一套（Kelvinator 的 `calcBlockChecksum`）：

```
sum = 0x0A
    + bytes[0..3] 的低半字节
    + bytes[4..6] 的高半字节
checksum = sum & 0x0F       → 放进末字节的**高 4 位**
```

16 字节帧算两次：bytes 0~7 → byte7；bytes 8~15 → byte15。

真机抓包基线：`71 0A 00 50 00 00 00 50 71 0A 00 70 00 00 30 80`
（两处校验分别落在 0x50 / 0x80 的高半字节）。

## 5. 其它已知的官方行为

* 自动 / 除湿模式主机固定 25℃（`setMode()` 会强制 `setTemp(25)`）。
* 8 字节协议风速只有 0~3 档；16 字节协议 byte0 只有 2 bit，但 byte14 有 3 bit（0~7）。
* 8 字节协议 DRY 模式锁定风速为 1 档。

## 6. 自证陷阱

只和自己写的"参考实现"比对等于没验证。v1 的教训：转写官方代码时把 `MSBfirst` 抄成了 `true`，
于是**脉冲级比对全绿、协议却是错的**，而当时没有任何外部证据能戳破它。

正确的验证姿势（三方交叉）：

1. **字节级**：照抄官方 `union KelvinatorProtocol` / `union GreeProtocol` 的位域定义，
   **另写一遍**帧编码 → `tools/test_frames.py`
2. **脉冲级**：照抄官方 `sendGeneric()` 的逐脉冲行为 → `tools/test_engine2.py`
3. **真机抓包**：与实测帧逐字节比对 → `tools/test_engine2.py`

三者任一不过，就不要发布。
