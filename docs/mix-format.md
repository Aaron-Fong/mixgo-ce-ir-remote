# `.mix` 工程文件格式（Mixly 2.0）

> 用来解释 `tools/make_mix.py` 到底生成了什么，方便以后自己写生成器或手工改工程。

## 整体结构

```
<xml version="Mixly 2.0 rc4" board="MixGo CE@MixGo CE"> ...积木... </xml><config>{}</config><code>base64(Python)</code>
```

* 三段**直接拼接**，中间没有换行；
* 积木部分是标准 Blockly XML（`block` / `value` / `shadow` / `statement` / `field` / `mutation`）；
* `<config>` 本工程留空；
* `<code>` 是 base64 的 Python 代码，Mixly 烧录时执行的是它。

## 两个必须知道的坑

1. **XML 文本里的换行必须写成 `&#10;`** —— 属性/文本里的字面换行会被 XML 规范化成空格，
   Python 代码就废了。
2. **顶层积木的代码不会被缩进**；放在 while/if 里的多行代码会被整体多缩进 4 个空格。
   所以大段代码要放在**顶层**的自定义代码块里。

## 本工程用到的两个积木

| 积木 | 生成什么 | 用途 |
|---|---|---|
| `factory_block_with_textarea` | 文本框里的内容原样当 Python 输出 | 放协议内核（顶层） |
| `factory_function_noreturn` | `NAME(args)` | 调用内核里的函数（如 `gree_poll()`） |

`factory_function_noreturn` 需要 `<mutation items="N"><arg name="x"/></mutation>` 才能带参数。

## 骨架

```xml
<xml version="Mixly 2.0 rc4" board="MixGo CE@MixGo CE">
  <block type="factory_block_with_textarea" id="..." x="60" y="40">
    <field name="VALUE">...内核源码, 换行写成 &amp;#10;...</field>
  </block>
  <block type="controls_whileUntil" id="..." x="60" y="760">
    <field name="MODE">WHILE</field>
    <value name="BOOL"><shadow type="logic_boolean" id="..."><field name="BOOL">TRUE</field></shadow></value>
    <statement name="DO">
      <block type="factory_function_noreturn" id="...">
        <mutation items="1"><arg name="x"/></mutation>
        <field name="NAME">gree_poll</field>
        <next>
          <block type="factory_function_noreturn" id="...">
            <mutation items="1"><arg name="x"/></mutation>
            <field name="NAME">gree_show</field>
          </block>
        </next>
      </block>
    </statement>
  </block>
</xml>
```

## 为什么不用 Mixly 的板载积木

Mixly 的「板载按键」「点阵显示」积木在不同版本里生成的代码不一样
（当前主线把按键生成成 `import mixgo`，而 MixGo CE 固件里只有 `mixgo_ce`，会 ImportError）。
本工程把按键读取和点阵绘制都写在自定义代码块里，**任何 Mixly 版本都能跑**。

## 校验

`tools/check_mix.py` 会检查：XML 头与板卡属性、三段式结构、积木类型、
文本块与内核逐字一致、`&#10;` 转义往返、code 段 = 内核 + 主循环且能编译。
