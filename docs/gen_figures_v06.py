from pathlib import Path
from textwrap import dedent
OUT=Path('out/figures'); OUT.mkdir(exist_ok=True)
FONT="'PingFang SC','Hiragino Sans GB','Heiti SC',sans-serif"
C={'ink':'#1f2937','muted':'#5b6573','line':'#94a3b8','blue_fill':'#e8f1f8','blue_stroke':'#1f4e79','orange_fill':'#fdebd8','orange_stroke':'#b35c00','teal_fill':'#e6f4f1','teal_stroke':'#0b5d57','yellow_fill':'#fff4d6','yellow_stroke':'#7a5a00','purple_fill':'#f3e8ff','purple_stroke':'#6d28d9','white':'#ffffff'}
def esc(s): return s.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
def rect(x,y,w,h,fill,stroke,rx=12,sw=2.2):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def text(x,y,s,size=18,weight=400,fill=None,anchor='start'):
    fill=fill or C['ink']
    return f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{esc(s)}</text>'
def lines(x,y,arr,size=16,lh=22,weight=400,fill=None,anchor='start'):
    return '\n'.join(text(x,y+i*lh,s,size,weight,fill,anchor) for i,s in enumerate(arr))
def arrow(points,color='#475569',sw=2.4,dash=None):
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

# ================= Figure 6A: dual PD priority =================
b=[]
b.append(text(30,38,'A · UDB-1 v0.6 主机输入：DATA C 支持 PD，并优先供电',24,700,C['teal_stroke']))
b.append(text(30,64,'双 USB-C PD sink（CH224K ×2）· LTC4417 三输入优先 PowerPath · LM5176 5–15V→5V/4A 升降压 · 5V fallback',14.8,400,C['muted']))
# edge inputs
b.append(rect(30,112,210,88,C['blue_fill'],C['blue_stroke'],rx=10,sw=2.0))
b.append(text(135,142,'J1 USB-C DATA+PD',17.5,700,C['blue_stroke'],'middle'))
b.append(lines(135,164,['USB2 D+/D− → GL852G','CC → CH224K #1','VBUS → LTC4417 V1/V3'],11.6,17,anchor='middle'))
b.append(rect(30,262,210,88,C['blue_fill'],C['blue_stroke'],rx=10,sw=2.0))
b.append(text(135,292,'J2 USB-C PD POWER',17.5,700,C['blue_stroke'],'middle'))
b.append(lines(135,314,['D+/D− NC','CC → CH224K #2','VBUS → LTC4417 V2'],11.6,17,anchor='middle'))
# PD sinks
b.append(rect(270,116,160,80,C['yellow_fill'],C['yellow_stroke'],rx=10,sw=1.8))
b.append(text(350,146,'CH224K #1',16.5,700,C['yellow_stroke'],'middle'))
b.append(text(350,168,'PD sink · 请求 15V/3A',12.2,400,C['ink'],'middle'))
b.append(rect(270,266,160,80,C['yellow_fill'],C['yellow_stroke'],rx=10,sw=1.8))
b.append(text(350,296,'CH224K #2',16.5,700,C['yellow_stroke'],'middle'))
b.append(text(350,318,'PD sink · 请求 15V/3A',12.2,400,C['ink'],'middle'))
b.append(arrow([(240,156),(270,156)]))
b.append(arrow([(240,306),(270,306)]))
# LTC4417
b.append(rect(490,104,370,315,C['orange_fill'],C['orange_stroke'],rx=11,sw=2.2))
b.append(text(675,140,'LTC4417 · 三输入优先 PowerPath',19,700,C['orange_stroke'],'middle'))
b.append(text(675,164,'外置 3× P-MOSFET · SSOP-24 · 2.5–36V',12.6,400,C['muted'],'middle'))
b.append(lines(510,197,['V1  DATA VBUS  9–20V   （优先 1）','V2  PD POWER VBUS  4.5–20V（优先 2）','V3  DATA VBUS  4.5–5.5V（优先 3 · 5V 兜底）'],14.2,26,fill=C['ink']))
b.append(text(675,306,'→ 输出 5–15V',17.5,700,C['orange_stroke'],'middle'))
b.append(lines(510,332,['UV/OV 窗口 + 256ms 有效判定','DATA 15V 合同 → 优先 DATA','DATA 仅 5V 且 PD POWER 在位 → PD POWER','PD POWER 不在位 → DATA 5V 兜底'],11.6,20,fill=C['muted']))
# INA / LM5176 / bus
b.append(rect(900,150,150,74,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.8))
b.append(text(975,181,'INA226',16.5,700,C['teal_stroke'],'middle'))
b.append(text(975,204,'输入 V/I/P · 10mΩ',12.0,400,C['muted'],'middle'))
b.append(rect(1090,140,175,92,C['yellow_fill'],C['yellow_stroke'],rx=10,sw=1.8))
b.append(text(1177,170,'LM5176',16.8,700,C['yellow_stroke'],'middle'))
b.append(lines(1177,193,['5–15V → 5V/4A','HTSSOP-28 + 4×N-MOS'],11.7,18,anchor='middle'))
b.append(rect(1310,140,190,92,C['yellow_fill'],C['yellow_stroke'],rx=10,sw=2.0))
b.append(text(1405,172,'5V / 4A 母线',16.8,700,C['yellow_stroke'],'middle'))
b.append(text(1405,196,'→ 15W 隔离 / 3.3V / 1.8V',11.8,400,C['muted'],'middle'))
b.append(arrow([(860,250),(880,200),(900,187)]))
b.append(arrow([(1050,187),(1090,187)]))
b.append(arrow([(1265,187),(1310,187)]))
# downstream
b.append(rect(1120,300,180,82,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.8))
b.append(text(1210,329,'15W 隔离 5V/3A',15,700,C['teal_stroke'],'middle'))
b.append(text(1210,352,'3kVrms 级 · 具体型号待定',11.6,400,C['muted'],'middle'))
b.append(rect(1320,300,180,82,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.8))
b.append(text(1410,329,'3.3V / 1.8V / AUX',15,700,C['teal_stroke'],'middle'))
b.append(text(1410,352,'目标供电与逻辑电源',11.6,400,C['muted'],'middle'))
b.append(arrow([(1405,232),(1405,270),(1300,270),(1300,300)]))
b.append(arrow([(1405,270),(1410,300)]))
# truth table
b.append(rect(490,460,370,160,'#ffffff',C['orange_stroke'],rx=9,sw=1.6))
b.append(text(675,490,'选源策略（硬件自动）',15,700,C['orange_stroke'],'middle'))
b.append(lines(510,518,['① DATA 9–20V PD → 用 DATA','② 否则 PD POWER 4.5–20V → 用 PD POWER','③ 否则 DATA 4.5–5.5V → 用 DATA 5V','④ 否则 OFF'],13.6,25,fill=C['ink']))
# RP2040 status
b.append(rect(900,455,310,110,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.8))
b.append(text(1055,486,'RP2040 / UDB-CTL',15,700,C['teal_stroke'],'middle'))
b.append(lines(1055,510,['读 VALID1/2/3 识别当前输入源','经 INA226 读输入 V/I/P','input.state 事件 / telemetry'],11.8,18,anchor='middle'))
b.append(arrow([(860,360),(880,470),(900,490)],color='#5b6573',sw=2.0,dash='6 4'))
b.append(arrow([(975,224),(975,430),(990,455)],color='#5b6573',sw=2.0,dash='6 4'))
# notes
b.append(line(30,660,1470,660,'#d7dee6',1.4))
b.append(text(30,690,'DATA 优先 = DATA 协商到 9–20V PD 时优先；若 DATA 只有 5V，则优先使用在位的 PD POWER（更高功率），PD POWER 不在位时才用 DATA 5V。',13,500,C['ink']))
b.append(text(30,716,'PD POWER 口可接受 5V/9V/12V/15V（CH224K 请求 15V）；5V-only 源不能触发高功率，但可作为兜底源。',12.4,400,C['muted']))
b.append(text(30,742,'5V/15V 输入由 LM5176 升降压；LTC4417 的 3 个 P-MOSFET、LM5176 的 4 个 N-MOSFET 均选 SO-8/DPAK 大封装；CH224K 为 SOP/ESSOP 类。',12.4,400,C['muted']))
b.append(text(30,768,'本图为 v0.6 修订方案；v0.5 的 15W 隔离、目标 1A/2A、自动量程、OLED/按键/蜂鸣器、全 USB-C/4 口 Hub 均保留。',11.8,400,C['muted']))
(OUT/'fig6a_host_power.svg').write_text(svg(1500,800,'\n'.join(b)),encoding='utf-8')
print('written fig6a')

# ================= Figure 6B: 160x110 floorplan =================
b=[]
b.append(text(30,38,'B · UDB-1 v0.6 160×110mm 顶层布局分区示意（手工焊接优先）',24,700,C['teal_stroke']))
b.append(text(30,64,'主机 45mm（双 USB-C PD 优先供电 + 隔离电源）· 目标侧 105mm · RP2040 Stamp · LQFP/SSOP/SOIC 大封装 · 连接器放宽',14.2,400,C['muted']))
BX,BY,BW,BH=80,160,1000,687.5
b.append(rect(BX,BY,BW,BH,'#fbfcfd','#17465a',rx=16,sw=3))
b.append(rect(BX+6,BY+6,361-BX-12,BH-12,C['blue_fill'],'none',rx=10,sw=0))
# barrier x=361 to 423.5 (45mm host + 10mm barrier)
b.append(f'<rect x="361" y="{BY}" width="62.5" height="{BH}" fill="#fdf1e4"/>')
b.append(line(361,BY,361,BY+BH,'#d69a5a',1.8,'6 5'))
b.append(line(423.5,BY,423.5,BY+BH,'#d69a5a',1.8,'6 5'))
b.append(text(392,720,'隔离带',12.5,700,C['orange_stroke'],'middle'))
b.append(text(392,738,'≥8mm',11.8,700,C['orange_stroke'],'middle'))
b.append(text(392,755,'无铜+开槽',10.5,400,C['orange_stroke'],'middle'))
# host connectors
for (yy,title,sub) in [(220,'J1 DATA+PD','USB2 → GL852G'),(610,'J2 PD POWER','D+/D− NC')]:
    b.append(rect(68,yy,28,76,'#dbeafe',C['blue_stroke'],rx=4,sw=2))
    b.append(text(108,yy+26,title,15.5,700,C['blue_stroke']))
    b.append(text(108,yy+48,sub,11.6,400,C['muted']))
# host blocks
b.append(rect(104,330,205,66,C['yellow_fill'],C['yellow_stroke'],rx=8,sw=1.7))
b.append(text(206,357,'CH224K ×2 · PD sink',14.5,700,C['yellow_stroke'],'middle'))
b.append(text(206,378,'保护 + LTC4417 / 3×P-MOS + INA226',10.8,400,C['muted'],'middle'))
b.append(rect(104,420,205,64,C['yellow_fill'],C['yellow_stroke'],rx=8,sw=1.7))
b.append(text(206,447,'LM5176 5V/4A buck-boost',14,700,C['yellow_stroke'],'middle'))
b.append(text(206,467,'5–15V 输入 · 外部 MOSFET/电感',10.5,400,C['muted'],'middle'))
b.append(rect(298,190,132,86,C['orange_fill'],C['orange_stroke'],rx=9,sw=1.9))
b.append(text(364,219,'ISOUSB211',15.5,700,C['orange_stroke'],'middle'))
b.append(lines(364,241,['USB 隔离中继器','HS / 5kVrms'],11.4,17,anchor='middle'))
b.append(rect(298,545,132,86,C['orange_fill'],C['orange_stroke'],rx=9,sw=1.9))
b.append(text(364,574,'15W 隔离模块',14.5,700,C['orange_stroke'],'middle'))
b.append(lines(364,596,['5V → 5V/3A','3kVrms · 型号待定'],11.2,17,anchor='middle'))
# target digital
b.append(rect(452,190,150,62,C['teal_fill'],C['teal_stroke'],rx=8,sw=1.8))
b.append(text(527,215,'GL852G',16,700,C['teal_stroke'],'middle'))
b.append(text(527,236,'4 口 HS Hub · SSOP-28',11.4,400,C['muted'],'middle'))
b.append(rect(452,265,170,72,C['teal_fill'],C['teal_stroke'],rx=8,sw=1.8))
b.append(text(537,290,'FT4232H',16,700,C['teal_stroke'],'middle'))
b.append(text(537,312,'LQFP-64 · JTAG/SWO/串口',10.6,400,C['muted'],'middle'))
b.append(rect(650,185,155,155,C['teal_fill'],C['teal_stroke'],rx=9,sw=2.0))
b.append(text(727,224,'RP2040',17,700,C['teal_stroke'],'middle'))
b.append(text(727,247,'Stamp 模块',15,700,C['teal_stroke'],'middle'))
b.append(lines(727,272,['25.4×25.4mm，预焊','USB 引出 · 8MB Flash','2×UART/SPI/I²C'],10.8,17,anchor='middle'))
b.append(rect(452,350,136,52,C['teal_fill'],C['teal_stroke'],rx=8,sw=1.8))
b.append(text(520,372,'MCP23017 ×2',14,700,C['teal_stroke'],'middle'))
b.append(text(520,391,'SOIC-28 · 慢速 I/O',10.5,400,C['muted'],'middle'))
b.append(rect(610,355,215,76,C['teal_fill'],C['teal_stroke'],rx=8,sw=1.8))
b.append(text(717,380,'自动量程输入级',14.5,700,C['teal_stroke'],'middle'))
b.append(text(717,401,'1Ω/10mΩ + INA228×2 + 比较器',10.8,400,C['muted'],'middle'))
b.append(rect(452,465,200,66,C['yellow_fill'],C['yellow_stroke'],rx=8,sw=1.8))
b.append(text(552,491,'目标供电 / 保护',14.5,700,C['yellow_stroke'],'middle'))
b.append(text(552,512,'eFuse 2A · TPS22918×3 · INA226',10.5,400,C['muted'],'middle'))
b.append(rect(830,190,180,78,C['purple_fill'],C['purple_stroke'],rx=8,sw=1.8))
b.append(text(920,220,'1.3″ OLED',16,700,C['purple_stroke'],'middle'))
b.append(text(920,242,'顶面 · I²C · 128×64',11.2,400,C['muted'],'middle'))
b.append(rect(830,280,180,48,C['purple_fill'],C['purple_stroke'],rx=8,sw=1.8))
b.append(text(920,310,'5 按键 + 蜂鸣器',14.5,700,C['purple_stroke'],'middle'))
# top connectors and labels
top_conns=[(448,206,'JTAG 20-pin','2.54mm'),(670,87,'SWD 10','1.27mm'),(773,62,'SWD 4','1×4'),(851,50,'TRIG','1×3'),(917,112,'2× 隔离 USB-C','DFP · 5V/500mA')]
for x,w,lab,sub in top_conns:
    if lab.startswith('2×'):
        b.append(rect(x,152,51,19,'#dbeafe',C['blue_stroke'],rx=4,sw=1.7))
        b.append(rect(x+61,152,51,19,'#dbeafe',C['blue_stroke'],rx=4,sw=1.7))
    else:
        b.append(rect(x,152,w,19,'#dbeafe',C['blue_stroke'],rx=4,sw=1.7))
    cx=x+w/2
    b.append(text(cx,133,lab,14.2,700,C['blue_stroke'],'middle'))
    b.append(text(cx,116,sub,11.0,400,C['muted'],'middle'))
# bottom connectors
bot_conns=[(438,127,'UART0','TTL 1×8'),(580,127,'UART1','TTL 1×8'),(722,95,'目标控制','2×6'),(832,159,'扩展口','2×10'),(1006,62,'目标电源','2-pin 5.08')]
for x,w,lab,sub in bot_conns:
    b.append(rect(x,828.5,w,19,'#dbeafe',C['blue_stroke'],rx=4,sw=1.7))
    cx=x+w/2
    b.append(text(cx,875,lab,13.5,700,C['blue_stroke'],'middle'))
    b.append(text(cx,893,sub,11.0,400,C['muted'],'middle'))
# right connectors
b.append(rect(1065,180,17,194,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
b.append(rect(1065,398,17,93,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
ban_y=[530,592.5,655,717.5,780]
ban_lab=['EXT IN+','EXT IN−','EXT OUT+','EXT OUT−','GND']
for yy,lab in zip(ban_y,ban_lab):
    b.append(f'<circle cx="1088" cy="{yy}" r="11" fill="#fff7df" stroke="{C["yellow_stroke"]}" stroke-width="2"/>')
    b.append(text(1104,yy+4,lab,12.6,400,C['ink']))
b.append(text(1100,250,'RS232 DB9',14.5,700,C['blue_stroke']))
b.append(text(1100,268,'公头 DTE · 全 9 线',11.2,400,C['muted']))
b.append(text(1100,452,'RS485 3-pin',14.5,700,C['blue_stroke']))
b.append(text(1100,470,'A / B / GND',11.2,400,C['muted']))
b.append(text(1104,840,'外部供电 4mm ×5',13.2,700,C['yellow_stroke']))
b.append(text(1104,858,'IN± / OUT± / GND · 10mm 间距',10.8,400,C['muted']))
# legend and footer
b.append(line(30,950,1470,950,'#d7dee6',1.4))
b.append(text(30,978,'配色：蓝=接口/数字；橙=隔离；黄=电源/测量；紫=UI。连接器按便于手工焊/接线放宽：TTL UART 1×8、SWD 4-pin 1×4、4mm 香蕉约 10mm 间距。',12.2,400,C['muted']))
b.append(text(30,1000,'主 IC：FT4232H LQFP-64、GL852G SSOP-28、MCP23017 SOIC-28、LTC4417 SSOP-24、LM5176 HTSSOP-28、CH224K SOP/ESSOP；RP2040 用预焊 Stamp 模块。',11.8,400,C['muted']))
b.append(text(30,1022,'UDB-1 v0.6 修订基线 · 160×110mm · 6 层 · 界面/安装孔与结构配合待最终评审',11.6,500,C['teal_stroke']))
(OUT/'fig6b_floorplan_160x110.svg').write_text(svg(1500,1040,'\n'.join(b)),encoding='utf-8')
print('written fig6b')
