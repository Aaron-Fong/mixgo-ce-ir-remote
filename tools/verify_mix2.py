import pathlib
HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
VERSION = 'v3.0.0'
OUT = REPO / 'releases' / VERSION
"""v2 端到端验收: 解析 .mix -> 模拟烧录 -> 按键 -> 波形回环 -> 学习识别"""
import base64, re, sys, types, time as _time
if not hasattr(_time,'sleep_ms'): _time.sleep_ms=lambda ms:_time.sleep(ms/1000.0)

MIX = str(OUT / '格力空调遥控器-YAP0F20-MixGoCE.mix')
raw=open(MIX,encoding='utf-8').read()
import xml.etree.ElementTree as ET
root=ET.fromstring(raw[:raw.index('</xml>')+6])
blocks=root.findall('block')
print('[1] 积木:', [b.get('type') for b in blocks])
engine=open(str(HERE / 'gree_engine.py'),encoding='utf-8').read()
assert blocks[0].find("field[@name='VALUE']").text == engine, 'textarea 与内核不一致'
code=base64.b64decode(re.search(r'<code>(.*?)</code>',raw,re.S).group(1)).decode('utf-8')
compile(code,'m','exec')
print('[2] code 段可编译, %d 字符' % len(code))

calls=[]
fe=types.ModuleType('esp32')
class RMT:
    def __init__(self,channel,pin=None,clock_div=8,idle_level=False,tx_carrier=None):
        calls.append(('INIT',channel,getattr(pin,'args',None),clock_div,tx_carrier))
    def write_pulses(self,d,lv=None): calls.append(('PULSE',list(d),list(lv)))
fe.RMT=RMT
fm=types.ModuleType('machine')
class Pin:
    def __init__(self,*a): self.args=a; self._v=1
    def value(self): return self._v
fm.Pin=Pin
fg=types.ModuleType('mixgo_ce')
class _M:
    def __init__(self): self.px=[]
    def pixel(self,x,y,v): self.px.append((x,y,v))
    def fill(self,v): self.px=[]
    def show(self): pass
class _B:
    def __init__(s,n): s.pressed=False
    def is_pressed(s): return s.pressed
    def was_pressed(s):
        if s.pressed:
            s.pressed=False; return True
        return False
fg.onboard_matrix=_M()
for n in ('B1key','B2key','A1key','A2key','A3key','A4key'): setattr(fg,n,_B(n))
sys.modules['esp32']=fe; sys.modules['machine']=fm; sys.modules['mixgo_ce']=fg

ns={}
exec(compile(code.split('while True:')[0],'m','exec'), ns)
print('[3] RMT:', calls[0][1:])

# ---- 波形回环解码(低位在前) ----
def canon(items):
    res=[]
    for d,l in items:
        if res and res[-1][1]==l: res[-1]=(res[-1][0]+d,l)
        else: res.append((d,l))
    return res

def decode16(pairs):
    wave=canon(pairs)
    i=2
    def rb(n):
        nonlocal i
        v=0
        for t in range(n):
            assert wave[i]==(680,1), wave[i]
            sp=wave[i+1]; assert sp[1]==0
            v |= (1 if sp[0]==1530 else 0)<<t
            i+=2
        return v
    b=[rb(8) for _ in range(4)]
    assert [rb(1) for _ in range(3)]==[0,1,0]
    i+=2
    b+=[rb(8) for _ in range(4)]
    return bytes(b)

def press(name, hold_ms=0):
    b=getattr(fg,name)
    b.pressed=True
    ns['gree_poll']()
    if hold_ms:
        ft.off += hold_ms
        ns['gree_poll']()      # 仍然按住, 引擎在此触发长按
    b.pressed=False
    ns['gree_poll']()
    ft.off = 0

# 让 time.ticks_ms 可控(测长按)
class FakeTime:
    def __init__(self): self.off=0
    def ticks_ms(self): return int(_time.time()*1000)+self.off
    def ticks_us(self): return int(_time.time()*1000000)
    def sleep_ms(self,ms): pass
    def sleep(self,s): pass
    def ticks_diff(self,a,b): return a-b
ft=FakeTime()
_time.ticks_ms=ft.ticks_ms; _time.ticks_us=ft.ticks_us; _time.sleep_ms=ft.sleep_ms; _time.sleep=ft.sleep; _time.ticks_diff=ft.ticks_diff
ns['time']=_time

calls.clear()
press('B1key')           # 开机
pulses=[c for c in calls if c[0]=='PULSE']
pairs=[]
for _t,durs,levels in pulses: pairs.extend(list(zip(durs,levels)))
print('[4] 按 B1 发出的脉冲段数: %d (兼容模式=2遍x(4段+2段+2段)=16)' % len(pulses))
assert len(pulses)==16, len(pulses)
dec=decode16(pairs[:282])
exp=ns['gree_frame16']()
print('[5] 回环解码:', ' '.join('%02X'%v for v in dec))
assert dec==bytes(exp[:8]), '波形回环不一致'
print('    与状态帧一致 ✓')

# ---- 学习识别 ----
durs_only=[]
for durs,levels in ns['gree_pulses16'](ns['gree_frame16']()):
    durs_only.extend(list(zip(durs,levels)))
desc, raw = ns['gree_decode'](durs_only)
print('[6] gree_decode:', desc, '|', ' '.join('%02X'%v for v in raw))
assert 'YAP0F' in desc and raw == list(ns['gree_frame16']())

# ---- 长按切协议 ----
print('[7] 长按 B2 切协议:')
seq = []
for i in range(4):
    press('B2key', hold_ms=1500)
    seq.append(ns['STATE']['proto'])
    print('    当前协议:', ns['PROTO_NAME'][ns['STATE']['proto']])
assert seq == [(3 + i + 1) % 4 for i in range(4)], seq
assert ns['STATE']['temp'] == 26, '长按不应触发短按动作'
print('    4 次长按依次循环切换且不误触发短按 ✓')

# ---- 状态语义 ----
ns['STATE'].update({'power':0,'mode':1,'temp':26,'fan':0,'swing':1,'proto':0})
press('B2key')   # 温度+1
assert ns['STATE']['temp']==27
press('A1key')   # 温度-1
assert ns['STATE']['temp']==26
press('A2key')   # 模式
assert ns['STATE']['mode']==2
print('[8] 按键语义 OK (温度/模式切换生效)')
print()
print('RESULT: 全部通过 ✅')
