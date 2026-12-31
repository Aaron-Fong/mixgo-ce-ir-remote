# -*- coding: utf-8 -*-
"""生成 MixGo CE 格力空调遥控 .mix 工程文件 + 独立 main.py

用法:
    python3 tools/make_mix.py                 # 生成到 releases/<VERSION>/
产物:
    releases/<VERSION>/格力空调遥控器-YAP0F20-MixGoCE.mix   Mixly 工程文件
    releases/<VERSION>/gree_ac_main.py                      纯 Python 版内核
"""
import base64, os, pathlib, random, string

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
VERSION = 'v3.0.0'
OUT = REPO / 'releases' / VERSION
MIX_NAME = '格力空调遥控器-YAP0F20-MixGoCE.mix'
BOARD = 'MixGo CE@MixGo CE'
XML_VERSION = 'Mixly 2.0 rc4'

os.makedirs(OUT, exist_ok=True)
random.seed(20261226)          # 固定随机种子, 保证每次生成的 id 一致

SAFE = string.ascii_letters + string.digits + '[]{}()*+-_.@#~$'


def bid(n=20):
    return ''.join(random.choice(SAFE) for _ in range(n))


def esc(s):
    """XML 文本转义: 换行必须写成 &#10;, 否则会被 XML 规范化成空格"""
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
             .replace('"', '&quot;').replace('\n', '&#10;'))


engine = open(str(HERE / 'gree_engine.py'), encoding='utf-8').read()

xml = []
xml.append('<xml version="%s" board="%s">' % (XML_VERSION, BOARD))
xml.append('<block type="factory_block_with_textarea" id="%s" x="60" y="40">' % bid())
xml.append('<field name="VALUE">%s</field>' % esc(engine))
xml.append('</block>')

w_id, c_id, p_id, s_id = bid(), bid(), bid(), bid()
xml.append('<block type="controls_whileUntil" id="%s" x="60" y="760">' % w_id)
xml.append('<field name="MODE">WHILE</field>')
xml.append('<value name="BOOL"><shadow type="logic_boolean" id="%s">'
           '<field name="BOOL">TRUE</field></shadow></value>' % c_id)
xml.append('<statement name="DO">')
xml.append('<block type="factory_function_noreturn" id="%s">' % p_id)
xml.append('<mutation items="1"><arg name="x"/></mutation>')
xml.append('<field name="NAME">gree_poll</field>')
xml.append('<next>')
xml.append('<block type="factory_function_noreturn" id="%s">' % s_id)
xml.append('<mutation items="1"><arg name="x"/></mutation>')
xml.append('<field name="NAME">gree_show</field>')
xml.append('</block>')
xml.append('</next>')
xml.append('</block>')
xml.append('</statement>')
xml.append('</block>')
xml.append('</xml>')

main_loop = 'while True:\n    gree_poll()\n    gree_show()\n'
code = engine + '\n' + main_loop
mix = ''.join(xml) + '<config>{}</config><code>' + base64.b64encode(code.encode('utf-8')).decode('ascii') + '</code>'

mix_path = OUT / MIX_NAME
mix_path.write_text(mix, encoding='utf-8')

main_py = engine + '\n\nwhile True:\n    gree_poll()\n    gree_show()\n'
py_path = OUT / 'gree_ac_main.py'
py_path.write_text(main_py, encoding='utf-8')

print('mix    : %s (%d bytes)' % (mix_path, mix_path.stat().st_size))
print('main.py: %s (%d bytes)' % (py_path, py_path.stat().st_size))
