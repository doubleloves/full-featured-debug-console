from pathlib import Path
from textwrap import dedent
OUT=Path('out/figures'); OUT.mkdir(exist_ok=True)
FONT="'PingFang SC','Hiragino Sans GB','Heiti SC',sans-serif"
C={'ink':'#1f2937','muted':'#5b6573','line':'#94a3b8','blue_fill':'#e8f1f8','blue_stroke':'#1f4e79','orange_fill':'#fdebd8','orange_stroke':'#b35c00','teal_fill':'#e6f4f1','teal_stroke':'#0b5d57','yellow_fill':'#fff4d6','yellow_stroke':'#7a5a00','purple_fill':'#f3e8ff','purple_stroke':'#6d28d9','white':'#ffffff','gray_fill':'#f6f8fa'}
def esc(s): return s.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
def rect(x,y,w,h,fill,stroke,rx=10,sw=2.0,dash=None):
    d=f' stroke-dasharray="{dash}"' if dash else ''
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>'
def text(x,y,s,size=18,weight=400,fill=None,anchor='start'):
    fill=fill or C['ink']
    return f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{esc(s)}</text>'
def lines(x,y,arr,size=16,lh=22,weight=400,fill=None,anchor='start'):
    return '\n'.join(text(x,y+i*lh,s,size,weight,fill,anchor) for i,s in enumerate(arr))
def line(x1,y1,x2,y2,color=None,sw=2,dash=None):
    color=color or C['line']; d=f' stroke-dasharray="{dash}"' if dash else ''
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}"{d}/>'
def svg(w,h,body):
    return dedent(f'''\
    <svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
    <defs><pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="8" height="8" fill="#fff3e4"/><line x1="0" y1="0" x2="0" y2="8" stroke="#e6b98b" stroke-width="2"/></pattern></defs>
    <rect width="{w}" height="{h}" fill="#ffffff"/>
    {body}
    </svg>
    ''')
b=[]
# title
b.append(text(30,38,'A · UDB-1 v0.5 150×100mm 顶层布局分区示意',24,700,C['teal_stroke']))
b.append(text(30,64,'全 USB-C · 4 口 Hub · 2× 隔离 USB-C · 目标 1A/2A · 自动量程 · OLED/按键/蜂鸣器（概念稿，非最终机械图）',14.6,400,C['muted']))
# board and zones
BX,BY,BW,BH=100,150,960,640
b.append(rect(BX,BY,BW,BH,'#fbfcfd','#17465a',rx=16,sw=3))
b.append(rect(BX+6,BY+6,362-6,BH-12,C['blue_fill'],'none',rx=10,sw=0))
# barrier
b.append(f'<rect x="{368}" y="{BY}" width="64" height="{BH}" fill="#fdf1e4"/>')
b.append(line(368,BY,368,BY+BH,'#d69a5a',1.8,'6 5'))
b.append(line(432,BY,432,BY+BH,'#d69a5a',1.8,'6 5'))
# rotated barrier text (approx vertical)
# compact barrier label low in band
b.append(text(400,676,'隔离带',13.0,700,C['orange_stroke'],'middle'))
b.append(text(400,694,'≥8mm',12.2,700,C['orange_stroke'],'middle'))
b.append(text(400,712,'无铜+开槽',11.0,400,C['orange_stroke'],'middle'))
# host connectors on left edge
for (yy,title,sub) in [(222,'USB-C DATA','PC · USB 2.0 + 5V'),(600,'USB-C PD POWER','PD 3.0 · 15V/3A')]:
    b.append(rect(88,yy,26,72,'#dbeafe',C['blue_stroke'],rx=4,sw=2))
    b.append(text(126,yy+25,title,16.5,700,C['blue_stroke']))
    b.append(text(126,yy+48,sub,12.8,400,C['muted']))
# host blocks
b.append(rect(126,290,210,66,'#fffaf0',C['yellow_stroke'],rx=9,sw=1.8))
b.append(text(231,318,'输入保护 / ORing',16,700,C['yellow_stroke'],'middle'))
b.append(text(231,339,'TVS / PTC / 理想二极管',12.5,400,C['ink'],'middle'))
b.append(rect(126,405,96,64,'#fffaf0',C['yellow_stroke'],rx=9,sw=1.8))
b.append(text(174,431,'PD sink',15,700,C['yellow_stroke'],'middle'))
b.append(text(174,451,'15V/3A 协商',12,400,C['ink'],'middle'))
b.append(rect(230,405,106,64,'#fffaf0',C['yellow_stroke'],rx=9,sw=1.8))
b.append(text(283,428,'5V / 4A',15.5,700,C['yellow_stroke'],'middle'))
b.append(text(283,451,'η≥0.90 中间母线',11.6,400,C['ink'],'middle'))
# ISOUSB and 15W straddle barrier
b.append(rect(332,200,132,92,C['orange_fill'],C['orange_stroke'],rx=10,sw=2.0))
b.append(text(398,227,'ISOUSB211',15.8,700,C['orange_stroke'],'middle'))
b.append(lines(398,248,['USB 隔离中继器','HS 480Mbps / 5kVrms'],11.8,18,anchor='middle'))
b.append(rect(330,520,136,92,C['orange_fill'],C['orange_stroke'],rx=10,sw=2.0))
b.append(text(398,548,'15W 隔离模块',15.2,700,C['orange_stroke'],'middle'))
b.append(lines(398,568,['5V → 5V/3A','3kVrms · 型号待定'],11.8,18,anchor='middle'))
# target digital blocks
b.append(rect(475,186,150,68,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.9))
b.append(text(550,211,'TUSB2514B',16,700,C['teal_stroke'],'middle'))
b.append(text(550,233,'4 口 HS Hub · 36-VQFN',12.2,400,C['muted'],'middle'))
b.append(rect(470,280,163,76,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.9))
b.append(text(551,305,'FT4232H',16,700,C['teal_stroke'],'middle'))
b.append(text(551,327,'JTAG / SWO / RS232 / RS485',11.8,400,C['muted'],'middle'))
b.append(rect(650,278,160,78,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.9))
b.append(text(730,303,'RP2040',16,700,C['teal_stroke'],'middle'))
b.append(text(730,325,'SWD / TTL / SPI / I²C / 自动化',11.8,400,C['muted'],'middle'))
b.append(rect(470,382,150,52,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.8))
b.append(text(545,404,'MCP23017 ×2',14.5,700,C['teal_stroke'],'middle'))
b.append(text(545,422,'I²C GPIO 扩展',11.5,400,C['muted'],'middle'))
b.append(rect(650,382,205,76,C['teal_fill'],C['teal_stroke'],rx=9,sw=1.8))
b.append(text(752,406,'自动量程输入级',15,700,C['teal_stroke'],'middle'))
b.append(text(752,429,'1Ω/10mΩ + INA228×2 + 比较器',11.8,400,C['muted'],'middle'))
b.append(rect(470,488,210,82,'#fff8e8',C['yellow_stroke'],rx=9,sw=1.8))
b.append(text(575,514,'目标供电 / 保护',15,700,C['yellow_stroke'],'middle'))
b.append(text(575,536,'eFuse 2A · TPS22918 ×3 · INA226',11.8,400,C['muted'],'middle'))
# UI and right-side blocks
b.append(rect(850,170,155,64,C['purple_fill'],C['purple_stroke'],rx=9,sw=1.8))
b.append(text(927,197,'1.3″ OLED',15,700,C['purple_stroke'],'middle'))
b.append(text(927,216,'128×64 · I²C · 顶面',11.2,400,C['muted'],'middle'))
b.append(rect(850,248,155,44,C['purple_fill'],C['purple_stroke'],rx=9,sw=1.8))
b.append(text(927,276,'5 按键 + 蜂鸣器',14,700,C['purple_stroke'],'middle'))
b.append(rect(852,327,153,62,'#eef7f5',C['teal_stroke'],rx=9,sw=1.6))
b.append(text(928,353,'TRSF3243E / THVD1426',13.0,700,C['teal_stroke'],'middle'))
b.append(text(928,373,'RS232 全 9 线 / RS485',11.3,400,C['muted'],'middle'))
# target edge connectors (blocks inside board edge)
# top edge
top_conns=[(450,200,'JTAG 20-pin','20-pin 2.54'),(658,90,'SWD 10','1.27mm'),(756,30,'SWD 4','2×2 2.54'),(794,46,'TRIG','1×3'),(848,120,'2× 隔离 USB-C','DFP · 5V/500mA')]
# adjust: widths in px; positions carefully
# We'll draw a second pass with explicit coordinates to avoid overlap.
for x,w,lab,sub in top_conns:
    if lab.startswith('2×'):
        b.append(rect(x,152,55,18,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
        b.append(rect(x+65,152,55,18,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
    else:
        b.append(rect(x,152,w,18,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
# bottom edge
bot_conns=[(456,62,'UART0','TTL 2×4'),(532,62,'UART1','TTL 2×4'),(608,100,'目标控制','2×6 2.54'),(722,160,'扩展口','2×10 2.54'),(896,70,'目标电源','2-pin 5.08')]
for x,w,lab,sub in bot_conns:
    b.append(rect(x,760,w,18,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
# right edge: DB9, RS485, bananas
# DB9 block
b.append(rect(1044,184,17,200,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
# RS485 block
b.append(rect(1044,400,17,95,'#dbeafe',C['blue_stroke'],rx=4,sw=1.8))
# banana posts
ban_y=[530,568,606,644,682]
ban_lab=['EXT IN+','EXT IN−','EXT OUT+','EXT OUT−','GND']
for yy,lab in zip(ban_y,ban_lab):
    b.append(f'<circle cx="1066" cy="{yy}" r="11" fill="#fff7df" stroke="{C["yellow_stroke"]}" stroke-width="2"/>')
    b.append(text(1082,yy+4,lab,12.2,400,C['ink']))
# top connector labels above board
for (x,w,lab,sub) in top_conns:
    cx=x+w/2
    b.append(text(cx,132,lab,13.0,700,C['blue_stroke'],'middle'))
    b.append(text(cx,116,sub,10.6,400,C['muted'],'middle'))
# bottom labels below board
for (x,w,lab,sub) in bot_conns:
    cx=x+w/2
    b.append(text(cx,800,lab,12.8,700,C['blue_stroke'],'middle'))
    b.append(text(cx,818,sub,10.4,400,C['muted'],'middle'))
# right labels
b.append(text(1080,250,'RS232 DB9',14,700,C['blue_stroke']))
b.append(text(1080,267,'公头 DTE · 全 9 线',11.2,400,C['muted']))
b.append(text(1080,452,'RS485 3-pin',14,700,C['blue_stroke']))
b.append(text(1080,469,'A / B / GND',11.2,400,C['muted']))
b.append(text(1080,708,'外部供电 4mm ×5',13.5,700,C['yellow_stroke']))
b.append(text(1080,726,'IN± / OUT± / GND 自动量程',11.2,400,C['muted']))
# legend bottom
b.append(line(100,885,1450,885,'#d7dee6',1.5))
b.append(text(100,912,'配色：蓝=接口/数字；橙=隔离；黄=电源/测量；紫=UI。连接器尺寸按紧凑封装核算：TTL UART 2×4、SWD 4-pin 2×2、香蕉座约 9mm 间距。',12.0,400,C['muted']))
b.append(text(100,936,'本图为 150×100mm 顶层概念布局；最终连接器位置、伸出量、禁布区与安装孔（4×M3）由结构/DFM 评审确定；隔离带内除 ISOUSB211/15W 模块外禁止走线铺铜。',11.6,400,C['muted']))
b.append(text(100,960,'UDB-1 v0.5 · Detailed Design Baseline · 150×100mm · 6 层 · 顶面高度目标 <28mm',11.6,500,C['teal_stroke']))
(OUT/'fig5a_floorplan.svg').write_text(svg(1500,990,'\n'.join(b)),encoding='utf-8')
print('written fig5a_floorplan')
