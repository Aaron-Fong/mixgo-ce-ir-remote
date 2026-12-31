import pathlib
HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
VERSION = 'v3.0.0'
OUT = REPO / 'releases' / VERSION
"""v3 验收: 字节级独立参考(直接照抄官方结构体定义重写一遍) + RMT 参数 + 分段长度"""
import sys, types, time as _time
if not hasattr(_time, 'sleep_ms'): _time.sleep_ms = lambda ms: _time.sleep(ms/1000.0)

calls = []
fe = types.ModuleType('esp32')
class RMT:
    def __init__(self, channel, pin=None, clock_div=8, idle_level=False, tx_carrier=None):
        calls.append(('INIT', channel, getattr(pin, 'args', None), clock_div, tx_carrier))
    def write_pulses(self, d, lv=None):
        calls.append(('PULSE', list(d), list(lv)))
fe.RMT = RMT
fm = types.ModuleType('machine')
class Pin:
    def __init__(self, *a): self.args = a
fm.Pin = Pin
fg = types.ModuleType('mixgo_ce')
class _M:
    def __init__(self): self.px = []
    def pixel(self, x, y, v): self.px.append((x, y, v))
    def fill(self, v): self.px = []
    def show(self): pass
class _B:
    def __init__(s, n): s.pressed = False
    def is_pressed(s): return s.pressed
    def was_pressed(s):
        if s.pressed:
            s.pressed = False; return True
        return False
fg.onboard_matrix = _M()
for n in ('B1key','B2key','A1key','A2key','A3key','A4key'): setattr(fg, n, _B(n))
sys.modules['esp32'] = fe; sys.modules['machine'] = fm; sys.modules['mixgo_ce'] = fg
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gree_engine as G

# ==========================================================
# 独立参考: 照抄 IRremoteESP8266 v2.8.6 的官方结构体定义
#   ir_Kelvinator.h -> union KelvinatorProtocol (16 字节)
#   ir_Gree.h      -> union GreeProtocol       ( 8 字节)
#   ir_Kelvinator.cpp -> calcBlockChecksum
# ==========================================================
def ref_sum(blk):
    """calcBlockChecksum: 0x0A + 前4字节低半字节 + 第4~6字节高半字节"""
    s = 10
    for i in range(4):
        s += blk[i] & 0x0F
    for i in range(4, 7):
        s += (blk[i] >> 4) & 0x0F
    return s & 0x0F

def _swing(swing, auto_code):
    """扫风 0=关 1=自动 2=上 3=中 4=下"""
    if swing == 1:   return 1, auto_code   # (SwingAuto, SwingV)
    if swing == 2:   return 0, 2
    if swing == 3:   return 0, 4
    if swing == 4:   return 0, 6
    return 0, 0

def ref_kelvinator(power, mode, temp, fan, swing, light=1, sleep=0, turbo=0, xfan=0):
    """16 字节 Kelvinator/YAP0F 帧"""
    swing_auto, swingv = _swing(swing, 0)   # 真机 YAP0F3 抓包: 自动时 b4=0
    if mode in (0, 2): temp = 25
    b = bytearray(16)
    b[0] = ((mode & 7) | (0x08 if power else 0) | ((min(fan, 3) & 3) << 4) |
            (0x40 if swing_auto else 0) | (0x80 if sleep else 0))
    b[1] = (temp - 16) & 0x0F
    b[2] = (0x10 if turbo else 0) | (0x20 if light else 0) | (0x80 if xfan else 0)
    b[3] = 0x50
    b[4] = swingv & 0x0F
    b[5] = 0x00
    b[6] = 0x00
    b[7] = ref_sum(b) << 4
    b[8] = b[0]; b[9] = b[1]; b[10] = b[2]; b[11] = 0x70
    b[12] = 0x00
    b[13] = 0x00
    b[14] = (fan & 7) << 4
    b[15] = ref_sum(b[8:]) << 4
    return b

def ref_gree(power, mode, temp, fan, swing, model_a=True, light=1, sleep=0, turbo=0, xfan=0):
    """8 字节 Gree (YAW1F / YBOFB) 帧"""
    swing_auto, swingv = _swing(swing, 1)   # 官方 kGreeSwingAuto = 0b0001
    if mode in (0, 2): temp = 25
    b = bytearray(8)
    b[0] = ((mode & 7) | (0x08 if power else 0) | ((min(fan, 3) & 3) << 4) |
            (0x40 if swing_auto else 0) | (0x80 if sleep else 0))
    b[1] = (temp - 16) & 0x0F
    b[2] = ((0x10 if turbo else 0) | (0x20 if light else 0) |
            (0x40 if (model_a and power) else 0) | (0x80 if xfan else 0))
    b[3] = 0x50
    b[4] = swingv & 0x0F
    b[5] = 0x20
    b[6] = 0x00
    b[7] = ref_sum(b) << 4
    return b

# ---------- 1) 逐状态比对 ----------
cases = [(p, m, t, f, s) for p in (0, 1) for m in range(5) for t in (16, 22, 26, 30)
         for f in range(6) for s in range(5)]
bad = 0
for (p, m, t, f, s) in cases:
    G.STATE.update({'power': p, 'mode': m, 'temp': t, 'fan': f, 'swing': s})
    if bytes(G.gree_frame16()) != bytes(ref_kelvinator(p, m, t, f, s)):
        bad += 1
        if bad == 1:
            print('YAP0F16 字节不一致:', (p, m, t, f, s))
            print('  mine', ' '.join('%02X' % v for v in G.gree_frame16()))
            print('  ref ', ' '.join('%02X' % v for v in ref_kelvinator(p, m, t, f, s)))
    if bytes(G.gree_frame8()) != bytes(ref_gree(p, m, t, f, s, model_a=True)):
        bad += 1
        if bad == 1:
            print('GREE8 字节不一致:', (p, m, t, f, s))
            print('  mine', ' '.join('%02X' % v for v in G.gree_frame8()))
            print('  ref ', ' '.join('%02X' % v for v in ref_gree(p, m, t, f, s)))
print('字节级独立参考: %d 组用例, 不一致 %d' % (len(cases), bad))
assert bad == 0

# ModelA: 开机时 YAW1F 置位, YBOFB 恒 0
G.STATE.update({'power': 1, 'mode': 1, 'temp': 26, 'fan': 0, 'swing': 1})
assert G.gree_frame8(model_a=True)[2] & 0x40
assert not G.gree_frame8(model_a=False)[2] & 0x40
G.STATE.update({'power': 0})
assert not G.gree_frame8(model_a=True)[2] & 0x40
print('YAW1F/YBOFB 的 ModelA 位 ✓')

# 扫风: 两套协议的"自动"编码不同
G.STATE.update({'power': 1, 'swing': 1})
assert G.gree_frame16()[4] == 0x00 and G.gree_frame16()[0] & 0x40
assert G.gree_frame8()[4] == 0x01 and G.gree_frame8()[0] & 0x40
G.STATE.update({'swing': 4})
assert G.gree_frame16()[4] == 0x06 and G.gree_frame8()[4] == 0x06
print('扫风编码 (YAP0F 自动=0 / Gree 自动=1, 下=6) ✓')

# ---------- 2) RMT 参数 ----------
init = calls[0]
assert init[1] == 0 and init[2] == (39,) and init[3] == 80, init
assert init[4] == (38000, 40, 1), init
print('RMT 配置:', init[1:], '✓ (载波极性=1, 与 Mixly 官方 IR 示例一致)')

# ---------- 3) 分段长度: 每次 write_pulses <= 64 个 RMT item ----------
def items(n_pulses):
    return (n_pulses // 2) + (n_pulses % 2)

worst = 0
for (p, m, t, f, s) in cases[:200]:
    G.STATE.update({'power': p, 'mode': m, 'temp': t, 'fan': f, 'swing': s})
    for durs, levels in G.gree_pulses16(G.gree_frame16()):
        assert len(durs) == len(levels)
        worst = max(worst, items(len(durs)))
    for durs, levels in G.gree_pulses8(G.gree_frame8()):
        assert len(durs) == len(levels)
        worst = max(worst, items(len(durs)))
print('单次 write_pulses 最大 item 数: %d (通道 RAM 1 block = 64)' % worst)
assert worst <= 64

# 单脉冲时长必须 <= 32767us (15bit)
mx = 0
for (p, m, t, f, s) in cases[:200]:
    G.STATE.update({'power': p, 'mode': m, 'temp': t, 'fan': f, 'swing': s})
    for durs, levels in G.gree_pulses16(G.gree_frame16()) + G.gree_pulses8(G.gree_frame8()):
        mx = max(mx, max(durs))
print('单脉冲最大时长: %d us (上限 32767)' % mx)
assert mx <= 32767

print()
print('RESULT: 全部通过 ✅')
