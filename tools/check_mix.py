import pathlib
HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
VERSION = 'v3.0.0'
OUT = REPO / 'releases' / VERSION
"""最终交付物检查: .mix 结构 / 转义往返 / code 段一致性"""
import base64, re, xml.etree.ElementTree as ET

MIX = str(OUT / '格力空调遥控器-YAP0F20-MixGoCE.mix')
raw = open(MIX, encoding='utf-8').read()
engine = open(str(HERE / 'gree_engine.py'), encoding='utf-8').read()

# 1) XML 头与板卡
m = re.match(r'^<xml version="Mixly 2\.0 rc4" board="MixGo CE@MixGo CE">', raw)
assert m, 'XML 头或板卡属性不对'
print('[1] XML 头/板卡 ✓  (Mixly 2.0 rc4, MixGo CE@MixGo CE)')

# 2) 段落拼接: xml + <config>{}</config> + <code>base64</code>
assert raw.endswith('</code>'), '结尾不是 </code>'
cfg = raw.index('<config>{}</config>')
xml_part = raw[:cfg]
code_part = raw[cfg + len('<config>{}</config>'):]
assert code_part.startswith('<code>') and code_part.endswith('</code>')
b64 = code_part[len('<code>'):-len('</code>')]
print('[2] 三段式结构 ✓  (xml + <config>{}</config> + <code>b64</code>)')

# 3) XML 解析 + 积木类型
root = ET.fromstring(xml_part)
blocks = root.findall('block')
types = [b.get('type') for b in blocks]
assert types == ['factory_block_with_textarea', 'controls_whileUntil'], types
ta = blocks[0].find("field[@name='VALUE']").text
assert ta == engine, '自定义代码块内容与内核不一致'
print('[3] 积木: %s ✓' % types)
print('    自定义代码块 %d 字符, 与内核完全一致 ✓' % len(ta))

# 4) code 段 = 内核 + 主循环, 且可编译
code = base64.b64decode(b64).decode('utf-8')
assert code.startswith(engine), 'code 段不是以内核开头'
tail = code[len(engine):]
assert tail == '\nwhile True:\n    gree_poll()\n    gree_show()\n', repr(tail)
compile(code, 'main.py', 'exec')
print('[4] code 段 = 内核 + 主循环 ✓, 编译通过 ✓')

# 5) XML 转义往返: 反转义后必须与内核原文逐字相同
raw_field = re.search(r'<field name="VALUE">(.*?)</field>', xml_part, re.S).group(1)
assert '\n' not in raw_field, '文本块里出现了裸换行'
assert '&#10;' in raw_field, '换行没有写成 &#10;'
restored = (raw_field.replace('&quot;', '"').replace('&lt;', '<')
                    .replace('&gt;', '>').replace('&#10;', '\n')
                    .replace('&amp;', '&'))
assert restored == engine, 'XML 反转义后与内核不一致'
print('[5] XML 转义往返 ✓ (换行写作 &#10;, < > & " 均已转义, 反转义后与内核逐字相同)')

# 6) 关键常量抽查
for token in ('tx_carrier=(CARRIER_HZ, CARRIER_DUTY, 1)',
              'IR_PIN = 39', 'IR_RX_PIN = 38', 'CLOCK_DIV = 80',
              'msb_first=True', 'Y_ZERO_SPACE, False)',
              'G_ZERO_SPACE, False)', '_put_bits(pulses, 0b010, 3'):
    assert token in engine, token
assert engine.count(', False)') >= 6, '存在仍按高位在前发送的调用'
for bad in ('__file__', 'pathlib', 'import os', 'import sys'):
    assert bad not in engine, '内核里混入了只在构建机上能跑的东西: ' + bad
print('    内核无构建机依赖 (__file__/pathlib/os/sys) ✓')
print('[6] 关键常量抽查 ✓ (IR=39 / RX=38 / 1us 分辨率 / 载波极性=1 / 数据位全部低位在前)')

print()
print('RESULT: .mix 交付物检查全部通过 ✅')
