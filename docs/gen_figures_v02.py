from pathlib import Path
from textwrap import dedent

OUT = Path('out/figures')
OUT.mkdir(parents=True, exist_ok=True)
FONT = "'PingFang SC','Hiragino Sans GB','Heiti SC',sans-serif"
C = {
    'ink': '#1f2937', 'muted': '#5b6573', 'line': '#94a3b8',
    'blue_fill': '#e8f1f8', 'blue_stroke': '#1f4e79',
    'orange_fill': '#fdebd8', 'orange_stroke': '#b35c00',
    'teal_fill': '#e6f4f1', 'teal_stroke': '#0b5d57',
    'yellow_fill': '#fff4d6', 'yellow_stroke': '#7a5a00',
    'purple_fill': '#f3e8ff', 'purple_stroke': '#6d28d9',
    'pink_fill': '#fce7f3', 'pink_stroke': '#9d174d',
    'white': '#ffffff',
}

def esc(s): return s.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
def rect(x,y,w,h,fill,stroke,rx=13,sw=2.4,dash=None,opacity=None):
    d=f' stroke-dasharray="{dash}"' if dash else ''
    o=f' fill-opacity="{opacity}"' if opacity is not None else ''
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{o} stroke="{stroke}" stroke-width="{sw}"{d}/>'
def text(x,y,s,size=18,weight=400,fill=None,anchor='start'):
    fill=fill or C['ink']
    return f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{esc(s)}</text>'
def lines(x,y,arr,size=17,lh=23,weight=400,fill=None,anchor='start'):
    return '\n'.join(text(x,y+i*lh,s,size,weight,fill,anchor) for i,s in enumerate(arr))
def arrow(points,color='#475569',sw=2.3,dash=None):
    d=f' stroke-dasharray="{dash}"' if dash else ''
    pts=' '.join(f'{x},{y}' for x,y in points)
    return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"{d} marker-end="url(#arrow)"/>'
def line(x1,y1,x2,y2,color=None,sw=2,dash=None):
    color=color or C['line']; d=f' stroke-dasharray="{dash}"' if dash else ''
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}"{d}/>'
def svg(w,h,body):
    return dedent(f'''\
    <svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#475569"/>
      </marker>
    </defs>
    <rect width="{w}" height="{h}" fill="#ffffff"/>
    {body}
    </svg>
    ''')

# ===================== Figure 2A =====================
b=[]
b.append(text(30,38,'A · UDB-1 v0.2 单板全集成架构',24,700,C['teal_stroke']))
b.append(text(30,62,'7 口 HS Hub · 2×隔离 USB-A · 目标控制 · 外部供电测量 · 自动化引擎 · 1.3″ OLED',15.5,400,C['muted']))

# isolation barrier band
b.append('<rect x="350" y="100" width="40" height="365" fill="#fdf3e7" opacity="0.85"/>')
b.append(line(350,100,350,465,'#d9a066',2,'7 6'))
b.append(line(390,100,390,465,'#d9a066',2,'7 6'))
b.append(text(370,93,'电气隔离屏障',15.5,700,C['orange_stroke'],'middle'))

# Host inputs
b.append(rect(30,135,155,80,C['blue_fill'],C['blue_stroke']))
b.append(text(107,164,'USB-C 主机',20,700,C['blue_stroke'],'middle'))
b.append(text(107,192,'USB 2.0 HS · 5V',16,400,C['ink'],'middle'))
b.append(rect(30,230,155,80,C['yellow_fill'],C['yellow_stroke']))
b.append(text(107,259,'辅助 5V / 3A',20,700,C['yellow_stroke'],'middle'))
b.append(text(107,287,'DC 输入 · 满载建议',15,400,C['ink'],'middle'))
# input ORing
b.append(rect(205,160,120,125,'#fffaf0',C['yellow_stroke'],rx=11))
b.append(text(265,190,'输入保护',18,700,C['yellow_stroke'],'middle'))
b.append(text(265,216,'TVS / PTC /',15,400,C['ink'],'middle'))
b.append(text(265,240,'理想二极管 ORing',15,400,C['ink'],'middle'))
b.append(text(265,264,'USB-C / AUX',14,400,C['muted'],'middle'))
b.append(arrow([(185,175),(205,195)]))
b.append(arrow([(185,270),(205,250)]))
# ISOUSB211
b.append(rect(355,150,165,145,C['orange_fill'],C['orange_stroke']))
b.append(text(438,183,'ISOUSB211',21,700,C['orange_stroke'],'middle'))
b.append(lines(438,212,['USB 隔离中继器','HS 480Mbps','5kVrms 器件级'],16,24,anchor='middle'))
b.append(arrow([(325,220),(355,220)]))
# isolated power
b.append(rect(880,100,290,75,C['yellow_fill'],C['yellow_stroke']))
b.append(text(1025,131,'10W 隔离 5V / 2A',20.5,700,C['yellow_stroke'],'middle'))
b.append(text(1025,158,'3kVrms 级隔离模块（型号待选）',15,400,C['ink'],'middle'))
b.append(rect(880,190,290,55,'#fffaf0',C['yellow_stroke'],rx=11,sw=2))
b.append(text(1025,224,'3.3V · 1.8V_AUX · 目标供电',16.5,600,C['yellow_stroke'],'middle'))
b.append(arrow([(1025,175),(1025,190)],'#b7882b',2.2))
# hub
b.append(rect(555,155,290,85,C['teal_fill'],C['teal_stroke']))
b.append(text(700,187,'USB2517 · 7 口 HS Hub',20.5,700,C['teal_stroke'],'middle'))
b.append(text(700,214,'P1–P5 使用 · P6/P7 预留',15,400,C['muted'],'middle'))
b.append(arrow([(520,220),(555,220)]))
b.append(arrow([(660,240),(660,268),(470,268),(470,292)]))
b.append(arrow([(690,240),(690,280),(970,280),(970,292)]))
# controller blocks
b.append(rect(430,292,740,130,C['teal_fill'],C['teal_stroke']))
b.append(text(452,322,'FT4232H · 4 通道 USB 桥',20,700,C['teal_stroke']))
b.append(text(760,322,'P1 · USB HS',14.5,400,C['muted']))
for i,(s) in enumerate(['CH A · MPSSE → JTAG 20-pin（1.65–5.5V）','CH B · MPSSE → SPI / I²C / GPIO 扩展','CH C · UART → RS232 DB9（全 9 线，RTS/CTS）','CH D · UART → RS485 端子（自动方向，12Mbps）']):
    y=352+i*21
    b.append(f'<circle cx="452" cy="{y-5}" r="4" fill="{C["teal_stroke"]}"/>')
    b.append(text(468,y,s,15.5,500))
# RP2040 block
b.append(rect(430,438,740,130,C['teal_fill'],C['teal_stroke']))
b.append(text(452,468,'RP2040 · 探针 + 自动化 + 本地 UI',20,700,C['teal_stroke']))
b.append(text(770,468,'P2 · USB FS 12Mbps',14.5,400,C['muted']))
for i,s in enumerate(['SWD CMSIS-DAP v2（10-pin + 4-pin）· nRESET','2×TTL UART（RTS/CTS/DTR/DSR，VIO 1.8/3.3/5V 独立）','目标控制：BOOT0/BOOT1/nRESET/PWR_EN/PWR_GOOD/4×GPIO/TRIG','自动化：电源循环、遥测、启动序列、OLED/按键、I²C 扩展']):
    y=498+i*20
    b.append(f'<circle cx="452" cy="{y-5}" r="4" fill="{C["teal_stroke"]}"/>')
    b.append(text(468,y,s,15.2,500))
# FT232RNL and isolated USB-A
b.append(rect(430,584,360,76,C['purple_fill'],C['purple_stroke']))
b.append(text(452,613,'FT232RNL · SWO / 辅助 UART',18.5,700,C['purple_stroke']))
b.append(text(452,638,'P3 · 独立 COM 口；DTR/DSR/DCD/RI 可扩展',14.5,400,C['muted']))
b.append(rect(810,584,360,76,C['blue_fill'],C['blue_stroke']))
b.append(text(832,613,'2× 隔离 USB 2.0-A',18.5,700,C['blue_stroke']))
b.append(text(832,638,'P4/P5 · 5V/500mA 限流；接原厂探针/LA/CAN',14.5,400,C['muted']))
# bottom strip
b.append(rect(30,674,1140,64,C['purple_fill'],C['purple_stroke'],rx=11,sw=2.2,dash='5 4'))
b.append(text(50,701,'本地 UI 与自动化',18,700,C['purple_stroke']))
b.append(text(50,726,'1.3″ OLED + 5 按键 · RP2040 本地宏/状态显示 · 主机 CLI/API 配方 · 目标供电/外供测量见图 B',15.5,400))
# footer
b.append(text(30,756,'图例：蓝色 = 主机/隔离 USB；橙色 = 隔离；绿色 = 隔离侧控制；黄色 = 电源；紫色 = 自动化/UI。',13.5,400,C['muted']))
b.append(text(1140,756,'UDB-1 v0.2',13.5,500,C['muted'],'end'))
(OUT/'fig2a_architecture.svg').write_text(svg(1200,770,'\n'.join(b)),encoding='utf-8')

# ===================== Figure 2B =====================
b=[]
b.append(text(30,38,'B · 电源、测量与自动化链路',24,700,C['teal_stroke']))
b.append(text(30,62,'目标供电可由脚本控制；外部供电可测 0–24V/3A 高量程与 0–24V/20mA 低量程；默认 OFF，硬件互锁优先',15.5,400,C['muted']))
# --- target power chain ---
b.append(rect(30,90,1140,150,'#fffaf0','#e2c582',rx=11,sw=1.8))
b.append(text(48,119,'目标供电（板载）：1.8 / 3.3 / 5.0V 单路可选，300mA 连续 / 500mA 限流，软件控制通断与循环',17.5,700,C['yellow_stroke']))
chain=[('隔离 5V\n10W',''),('TPS25947\neFuse 0.5A',''),('5V 直通\n3.3V / 1.8V buck',''),('TPS22918 ×3\n软件选一',''),('LM66100\n理想二极管',''),('PTC + INA226\n电流/电压/功率',''),('目标电源端子\n2-pin 5.08mm','')]
x=48
for i,(title,sub) in enumerate(chain):
    w=142 if i!=2 else 155
    b.append(rect(x,135,w,58,'#ffffff',C['yellow_stroke'],rx=9,sw=1.8))
    # title two lines
    parts=title.split('\n')
    for j,part in enumerate(parts):
        b.append(text(x+w/2,159+j*19,part,14.2,600 if j==0 else 400,C['ink'],'middle'))
    if i<len(chain)-1:
        b.append(arrow([(x+w,164),(x+w+13,164)],'#b7882b',2))
    x += w+13
b.append(text(48,221,'注：1.8V 输出低于常见 eFuse 最低工作电压，故 eFuse 位于 5V 输入侧；输出端由理想二极管、PTC 与限流共同保护。',13.3,400,C['muted']))
# --- external high range ---
b.append(rect(30,257,555,128,C['yellow_fill'],C['yellow_stroke'],rx=11))
b.append(text(48,285,'外部供电直通 · 高量程',17.5,700,C['yellow_stroke']))
b.append(text(48,309,'0–24V / 3A · 4mm 香蕉输入/输出 · 软件高边通断',14.5,400,C['ink']))
# mini chain
nodes=['EXT IN\n香蕉','30V/3A\n高边开关','10mΩ\nINA228','EXT OUT\n香蕉']
xx=48
for i,n in enumerate(nodes):
    w=120 if i!=2 else 130
    b.append(rect(xx,326,w,44,'#ffffff',C['yellow_stroke'],rx=8,sw=1.6))
    parts=n.split('\n')
    for j,part in enumerate(parts):
        b.append(text(xx+w/2,344+j*16,part,12.6,500 if j==0 else 400,C['ink'],'middle'))
    if i<len(nodes)-1:
        b.append(arrow([(xx+w,348),(xx+w+10,348)],'#b7882b',1.9))
    xx+=w+10
# --- external low range ---
b.append(rect(30,398,555,128,C['teal_fill'],C['teal_stroke'],rx=11))
b.append(text(48,426,'外部供电测量 · 低量程',17.5,700,C['teal_stroke']))
b.append(text(48,450,'0–24V / 20mA · 4-pin 端子 · INA228 + 2Ω 分流 · 20mA 保险',14.5,400,C['ink']))
nodes=['LOW I IN\n4-pin','2Ω 分流\nINA228','LOW I OUT\n4-pin']
xx=48
for i,n in enumerate(nodes):
    w=150 if i!=1 else 160
    b.append(rect(xx,467,w,44,'#ffffff',C['teal_stroke'],rx=8,sw=1.6))
    parts=n.split('\n')
    for j,part in enumerate(parts):
        b.append(text(xx+w/2,485+j*16,part,12.6,500 if j==0 else 400,C['ink'],'middle'))
    if i<len(nodes)-1:
        b.append(arrow([(xx+w,489),(xx+w+10,489)],C['teal_stroke'],1.9))
    xx+=w+10
# --- automation engine ---
b.append(rect(615,257,555,269,C['purple_fill'],C['purple_stroke'],rx=11))
b.append(text(633,286,'RP2040 · 自动化引擎',19,700,C['purple_stroke']))
b.append(text(633,309,'主机 USB CDC API / 本地宏 / 时间戳事件',14.3,400,C['muted']))
auto=[
 '电源：目标电压选择、通断、power cycle、EXT 高边开关',
 '启动：BOOT0 / BOOT1 / nBOOT / nRESET / PWR_EN / PWR_GOOD',
 '时序：TRIG_IN / TRIG_OUT；DTR / RTS / DSR；复位与下载',
 '遥测：INA226 / INA228、VTREF、PWR_GOOD、端口故障；CSV/JSONL',
 '本地：1.3″ OLED + 5 按键；宏运行/进度/故障显示',
 '系统：I²C GPIO 扩展、看门狗、默认安全态、心跳丢失策略',
]
for i,s in enumerate(auto):
    y=336+i*27
    b.append(f'<circle cx="635" cy="{y-5}" r="3.7" fill="{C["purple_stroke"]}"/>')
    b.append(text(649,y,s,14.3,450))
# --- interlock strip ---
b.append(rect(30,545,1140,72,'#fef2f2','#dc2626',rx=11,sw=2))
b.append(text(48,573,'安全与互锁（硬件优先）',17.5,700,'#991b1b'))
b.append(text(48,598,'SOURCE: OFF / INT / EXT 三档机械开关；INT 与 EXT 不同时使能；目标自供电时只用 OFF/VTREF；默认 OFF；1.8V 输出端不直接串 eFuse；外供低量程 20mA 保险。',14.2,400,C['ink']))
# footer
b.append(text(30,650,'本地显示与按键：PWR（通断/循环）、RST（复位脉冲）、BOOT（启动模式）、AUTO（运行宏）、MENU（切换页面）。',13.5,400,C['muted']))
(OUT/'fig2b_power_automation.svg').write_text(svg(1200,670,'\n'.join(b)),encoding='utf-8')
print('written v0.2 figures')
