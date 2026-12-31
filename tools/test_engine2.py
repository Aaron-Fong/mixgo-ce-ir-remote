import pathlib
HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
VERSION = 'v3.0.0'
OUT = REPO / 'releases' / VERSION
"""v2 验收: 修正位序后的三重验证 (官方参考 / 真机抓包 / 回环解码)"""
import sys, types, time as _time
if not hasattr(_time,'sleep_ms'): _time.sleep_ms=lambda ms:_time.sleep(ms/1000.0)

calls=[]
fe=types.ModuleType('esp32')
class RMT:
    def __init__(self,channel,pin=None,clock_div=8,idle_level=False,tx_carrier=None):
        calls.append(('INIT',channel,getattr(pin,'args',None),clock_div,tx_carrier))
    def write_pulses(self,d,lv=None): calls.append(('PULSE',list(d),list(lv)))
fe.RMT=RMT
fm=types.ModuleType('machine')
class Pin:
    def __init__(self,*a): self.args=a
fm.Pin=Pin
fg=types.ModuleType('mixgo_ce')
class _M:
    def __init__(self): self.px=[]
    def pixel(self,x,y,v): self.px.append((x,y,v))
    def fill(self,v): self.px=[]
    def show(self): pass
class _B:
    def __init__(s,n): s.pressed=False
    def was_pressed(s):
        if s.pressed:
            s.pressed=False; return True
        return False
    def is_pressed(s): return s.pressed
fg.onboard_matrix=_M()
for n in ('B1key','B2key','A1key','A2key','A3key','A4key'): setattr(fg,n,_B(n))
sys.modules['esp32']=fe; sys.modules['machine']=fm; sys.modules['mixgo_ce']=fg
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gree_engine as G

# ==========================================================
# 参考实现: IRremoteESP8266 v2.8.6 sendKelvinator()/sendGree()
#            数据字节 MSBfirst=false -> 低位在前
# ==========================================================
def r_data(out, value, nbits, mark, one, zero, msb):
    for i in range(nbits):
        bit = (value >> (nbits-1-i)) & 1 if msb else (value >> i) & 1
        out.append((mark,1)); out.append((one if bit else zero,0))

def r_gen(out, hdr_mark, hdr_space, mark, one, zero, footmark, gap,
          data=None, footer=None, footerbits=0, msb=False):
    if hdr_mark: out.append((hdr_mark,1))
    if hdr_space: out.append((hdr_space,0))
    if data is not None:
        for b in data: r_data(out, b, 8, mark, one, zero, msb)
    else:
        r_data(out, footer, footerbits, mark, one, zero, msb)
    if footmark: out.append((footmark,1))
    if gap: out.append((gap,0))

def ref_kelvinator(state):
    out=[]
    r_gen(out, 106*85, 53*85, 8*85, 18*85, 6*85, 0, 0, data=state[0:4], msb=False)
    r_gen(out, 0, 0, 8*85, 18*85, 6*85, 8*85, 235*85, footer=2, footerbits=3, msb=False)
    r_gen(out, 0, 0, 8*85, 18*85, 6*85, 8*85, 235*85*2, data=state[4:8], msb=False)
    r_gen(out, 106*85, 53*85, 8*85, 18*85, 6*85, 0, 0, data=state[8:12], msb=False)
    r_gen(out, 0, 0, 8*85, 18*85, 6*85, 8*85, 235*85, footer=2, footerbits=3, msb=False)
    r_gen(out, 0, 0, 8*85, 18*85, 6*85, 8*85, 235*85*2, data=state[12:16], msb=False)
    return out

def ref_gree8(state):
    out=[]
    r_gen(out, 9000, 4500, 620, 1600, 540, 0, 0, data=state[0:4], msb=False)
    r_gen(out, 0, 0, 620, 1600, 540, 620, 19980, footer=2, footerbits=3, msb=False)
    r_gen(out, 0, 0, 620, 1600, 540, 620, 19980, data=state[4:8], msb=False)
    return out

def canon(items):
    res=[]
    for d,l in items:
        if res and res[-1][1]==l: res[-1]=(res[-1][0]+d,l)
        else: res.append((d,l))
    return res

# ==========================================================
# 1) 与官方参考实现逐脉冲比对(1200 组)
# ==========================================================
cases=[(p,m,t,f,s) for p in (0,1) for m in range(5) for t in (16,22,26,30)
       for f in range(6) for s in range(5)]
bad16 = bad8 = 0
for (p,m,t,f,s) in cases:
    G.STATE.update({'power':p,'mode':m,'temp':t,'fan':f,'swing':s})
    f16 = G.gree_frame16()
    mine = canon([(d,l) for durs,levels in G.gree_pulses16(f16) for d,l in zip(durs,levels)])
    if mine != canon(ref_kelvinator(f16)):
        bad16 += 1
        if bad16==1:
            print('YAP0F 不一致!', (p,m,t,f,s))
            for a,b in zip(canon(ref_kelvinator(f16)), mine):
                if a!=b: print('   ref=%r mine=%r'%(a,b)); break
    f8 = G.gree_frame8()
    mine8 = canon([(d,l) for durs,levels in G.gree_pulses8(f8) for d,l in zip(durs,levels)])
    if mine8 != canon(ref_gree8(f8)):
        bad8 += 1
        if bad8==1: print('GREE8 不一致!', (p,m,t,f,s))
print('用例 %d 组: YAP0F16 不一致 %d, GREE8 不一致 %d' % (len(cases), bad16, bad8))
assert bad16==0 and bad8==0

# ==========================================================
# 2) 真机抓包比对(YAP0F3 遥控器 实测帧)
# ==========================================================
REAL = [0x71,0x0A,0x00,0x50, 0x00,0x00,0x00,0x50,
        0x71,0x0A,0x00,0x70, 0x00,0x00,0x30,0x80]
mine = G.gree_frame16(power=0, mode=1, temp=26, fan=3, swing=1, light=0)
print('真机抓包:', ' '.join('%02X'%v for v in REAL))
print('本实现  :', ' '.join('%02X'%v for v in mine))
assert bytes(mine) == bytes(REAL), '与真机抓包不一致!'
print('>>> 与真机 YAP0F3 抓包逐字节一致 ✓')

# ==========================================================
# 3) 回环解码(低位在前)
# ==========================================================
def decode16(chunks):
    flat=[]
    for durs,levels in chunks: flat.extend(list(zip(durs,levels)))
    wave=canon(flat)
    BM,ONE,HS,HM,GAP = 680,1530,4505,9010,19975
    assert wave[0]==(HM,1) and wave[1]==(HS,0), '帧头错误'
    i=2
    def rb(n):
        nonlocal i
        v=0
        for t in range(n):
            assert wave[i]==(BM,1), wave[i]
            sp=wave[i+1]; assert sp[1]==0
            v |= (1 if sp[0]==ONE else 0) << t     # 低位在前
            i+=2
        return v
    b=[rb(8) for _ in range(4)]
    assert [rb(1) for _ in range(3)]==[0,1,0], '页脚错误'
    assert wave[i]==(BM,1) and wave[i+1]==(GAP,0)
    i+=2
    b+=[rb(8) for _ in range(4)]
    return bytes(b)

for (p,m,t,f,s) in cases:
    G.STATE.update({'power':p,'mode':m,'temp':t,'fan':f,'swing':s})
    dec = decode16(G.gree_pulses16(G.gree_frame16()))
    assert dec == bytes(G.gree_frame16()[:8]), '回环解码不一致'
print('回环解码(低位在前) 通过 ✓')

# ==========================================================
# 4) 学习解码器自洽: 用本机发出的波形喂给 gree_decode
# ==========================================================
for (p,m,t,f,s) in cases[:60]:
    G.STATE.update({'power':p,'mode':m,'temp':t,'fan':f,'swing':s})
    pl=[]
    for durs,levels in G.gree_pulses16(G.gree_frame16()): pl.extend(list(zip(durs,levels)))
    desc, raw = G.gree_decode(pl)
    assert 'YAP0F' in desc and raw == list(G.gree_frame16()), (desc, raw)
print('学习解码器(gree_decode) 与编码器自洽 ✓')
print()
print('RESULT: 全部通过 ✅')
