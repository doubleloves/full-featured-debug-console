from pathlib import Path
from textwrap import dedent

OUT = Path('out/figures')
OUT.mkdir(parents=True, exist_ok=True)
FONT = "'PingFang SC','Hiragino Sans GB','Heiti SC',sans-serif"

C = {
    'ink': '#1f2937',
    'muted': '#5b6573',
    'line': '#94a3b8',
    'blue_fill': '#e8f1f8', 'blue_stroke': '#1f4e79',
    'orange_fill': '#fdebd8', 'orange_stroke': '#b35c00',
    'teal_fill': '#e6f4f1', 'teal_stroke': '#0b5d57',
    'yellow_fill': '#fff4d6', 'yellow_stroke': '#7a5a00',
    'white': '#ffffff',
}

def esc(s):
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))

def rect(x, y, w, h, fill, stroke, rx=14, sw=2.5, dash=None, opacity=None):
    d = f' stroke-dasharray="{dash}"' if dash else ''
    o = f' fill-opacity="{opacity}"' if opacity is not None else ''
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{o} stroke="{stroke}" stroke-width="{sw}"{d}/>'

def text(x, y, s, size=20, weight=400, fill=None, anchor='start', rotate=None):
    fill = fill or C['ink']
    tr = f' transform="rotate({rotate} {x} {y})"' if rotate is not None else ''
    return f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{tr}>{esc(s)}</text>'

def lines(x, y, arr, size=19, lh=25, weight=400, fill=None, anchor='start'):
    out = []
    for i, s in enumerate(arr):
        out.append(text(x, y + i*lh, s, size=size, weight=weight, fill=fill, anchor=anchor))
    return '\n'.join(out)

def arrow(points, color=None, sw=2.4, dash=None, marker='arrow'):
    color = color or '#475569'
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ''
    pts = ' '.join(f'{x},{y}' for x, y in points)
    return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"{dash_attr} marker-end="url(#{marker})"/>'

def line(x1,y1,x2,y2,color=None,sw=2,dash=None):
    color = color or C['line']
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ''
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}"{dash_attr}/>'

def svg(width, height, body, defs=''):
    return dedent(f'''\
    <svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#475569"/>
      </marker>
      <marker id="arrow-dark" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#1f2937"/>
      </marker>
    {defs}
    </defs>
    <rect width="{width}" height="{height}" fill="#ffffff"/>
    {body}
    </svg>
    ''')

# ---------------- Figure 1a ----------------
b = []
# Header
b.append(text(30, 37, 'A · 主机侧、隔离与控制器', 24, 700, C['teal_stroke']))
b.append(text(30, 61, 'USB 2.0 HS · 目标侧全隔离 · FT4232H + RP2040 双控制器 · 4 口 Hub', 15.5, 400, C['muted']))
# Isolation barrier band
b.append(f'<rect x="228" y="100" width="44" height="360" fill="#fdf3e7" opacity="0.85"/>')
b.append(line(228, 100, 228, 460, '#d9a066', 2, '7 6'))
b.append(line(272, 100, 272, 460, '#d9a066', 2, '7 6'))
b.append(text(250, 92, '电气隔离屏障', 15.5, 700, C['orange_stroke'], 'middle'))
# USB-C block
b.append(rect(30, 145, 170, 150, C['blue_fill'], C['blue_stroke']))
b.append(text(115, 178, 'USB-C 主机', 22, 700, C['blue_stroke'], 'middle'))
b.append(lines(115, 208, ['USB 2.0 HS', '5V 供电 · CC 5.1k', 'ESD / PTC / 滤波'], 18, 25, anchor='middle'))
# Arrow USB-C -> ISOUSB
b.append(arrow([(200, 220), (244, 220)]))
# ISOUSB211
b.append(rect(244, 150, 210, 150, C['orange_fill'], C['orange_stroke']))
b.append(text(349, 182, 'ISOUSB211', 23, 700, C['orange_stroke'], 'middle'))
b.append(lines(349, 211, ['USB 隔离中继器', 'LS / FS / HS 480Mbps', '5kVrms 加强隔离'], 18, 25, anchor='middle'))
# Arrow ISOUSB -> hub
b.append(arrow([(454, 220), (504, 220)]))
# Hub
b.append(rect(505, 170, 220, 90, C['teal_fill'], C['teal_stroke']))
b.append(text(615, 202, 'TUSB2514B', 22, 700, C['teal_stroke'], 'middle'))
b.append(lines(615, 230, ['4 口 USB 2.0 HS Hub', '板载自供电'], 18, 23, anchor='middle'))
# Isolated power
b.append(rect(775, 100, 395, 78, C['yellow_fill'], C['yellow_stroke']))
b.append(text(795, 131, '隔离电源 5V / 1A', 21, 700, C['yellow_stroke']))
b.append(text(795, 158, 'SN6505B + 变压器或 5W 隔离模块', 17, 400, C['yellow_stroke']))
# USB VBUS dashed path to isolated power
b.append(arrow([(115, 145), (115, 118), (770, 118), (775, 137)], '#b7882b', 2.2, '6 5'))
b.append(text(500, 109, '5V VBUS 输入', 14.5, 400, C['yellow_stroke'], 'middle'))
# Logic rails
b.append(rect(775, 194, 395, 55, '#fffaf0', C['yellow_stroke'], rx=11, sw=2))
b.append(text(972, 227, '3.3V 逻辑  ·  1.8V 辅助  ·  目标电源分支', 18, 600, C['yellow_stroke'], 'middle'))
b.append(arrow([(972, 178), (972, 194)], '#b7882b', 2.2))
# hubs to controllers
b.append(arrow([(560, 260), (560, 285)]))
b.append(arrow([(665, 260), (665, 274), (960, 274), (960, 285)]))
# FT4232H
b.append(rect(470, 285, 310, 165, C['teal_fill'], C['teal_stroke']))
b.append(text(492, 318, 'FT4232H', 23, 700, C['teal_stroke']))
b.append(text(628, 318, '4 通道 USB 桥', 16.5, 400, C['muted']))
for i, row in enumerate(['CH A · MPSSE  →  JTAG', 'CH B · MPSSE  →  SPI / I²C', 'CH C · UART  →  RS232', 'CH D · UART  →  RS485']):
    y = 350 + i*25
    b.append(f'<circle cx="490" cy="{y-6}" r="4.2" fill="{C["teal_stroke"]}"/>')
    b.append(text(506, y, row, 17.5, 500))
# RP2040
b.append(rect(800, 285, 370, 165, C['teal_fill'], C['teal_stroke']))
b.append(text(822, 318, 'RP2040', 23, 700, C['teal_stroke']))
b.append(text(910, 318, 'CMSIS-DAP + 2×UART', 16.5, 400, C['muted']))
for i, row in enumerate(['SWD · SWO · nRESET', 'UART0 / UART1 · CDC 串口', 'I²C / ADC / GPIO 遥测', 'USB FS 12Mbps（接 Hub）']):
    y = 350 + i*25
    b.append(f'<circle cx="820" cy="{y-6}" r="4.2" fill="{C["teal_stroke"]}"/>')
    b.append(text(836, y, row, 17.5, 500))
# Target power strip
b.append(rect(285, 475, 885, 66, '#fffaf0', C['yellow_stroke'], rx=12, sw=2.2, dash='5 4'))
b.append(text(303, 500, '目标电源与测量（默认关闭，手动使能）', 18.0, 700, C['yellow_stroke']))
b.append(text(303, 527, '隔离 5V → eFuse 0.5A → 1.8/3.3/5V 选择 → 理想二极管 → INA226 → 目标端子', 16.5, 400, C['ink']))
b.append(arrow([(985, 450), (985, 475)], '#b7882b', 2.2, '5 4'))
b.append(text(1000, 468, '电源遥测', 14, 400, C['yellow_stroke']))
# footer labels / legend
b.append(text(30, 558, '主机侧 GND（USB）', 14.5, 600, C['blue_stroke']))
b.append(text(310, 558, '隔离侧 GND（目标）', 14.5, 600, C['teal_stroke']))
b.append(text(1145, 558, '图例：橙色 = 隔离；绿色 = 隔离侧控制；黄色 = 电源', 13.5, 400, C['muted'], 'end'))
svg_a = svg(1200, 570, '\n'.join(b))

# ---------------- Figure 1b ----------------
b = []
b.append(text(30, 37, 'B · 目标接口与电平 / 协议转换', 24, 700, C['teal_stroke']))
b.append(text(30, 61, '所有通道位于隔离侧并共隔离地；表格列出自控制器到连接器的关键前端', 15.5, 400, C['muted']))
# Header
b.append(rect(30, 82, 1140, 38, '#0b5d57', '#0b5d57', rx=8, sw=0))
for x, s, anchor in [(50, '控制器 / 通道', 'start'), (360, '电平转换 / 收发器', 'start'), (760, '目标连接器与关键指标', 'start')]:
    b.append(text(x, 108, s, 17, 700, '#ffffff', anchor))
rows = [
    ('FT4232H CH A · MPSSE', 'SN74LVC8T245 + LVC1T45 · VTREF = 1.65–5.5V', '20-pin JTAG 2.54mm；RTCK/nSRST；典型 5–15MHz', 'JTAG', '#e8f1f8'),
    ('FT4232H CH B · MPSSE', 'LVC1T45 + PCA9306 · VIO = 1.8/3.3/5V', 'SPI / I²C / 4×GPIO 扩展 2×10 排针（可选贴装）', '扩展', '#eef7f5'),
    ('FT4232H CH C · UART', 'TRSF3243E · 3–5.5V · 1Mbps · ±15kV HBM', 'DB9 公头 DTE；全 9 线预留；RTS/CTS；1Mbps', 'RS232', '#eef7f5'),
    ('FT4232H CH D · UART', 'THVD1426 · 自动方向 · 12Mbps · ±12kV IEC', 'RS485 3-pin 端子 A/B/GND；120Ω 可切换', 'RS485', '#eef7f5'),
    ('RP2040 SWD · CMSIS-DAP v2', 'LVC1T45 ×4 · VTREF = 1.65–5.5V', '10-pin Cortex Debug + 4-pin SWD；SWO 预留', 'SWD', '#eef7f5'),
    ('RP2040 UART0 · CDC', 'LVC1T45 ×4 · 每通道独立 VIO 1.8/3.3/5V', 'TTL UART0 6-pin；TX/RX/RTS/CTS', 'TTL', '#fff8ea'),
    ('RP2040 UART1 · CDC', 'LVC1T45 ×4 · 每通道独立 VIO 1.8/3.3/5V', 'TTL UART1 6-pin；TX/RX/RTS/CTS', 'TTL', '#fff8ea'),
]
y0 = 128
rh = 56
for i, (ctrl, trans, conn, tag, fill) in enumerate(rows):
    y = y0 + i*rh
    b.append(rect(30, y, 1140, rh-6, fill, '#cbd5e1', rx=9, sw=1.2))
    # tag pill
    pill_colors = {'JTAG':('#dbeafe','#1e40af'), '扩展':('#e0e7ff','#3730a3'), 'RS232':('#fef3c7','#92400e'), 'RS485':('#fce7f3','#9d174d'), 'SWD':('#cffafe','#0e7490'), 'TTL':('#dcfce7','#166534')}
    pf, ps = pill_colors[tag]
    b.append(f'<rect x="45" y="{y+15}" width="56" height="24" rx="9" fill="{pf}" stroke="none"/>')
    b.append(text(73, y+32, tag, 14.5, 700, ps, 'middle'))
    b.append(text(112, y+24, ctrl, 16.5, 700, C['ink']))
    b.append(text(360, y+24, trans, 15.8, 500, C['teal_stroke']))
    b.append(text(760, y+24, conn, 15.5, 400, C['ink']))
    # small protection line
    prot = {
        0: '33Ω 串阻 + TPD4E05U06 · VTREF 自动电平 · nSRST/nTRST 开漏',
        1: '33Ω 串阻 + ESD；I²C 上拉可选',
        2: 'TVS/ESD · DTE；交叉适配器支持 DCE',
        3: 'SM712 TVS · 共模扼流圈 · PTC · 失效安全',
        4: '33Ω 串阻 + TPD4E05U06 · nRESET 开漏 · OEn 低有效需反相',
        5: '33Ω 串阻 + ESD · 目标未上电高阻 · 不输出 VCC',
        6: '33Ω 串阻 + ESD · 目标未上电高阻 · 不输出 VCC',
    }[i]
    if i in (2,3):
        b.append(text(360, y+43, prot, 12.8, 400, C['muted']))
    elif i in (0,4,5,6):
        b.append(text(760, y+43, prot, 12.6, 400, C['muted']))
    else:
        b.append(text(360, y+43, prot, 12.8, 400, C['muted']))
# Footer
b.append(text(30, 546, 'VTREF 由目标侧提供，直接给电平转换器 VCCB 供电；无 VTREF 时输出高阻，可用 EXT VREF 跳线。', 14, 400, C['muted']))
b.append(text(30, 566, 'RS232/RS485 速率分别受 TRSF3243E（1Mbps）与 THVD1426（12Mbps）/FT4232H UART 限制；TTL 常用 ≤1.5Mbaud，需固件实测。', 14, 400, C['muted']))
b.append(text(30, 586, 'RP2040 官方 debugprobe 仅支持 SWD+UART（无 JTAG/SWO）；JTAG 由 FT4232H CH A 承担。JTAG 起步 1–5MHz、实用 5–15MHz；OpenOCD ≥10MHz 需调 TDO 采样沿。', 14, 400, C['muted']))
svg_b = svg(1200, 610, '\n'.join(b))

(OUT / 'fig1a_architecture.svg').write_text(svg_a, encoding='utf-8')
(OUT / 'fig1b_frontends.svg').write_text(svg_b, encoding='utf-8')
print('written', OUT)
