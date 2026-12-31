# -*- coding: utf-8 -*-
# ============================================================
#  格力空调红外遥控  ——  MixGo CE (ESP32-S2 / MicroPython)
#  多协议兼容版 v3
#
#  ★ 关键: 格力/开利系协议的数据字节是【低位在前】(LSB-first)!
#    官方库 IRremoteESP8266 的 sendKelvinator()/sendGree() 中 MSBfirst=false,
#    真机抓包(YAP0F3)也证实是低位在前。
#    v1 误按"高位在前"发送, 空调收到逐字节位序颠倒的乱码 -> 完全无反应。
#
#  支持两套格力协议(可在串口里切换):
#    协议0  YAP0F 16字节(Kelvinator 系) : YAP0F20 / YAP0F3 / YAP0F8 / YAP2F
#           帧头 9010/4505, 位标 680, 1=1530 / 0=510,
#           页脚 0b010 + 19975us, 块间 39950us, 两组 8 字节
#    协议1  格力 8字节 YAW1F             : 帧头 9000/4500, 位标 620,
#           1=1600 / 0=540, 页脚 0b010 + 19980us, 开机时 b2 的 ModelA 位置 1
#    协议2  格力 8字节 YBOFB             : 同上, 但 ModelA 位恒为 0
#    协议3  兼容模式: 三套协议全部发一遍(默认)
#
#  按键: B1 开关 | B2 温度+ | A1 温度- | A2 模式 | A3 风速 | A4 扫风
#  长按: B1 红外自检 | B2 切换协议 | A4 学习原遥控器(抓波形并识别)
# ============================================================

import time
from array import array
from esp32 import RMT
from machine import Pin
from mixgo_ce import onboard_matrix, B1key, B2key, A1key, A2key, A3key, A4key

# ---------------- 硬件 ----------------
IR_PIN = 39            # 红外发射管 (IO39)
IR_RX_PIN = 38         # 红外接收头 (IO38)
CARRIER_HZ = 38000
CARRIER_DUTY = 40      # 载波占空比 %
CLOCK_DIV = 80         # 80MHz/80 = 1us 精度
SEND_TIMES = 2         # 每条指令连发遍数

# ---------------- 协议0: YAP0F 16 字节 ----------------
Y_HDR_MARK, Y_HDR_SPACE = 9010, 4505
Y_BIT_MARK, Y_ONE_SPACE, Y_ZERO_SPACE = 680, 1530, 510
Y_GAP = 19975

# ---------------- 协议1/2: 格力 8 字节 ----------------
G_HDR_MARK, G_HDR_SPACE = 9000, 4500
G_BIT_MARK, G_ONE_SPACE, G_ZERO_SPACE = 620, 1600, 540
G_GAP = 19980

# ---------------- 取值含义 ----------------
# 模式 mode   : 0=自动 1=制冷 2=除湿 3=送风 4=制热
# 风速 fan    : 0=自动 1..5(8字节协议只支持到 3)
# 上下扫风    : 0=关 1=自动 2=上 3=中 4=下
MODE_NAME = ('自动', '制冷', '除湿', '送风', '制热')
FAN_NAME = ('自动', '一档', '二档', '三档', '四档', '五档')
SWING_NAME = ('关闭', '自动', '向上', '中间', '向下')
PROTO_NAME = ('YAP0F-16字节', '格力8字节-YAW1F', '格力8字节-YBOFB', '兼容(全发)')

# 运行时状态
STATE = {'power': 0, 'mode': 1, 'temp': 26, 'fan': 0, 'swing': 1,
         'light': 1, 'sleep': 0, 'turbo': 0, 'xfan': 0, 'proto': 3}

# ============================================================
#  1. 编码: 状态 -> 字节帧
# ============================================================
def _block_sum(block):
    """页校验: 0x0A + 前4字节低半字节 + 4~6字节高半字节, mod 16"""
    s = 10
    for i in range(4):
        s += block[i] & 0x0F
    for i in range(4, 7):
        s += block[i] >> 4
    return s & 0x0F


def _common(mode, temp, fan, swing, sleep, light, turbo, xfan):
    """两种协议共用的字段计算"""
    mode = mode & 0x07
    if mode in (0, 2):            # 自动 / 除湿 主机固定 25 度
        temp = 25
    temp = max(16, min(30, temp))
    fan = max(0, min(5, fan))
    if swing == 1:
        swing_v, swing_auto = 0, 1   # 真机 YAP0F 抓包: 自动扫风时 b4=0x00
    elif swing == 2:
        swing_v, swing_auto = 2, 0
    elif swing == 3:
        swing_v, swing_auto = 4, 0
    elif swing == 4:
        swing_v, swing_auto = 6, 0
    else:
        swing_v, swing_auto = 0, 0
    return mode, temp, fan, swing_v, swing_auto, sleep, light, turbo, xfan


def gree_frame16(power=None, mode=None, temp=None, fan=None, swing=None,
                 light=None, turbo=None, xfan=None, sleep=None):
    """YAP0F 16 字节帧(与真机 YAP0F3 抓包逐字节一致)"""
    st = STATE
    power = st['power'] if power is None else power
    mode = st['mode'] if mode is None else mode
    temp = st['temp'] if temp is None else temp
    fan = st['fan'] if fan is None else fan
    swing = st['swing'] if swing is None else swing
    light = st['light'] if light is None else light
    turbo = st['turbo'] if turbo is None else turbo
    xfan = st['xfan'] if xfan is None else xfan
    sleep = st['sleep'] if sleep is None else sleep
    mode, temp, fan, swing_v, swing_auto, sleep, light, turbo, xfan = _common(
        mode, temp, fan, swing, sleep, light, turbo, xfan)

    b = bytearray(16)
    b[0] = ((mode & 0x07) | (0x08 if power else 0x00) |
            ((min(fan, 3) & 0x03) << 4) | (0x40 if swing_auto else 0x00) |
            (0x80 if sleep else 0x00))
    b[1] = (temp - 16) & 0x0F
    b[2] = ((0x10 if turbo else 0) | (0x20 if light else 0) |
            (0x40 if False else 0) | (0x80 if xfan else 0))
    b[3] = 0x50
    b[4] = (swing_v & 0x0F) | (0x10 if False else 0)
    b[5] = 0x00
    b[6] = 0x00
    b[7] = _block_sum(b) << 4
    b[8] = b[0]
    b[9] = b[1]
    b[10] = b[2]
    b[11] = 0x70
    b[12] = 0x00
    b[13] = 0x00
    b[14] = (fan & 0x07) << 4
    b[15] = _block_sum(b[8:]) << 4
    return b


def gree_frame8(power=None, mode=None, temp=None, fan=None, swing=None,
                light=None, turbo=None, xfan=None, sleep=None, model_a=True):
    """格力 8 字节帧(YAW1F / YBOFB)"""
    st = STATE
    power = st['power'] if power is None else power
    mode = st['mode'] if mode is None else mode
    temp = st['temp'] if temp is None else temp
    fan = st['fan'] if fan is None else fan
    swing = st['swing'] if swing is None else swing
    light = st['light'] if light is None else light
    turbo = st['turbo'] if turbo is None else turbo
    xfan = st['xfan'] if xfan is None else xfan
    sleep = st['sleep'] if sleep is None else sleep
    mode, temp, fan, swing_v, swing_auto, sleep, light, turbo, xfan = _common(
        mode, temp, fan, swing, sleep, light, turbo, xfan)
    fan = min(fan, 3)             # 8 字节协议只有 0~3 档
    if swing_auto:
        swing_v = 1               # 格力8字节: 自动扫风 = SwingV 0b0001 (官方约定)

    b = bytearray(8)
    b[0] = ((mode & 0x07) | (0x08 if power else 0x00) |
            ((fan & 0x03) << 4) | (0x40 if swing_auto else 0x00) |
            (0x80 if sleep else 0x00))
    b[1] = (temp - 16) & 0x0F
    b[2] = ((0x10 if turbo else 0) | (0x20 if light else 0) |
            (0x40 if (model_a and power) else 0) | (0x80 if xfan else 0))
    b[3] = 0x50
    b[4] = (swing_v & 0x0F)
    b[5] = 0x20
    b[6] = 0x00
    b[7] = _block_sum(b) << 4
    return b


# ============================================================
#  2. 编码: 字节帧 -> 红外脉冲
# ============================================================
def _put_bits(pulses, value, nbits, mark, one_space, zero_space, msb_first=True):
    for i in range(nbits):
        if msb_first:
            bit = (value >> (nbits - 1 - i)) & 1
        else:
            bit = (value >> i) & 1
        pulses.append((mark, 1))
        pulses.append((one_space if bit else zero_space, 0))


def gree_pulses16(frame):
    """YAP0F 16 字节帧 -> 4 段脉冲"""
    def cmd_block(pulses, data):
        pulses.append((Y_HDR_MARK, 1))
        pulses.append((Y_HDR_SPACE, 0))
        for byte in data:
            _put_bits(pulses, byte, 8, Y_BIT_MARK, Y_ONE_SPACE, Y_ZERO_SPACE, False)
        _put_bits(pulses, 0b010, 3, Y_BIT_MARK, Y_ONE_SPACE, Y_ZERO_SPACE, False)
        pulses.append((Y_BIT_MARK, 1))
        pulses.append((Y_GAP, 0))

    def data_block(pulses, data):
        for byte in data:
            _put_bits(pulses, byte, 8, Y_BIT_MARK, Y_ONE_SPACE, Y_ZERO_SPACE, False)
        pulses.append((Y_BIT_MARK, 1))
        pulses.append((Y_GAP, 0))      # 39950us 超过单脉冲上限, 拆两段
        pulses.append((Y_GAP, 0))

    chunks = []
    for part in ((0, 4, cmd_block), (4, 8, data_block),
                 (8, 12, cmd_block), (12, 16, data_block)):
        p = []
        part[2](p, frame[part[0]:part[1]])
        chunks.append(p)
    return [([d for d, l in c], [l for d, l in c]) for c in chunks]


def gree_pulses8(frame):
    """格力 8 字节帧 -> 2 段脉冲(在 20ms 间隔处切开, 每段 <= 64 个 RMT item)"""
    def cmd_block(pulses, data):
        pulses.append((G_HDR_MARK, 1))
        pulses.append((G_HDR_SPACE, 0))
        for byte in data:
            _put_bits(pulses, byte, 8, G_BIT_MARK, G_ONE_SPACE, G_ZERO_SPACE, False)
        _put_bits(pulses, 0b010, 3, G_BIT_MARK, G_ONE_SPACE, G_ZERO_SPACE, False)
        pulses.append((G_BIT_MARK, 1))
        pulses.append((G_GAP, 0))

    def data_block(pulses, data):
        for byte in data:
            _put_bits(pulses, byte, 8, G_BIT_MARK, G_ONE_SPACE, G_ZERO_SPACE, False)
        pulses.append((G_BIT_MARK, 1))
        pulses.append((G_GAP, 0))

    chunks = []
    for part in ((0, 4, cmd_block), (4, 8, data_block)):
        p = []
        part[2](p, frame[part[0]:part[1]])
        chunks.append(p)
    return [([d for d, l in c], [l for d, l in c]) for c in chunks]


# ============================================================
#  3. 发射
# ============================================================
_ir = RMT(0, pin=Pin(IR_PIN), clock_div=CLOCK_DIV,
          tx_carrier=(CARRIER_HZ, CARRIER_DUTY, 1))


def _fire(chunks, times=SEND_TIMES):
    for _ in range(times):
        for durs, levels in chunks:
            _ir.write_pulses(durs, levels)


def gree_transmit16(frame, times=SEND_TIMES):
    _fire(gree_pulses16(frame), times)


def gree_transmit8(frame, times=SEND_TIMES):
    _fire(gree_pulses8(frame), times)


def gree_send():
    """按当前协议发送一条完整指令"""
    p = STATE['proto']
    if p == 0:
        gree_transmit16(gree_frame16())
    elif p == 1:
        gree_transmit8(gree_frame8(model_a=True))
    elif p == 2:
        gree_transmit8(gree_frame8(model_a=False))
    else:
        # 兼容模式: 三套协议依次发出, 空调只认自己那套, 其余自动忽略
        gree_transmit16(gree_frame16())
        time.sleep_ms(120)
        gree_transmit8(gree_frame8(model_a=True))
        time.sleep_ms(120)
        gree_transmit8(gree_frame8(model_a=False))
    gree_show()


# ============================================================
#  4. 红外接收 / 学习 / 自检
# ============================================================
def gree_capture(pin=IR_RX_PIN, timeout_ms=1200):
    """抓取一段红外脉冲, 返回 [(宽度us, 电平), ...]"""
    buf = array.array('H', [0] * 700)
    lev = array.array('B', [0] * 700)
    cnt = [0]
    last = [0]
    last_lev = [1]

    def _irq(p):
        now = time.ticks_us()
        cur = p.value()
        if last[0]:
            if cnt[0] < len(buf):
                buf[cnt[0]] = time.ticks_diff(now, last[0])
                lev[cnt[0]] = last_lev[0]
                cnt[0] += 1
        last[0] = now
        last_lev[0] = cur

    p = Pin(pin, Pin.IN)
    p.irq(handler=_irq, trigger=Pin.IRQ_FALLING | Pin.IRQ_RISING)
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < timeout_ms:
        time.sleep_ms(20)
    p.irq(handler=None)
    out = []
    for i in range(cnt[0]):
        out.append((buf[i], lev[i]))
    return out


def gree_decode(pulses):
    """把抓到的脉冲按已知协议识别, 返回 (说明, 字节列表)"""
    if len(pulses) < 8:
        return ('信号太短', [])
    start = -1
    for i in range(len(pulses) - 1):
        if pulses[i][0] > 5000 and pulses[i + 1][0] > 3000:
            start = i
            break
    if start < 0:
        return ('没找到帧头(不像空调遥控器)', [])
    mark_lev = pulses[start][1]
    hdr = (pulses[start][0], pulses[start + 1][0])
    blocks = []
    cur = []
    j = start + 2
    while j < len(pulses):
        d, lv = pulses[j]
        if lv == mark_lev:                     # 高电平 = 有载波 = mark
            if d > 5000:                      # 帧头, 跳过
                j += 2
                continue
            if j + 1 >= len(pulses):
                break
            sd, sl = pulses[j + 1]
            if sd > 5000:                     # 长低电平 = 块间隔
                if cur:
                    blocks.append(cur)
                    cur = []
                j += 2
                continue
            cur.append(1 if sd > 1000 else 0)
            j += 2
        else:
            j += 1
    if cur:
        blocks.append(cur)
    raw = []
    for blk in blocks:
        bits = blk[:32] if len(blk) >= 32 else blk
        for k in range(0, len(bits) - 7, 8):
            v = 0
            for t in range(8):
                v |= bits[k + t] << t         # 低位在前
            raw.append(v)
    if len(raw) >= 16:
        raw = raw[:16]
        ok = (raw[3] == 0x50 and raw[11] == 0x70 and
              raw[7] == (_block_sum(raw[0:8]) << 4) and
              raw[15] == (_block_sum(raw[8:16]) << 4))
        return ('YAP0F 16字节帧' + ('(校验正确)' if ok else '(校验不符)'), raw)
    if len(raw) == 8:
        ok = raw[3] == 0x50 and raw[7] == (_block_sum(raw[0:8]) << 4)
        return ('格力 8字节帧' + ('(校验正确)' if ok else '(校验不符)'), raw)
    return ('帧头 %d/%dus, 共 %d 字节(不认识)' % (hdr[0], hdr[1], len(raw)), raw)
def gree_learn():
    """学习: 抓原遥控器的波形并识别协议"""
    print('')
    print('=== 学习模式 ===')
    print('把原遥控器对准 MixGo CE 的红外接收头(IO38), 按任意键...')
    pulses = gree_capture(timeout_ms=2000)
    print('抓到 %d 个脉冲' % len(pulses))
    if not pulses:
        print('没抓到信号: 检查对准位置 / 接收头是否被遮挡')
        return
    print('脉冲序列:', pulses[:60])
    desc, raw = gree_decode(pulses)
    print('识别:', desc)
    if raw:
        print('字节:', ' '.join('%02X' % v for v in raw))


def gree_selftest():
    """自检: 发一帧并用板载接收头回环接收"""
    print('')
    print('=== 红外自检 ===')
    frame = gree_frame16()
    print('发送帧:', ' '.join('%02X' % v for v in frame))
    gree_transmit16(frame, times=1)
    time.sleep_ms(200)
    pulses = gree_capture(timeout_ms=800)
    print('回环收到 %d 个脉冲' % len(pulses))
    if len(pulses) < 20:
        print('没收到回环: 发射/接收通路可能有问题(检查 IO39 发射管)')
    else:
        print('前 40 个脉冲:', pulses[:40])
        print('识别:', gree_decode(pulses)[0])


def gree_switch_proto():
    STATE['proto'] = (STATE['proto'] + 1) % 4
    print('当前协议:', PROTO_NAME[STATE['proto']])
    gree_show()


# ============================================================
#  5. 点阵显示
# ============================================================
FONT = {
    '0': ('111', '101', '101', '101', '111'),
    '1': ('010', '110', '010', '010', '111'),
    '2': ('111', '001', '111', '100', '111'),
    '3': ('111', '001', '111', '001', '111'),
    '4': ('101', '101', '111', '001', '001'),
    '5': ('111', '100', '111', '001', '111'),
    '6': ('111', '100', '111', '101', '111'),
    '7': ('111', '001', '001', '010', '010'),
    '8': ('111', '101', '111', '101', '111'),
    '9': ('111', '101', '111', '001', '111'),
    'A': ('010', '101', '111', '101', '101'),
    'C': ('111', '100', '100', '100', '111'),
    'D': ('110', '101', '101', '101', '110'),
    'F': ('111', '100', '110', '100', '100'),
    'H': ('101', '101', '111', '101', '101'),
}
MINI = {'0': ('111', '101', '111'), '1': ('010', '110', '010'),
        '2': ('110', '001', '111'), '3': ('111', '001', '111')}

MODE_LETTER = ('A', 'C', 'D', 'F', 'H')
_shown = None


def _draw_char(ch, x, y, font=None):
    rows = (font or FONT).get(ch)
    if not rows:
        return
    for r in range(len(rows)):
        for c in range(3):
            if rows[r][c] == '1':
                onboard_matrix.pixel(x + c, y + r, 1)


def gree_show(force=False):
    global _shown
    st = STATE
    key = (st['power'], st['mode'], st['temp'], st['fan'], st['swing'],
           st['sleep'], st['light'], st['proto'])
    if not force and key == _shown:
        return
    _shown = key
    onboard_matrix.fill(0)
    temp = 25 if st['mode'] in (0, 2) else st['temp']
    _draw_char(str(temp // 10), 0, 0)
    _draw_char(str(temp % 10), 4, 0)
    _draw_char(MODE_LETTER[st['mode'] % 5], 9, 0)
    _draw_char('A' if st['fan'] == 0 else str(st['fan']), 13, 0)
    _draw_char(str(st['proto']), 13, 5, MINI)      # 右下角小数字 = 当前协议
    if st['power']:
        onboard_matrix.pixel(0, 7, 1)
    if st['swing'] == 2:
        onboard_matrix.pixel(3, 6, 1)
        onboard_matrix.pixel(3, 7, 1)
    elif st['swing'] == 4:
        onboard_matrix.pixel(3, 7, 1)
        onboard_matrix.pixel(4, 7, 1)
    elif st['swing'] == 1:
        onboard_matrix.pixel(3, 7, 1)
    if st['sleep']:
        onboard_matrix.pixel(6, 7, 1)
    if st['light']:
        onboard_matrix.pixel(8, 7, 1)
    onboard_matrix.show()


# ============================================================
#  6. 按键处理
# ============================================================
KEYS = (('B1', B1key), ('B2', B2key), ('A1', A1key),
        ('A2', A2key), ('A3', A3key), ('A4', A4key))
SHORT = {'B1': 1, 'B2': 2, 'A1': 3, 'A2': 4, 'A3': 5, 'A4': 6}
LONG = {'B1': gree_selftest, 'B2': gree_switch_proto, 'A4': gree_learn}
HOLD_MS = 1200

_down = {}
_fired = {}


def gree_key(key):
    """短按动作: 1开关 2温度+ 3温度- 4模式 5风速 6扫风"""
    st = STATE
    if key == 1:
        st['power'] = 0 if st['power'] else 1
    elif key == 2:
        st['temp'] = st['temp'] + 1 if st['temp'] < 30 else 16
    elif key == 3:
        st['temp'] = st['temp'] - 1 if st['temp'] > 16 else 30
    elif key == 4:
        st['mode'] = (st['mode'] + 1) % 5
        if st['mode'] in (0, 2):
            st['temp'] = 25
    elif key == 5:
        st['fan'] = (st['fan'] + 1) % 6
    elif key == 6:
        st['swing'] = (st['swing'] + 1) % 5
    gree_send()


def gree_poll():
    """轮询按键: 短按在松开时执行, 长按 1.2 秒立即执行"""
    now = time.ticks_ms()
    for name, btn in KEYS:
        if btn.is_pressed():
            if name not in _down:
                _down[name] = now
                _fired[name] = False
            elif (not _fired[name]) and \
                    time.ticks_diff(now, _down[name]) >= HOLD_MS:
                _fired[name] = True
                fn = LONG.get(name)
                if fn:
                    fn()
        elif name in _down:
            dur = time.ticks_diff(now, _down.pop(name))
            was_long = _fired.pop(name)
            if not was_long:
                gree_key(SHORT[name])
    time.sleep_ms(10)


def gree_status():
    st = STATE
    print('电源:', '开' if st['power'] else '关',
          '模式:', MODE_NAME[st['mode']],
          '温度:', st['temp'],
          '风速:', FAN_NAME[st['fan']],
          '扫风:', SWING_NAME[st['swing']],
          '协议:', PROTO_NAME[st['proto']])
    print('YAP0F16:', ' '.join('%02X' % v for v in gree_frame16()))
    print('GREE8  :', ' '.join('%02X' % v for v in gree_frame8()))



print('格力空调遥控 v3 已启动, 当前协议:', PROTO_NAME[STATE['proto']])
print('长按 A4 = 学习原遥控器波形 / 长按 B2 = 切换协议 / 长按 B1 = 红外自检')


while True:
    gree_poll()
    gree_show()
