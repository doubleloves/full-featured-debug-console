from pathlib import Path
from textwrap import dedent
OUT=Path('out/figures'); OUT.mkdir(exist_ok=True)
FONT="'PingFang SC','Hiragino Sans GB','Heiti SC',sans-serif"
C={'ink':'#1f2937','muted':'#5b6573','line':'#94a3b8','blue_fill':'#e8f1f8','blue_stroke':'#1f4e79','orange_fill':'#fdebd8','orange_stroke':'#b35c00','teal_fill':'#e6f4f1','teal_stroke':'#0b5d57','yellow_fill':'#fff4d6','yellow_stroke':'#7a5a00','purple_fill':'#f3e8ff','purple_stroke':'#6d28d9','white':'#ffffff'}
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
    <defs><marker id="arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#475569"/></marker></defs>
    <rect width="{w}" height="{h}" fill="#ffffff"/>
    {body}
    </svg>
    ''')

# ================= Figure 3A =================
b=[]
b.append(text(30,38,'A · UDB-1 v0.3 单板全集成架构',24,700,C['teal_stroke']))
b.append(text(30,62,'双 USB-C（DATA + PD）· 15W 隔离 · 目标 1A / 2A 限流 · 自动量程外供 · 紧凑 160×105mm',15.2,400,C['muted']))
# barrier
b.append('<rect x="365" y="100" width="38" height="360" fill="#fdf3e7" opacity="0.85"/>')
b.append(line(365,100,365,460,'#d9a066',2,'7 6'))
b.append(line(403,100,403,460,'#d9a066',2,'7 6'))
b.append(text(384,93,'电气隔离屏障',15.5,700,C['orange_stroke'],'middle'))
# host inputs
b.append(rect(30,110,150,80,C['blue_fill'],C['blue_stroke']))
b.append(text(105,139,'USB-C DATA',19,700,C['blue_stroke'],'middle'))
b.append(text(105,166,'PC · USB 2.0 HS + 5V',14.3,400,C['ink'],'middle'))
b.append(rect(30,225,150,80,C['yellow_fill'],C['yellow_stroke']))
b.append(text(105,254,'USB-C PD POWER',18,700,C['yellow_stroke'],'middle'))
b.append(text(105,281,'PD 3.0 受电 · 15V/3A',14.3,400,C['ink'],'middle'))
# PD sink + buck
b.append(rect(200,230,145,75,'#fffaf0',C['yellow_stroke'],rx=11))
b.append(text(272,258,'PD sink',17,700,C['yellow_stroke'],'middle'))
b.append(text(272,282,'协商 + 5V/3A buck',13.8,400,C['ink'],'middle'))
# ORing
b.append(rect(200,135,145,72,'#fffaf0',C['yellow_stroke'],rx=11))
b.append(text(272,162,'输入保护 / ORing',16,700,C['yellow_stroke'],'middle'))
b.append(text(272,187,'TVS / PTC / 理想二极管',13.5,400,C['ink'],'middle'))
b.append(arrow([(180,150),(200,165)]))
b.append(arrow([(180,265),(200,267)]))
b.append(arrow([(272,230),(272,207)],'#b7882b',2.1))
# ISOUSB
b.append(rect(390,130,170,140,C['orange_fill'],C['orange_stroke']))
b.append(text(475,163,'ISOUSB211',21,700,C['orange_stroke'],'middle'))
b.append(lines(475,191,['USB 隔离中继器','HS 480Mbps','5kVrms 器件级'],16.5,23,anchor='middle'))
b.append(arrow([(345,171),(390,195)]))
# hub
b.append(rect(590,150,270,85,C['teal_fill'],C['teal_stroke']))
b.append(text(725,182,'USB2517 · 7 口 HS Hub',19.5,700,C['teal_stroke'],'middle'))
b.append(text(725,209,'P1–P5 使用 · P6/P7 预留',14.5,400,C['muted'],'middle'))
b.append(arrow([(560,200),(590,195)]))
b.append(arrow([(660,235),(660,268),(470,268),(470,300)]))
b.append(arrow([(690,235),(690,280),(970,280),(970,300)]))
# isolated power
b.append(rect(895,90,275,75,C['yellow_fill'],C['yellow_stroke']))
b.append(text(1032,121,'15W 隔离 5V / 3A',20.5,700,C['yellow_stroke'],'middle'))
b.append(text(1032,147,'PD 15V/3A 输入 · 3kVrms 级',14.2,400,C['ink'],'middle'))
b.append(rect(895,180,275,55,'#fffaf0',C['yellow_stroke'],rx=11,sw=2))
b.append(text(1032,214,'3.3V · 1.8V_AUX · 目标供电',16.2,600,C['yellow_stroke'],'middle'))
b.append(arrow([(1032,165),(1032,180)],'#b7882b',2.1))
# FT4232H
b.append(rect(430,300,310,160,C['teal_fill'],C['teal_stroke']))
b.append(text(452,330,'FT4232H · 4 通道 USB 桥',19.0,700,C['teal_stroke']))
for i,s in enumerate(['CH A · MPSSE → JTAG','CH B · MPSSE → SPI / I²C / GPIO','CH C · UART → RS232','CH D · UART → RS485']):
    y=362+i*24
    b.append(f'<circle cx="452" cy="{y-5}" r="4" fill="{C["teal_stroke"]}"/>')
    b.append(text(468,y,s,15.2,500))
# RP2040
b.append(rect(770,300,400,160,C['teal_fill'],C['teal_stroke']))
b.append(text(792,330,'RP2040 · 探针 / 自动化 / UI',19.0,700,C['teal_stroke']))
for i,s in enumerate(['SWD CMSIS-DAP v2 · nRESET','2×TTL UART · RTS/CTS/DTR/DSR · VIO 独立','目标控制 · 自动量程 · 触发 · PD 状态','自动宏 · OLED/按键/蜂鸣器']):
    y=362+i*24
    b.append(f'<circle cx="792" cy="{y-5}" r="4" fill="{C["teal_stroke"]}"/>')
    b.append(text(808,y,s,15.0,500))
# FT232RNL / isolated USB
b.append(rect(430,480,310,75,C['purple_fill'],C['purple_stroke']))
b.append(text(452,509,'FT232RNL · SWO / 辅助 UART',18,700,C['purple_stroke']))
b.append(text(452,534,'P3 · 独立 COM 口',14.3,400,C['muted']))
b.append(rect(770,480,400,75,C['blue_fill'],C['blue_stroke']))
b.append(text(792,509,'2× 隔离 USB-A（叠层双口）',18,700,C['blue_stroke']))
b.append(text(792,534,'P4/P5 · 5V/500mA · 接原厂探针/LA/USB-CAN',14.0,400,C['muted']))
# bottom strip
b.append(rect(30,580,1140,62,C['purple_fill'],C['purple_stroke'],rx=11,sw=2.2,dash='5 4'))
b.append(text(50,607,'本地 UI、蜂鸣器与自动化',18,700,C['purple_stroke']))
b.append(text(50,631,'1.3″ OLED + 5 按键 + 蜂鸣器 · RP2040 本地宏/状态显示 · 主机 CLI/API 配方 · 目标供电/自动量程见图 B',14.5,400))
b.append(text(30,755,'图例：蓝色 = 主机/隔离 USB；橙色 = 隔离；绿色 = 隔离侧控制；黄色 = 电源；紫色 = 自动化/UI。',13.2,400,C['muted']))
b.append(text(1140,755,'UDB-1 v0.3 · 目标 160×105mm',13.2,500,C['muted'],'end'))
(OUT/'fig3a_architecture.svg').write_text(svg(1200,775,'\n'.join(b)),encoding='utf-8')

# ================= Figure 3B =================
b=[]
b.append(text(30,38,'B · 电源、自动量程测量与自动化链路',24,700,C['teal_stroke']))
b.append(text(30,62,'目标供电 1A 连续 / 2A 限流；外部供电自动量程 0–40mA / 0–3A；默认 OFF、硬件互锁优先',15.5,400,C['muted']))
# target power chain
b.append(rect(30,88,1140,155,'#fffaf0','#e2c582',rx=11,sw=1.8))
b.append(text(48,117,'目标供电（板载）：1.8 / 3.3 / 5.0V 单路可选，1A 连续 / 2A 限流，软件控压/通断/循环',17.2,700,C['yellow_stroke']))
chain=['隔离 5V\n15W / 3A','TPS25947\neFuse 2A','5V 直通\n3.3V / 1.8V buck','TPS22918 ×3\n软件选一','LM66100\n理想二极管','PTC 2A + INA226\n电流/电压/功率','目标电源端子\n2-pin 5.08mm']
x=48
for i,title in enumerate(chain):
    w=142 if i!=2 else 152
    b.append(rect(x,134,w,58,'#ffffff',C['yellow_stroke'],rx=9,sw=1.8))
    for j,part in enumerate(title.split('\n')):
        b.append(text(x+w/2,158+j*19,part,14.0,600 if j==0 else 400,C['ink'],'middle'))
    if i<len(chain)-1: b.append(arrow([(x+w,163),(x+w+13,163)],'#b7882b',2))
    x+=w+13
b.append(text(48,220,'注：eFuse 放在 5V 输入侧以避开 1.8V 低压限制；输出 PTC/理想二极管防倒灌；1A 连续、2A 限流。',13.2,400,C['muted']))
# external auto-range
b.append(rect(30,258,555,238,C['teal_fill'],C['teal_stroke'],rx=11))
b.append(text(48,286,'外部供电 · 自动量程',17.5,700,C['teal_stroke']))
b.append(text(48,310,'0–24V · 低量程 0–40mA / 高量程 0–3A；单对香蕉输入/输出，无手动量程切换',14.2,400,C['ink']))
# chain with high and low
b.append(rect(48,329,120,48,'#ffffff',C['teal_stroke'],rx=8,sw=1.6))
b.append(text(108,350,'EXT IN',13,700,C['ink'],'middle')); b.append(text(108,368,'香蕉',12,400,C['ink'],'middle'))
b.append(arrow([(168,353),(180,353)],C['teal_stroke'],1.9))
b.append(rect(182,329,142,48,'#ffffff',C['teal_stroke'],rx=8,sw=1.6))
b.append(text(253,348,'10mΩ 高量程',12.5,700,C['ink'],'middle')); b.append(text(253,366,'INA228 #1',11.8,400,C['ink'],'middle'))
b.append(arrow([(324,353),(338,353)],C['teal_stroke'],1.9))
# low shunt / bypass block
b.append(rect(340,322,160,62,'#ffffff',C['teal_stroke'],rx=8,sw=1.8,dash='5 3'))
b.append(text(420,343,'1Ω 低量程',12.8,700,C['ink'],'middle'))
b.append(text(420,360,'0–40mA',11.8,400,C['ink'],'middle'))
b.append(text(420,376,'并联旁路 MOSFET',11.3,400,C['muted'],'middle'))
b.append(arrow([(500,353),(514,353)],C['teal_stroke'],1.9))
b.append(rect(516,329,55,48,'#ffffff',C['teal_stroke'],rx=8,sw=1.6))
b.append(text(543,358,'OUT',12.5,700,C['ink'],'middle'))
# comparator/bypass control line
b.append(rect(48,405,523,58,'#ffffff',C['teal_stroke'],rx=8,sw=1.5))
b.append(text(60,425,'比较器/旁路控制：>30mA 关断旁路（高量程）；<20mA 延时切回低量程',11.8,400,C['ink']))
b.append(text(60,445,'保留强制高量程；50mA 低量程保险 / 3A 高量程保险',11.8,400,C['ink']))
b.append(text(48,484,'自动量程屏蔽线缆/被测板地环路；0–24V 输入仅测流/通断，不用于板卡供电。',11.8,400,C['muted']))
# automation block
b.append(rect(615,258,555,292,C['purple_fill'],C['purple_stroke'],rx=11))
b.append(text(633,286,'RP2040 · 自动化引擎',19,700,C['purple_stroke']))
b.append(text(633,309,'主机 USB CDC API / 本地宏 / 时间戳事件',14.0,400,C['muted']))
auto=['电源：目标 1A/2A、选压/循环、自动量程旁路、PD 状态',
      '启动：BOOT0 / BOOT1 / nBOOT / nRESET / PWR_EN / PWR_GOOD',
      '时序：TRIG_IN / TRIG_OUT；DTR / RTS / DSR；复位与下载',
      '遥测：INA226 / INA228×2、VTREF、PWR_GOOD、端口故障；CSV',
      '本地：1.3″ OLED + 5 按键 + 蜂鸣器；宏/进度/故障提示',
      '系统：I²C GPIO 扩展、看门狗、默认安全态、心跳丢失策略']
for i,s in enumerate(auto):
    y=337+i*27
    b.append(f'<circle cx="635" cy="{y-5}" r="3.7" fill="{C["purple_stroke"]}"/>')
    b.append(text(649,y,s,14.0,450))
# safety strip
b.append(rect(30,568,1140,68,'#fef2f2','#dc2626',rx=11,sw=2))
b.append(text(48,595,'安全与互锁（硬件优先）',17,700,'#991b1b'))
b.append(text(48,619,'SOURCE: OFF / INT / EXT 三档机械开关；INT 与 EXT 不同时使能；目标自供电时只用 OFF/VTREF；默认 OFF；1.8V 输出不直接串 eFuse；蜂鸣器可配置静音。',13.7,400,C['ink']))
b.append(text(30,676,'本地显示与按键：PWR（通断/循环）、RST（复位脉冲）、BOOT（启动模式）、AUTO（运行宏）、MENU（页面）；蜂鸣器用于故障/宏完成提示。',13.2,400,C['muted']))
(OUT/'fig3b_power_automation.svg').write_text(svg(1200,700,'\n'.join(b)),encoding='utf-8')
print('written v0.3 figures')
