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


# ================= Figure 7A: corrected priority + isolation =================
b=[]
b.append(text(30,38,'A · UDB-1 v0.7 修正：双 C 输入、LTC4359 理想二极管 + 比较器优先 + 隔离遥测',22,700,C['teal_stroke']))
b.append(text(30,64,'取消 LTC4417 三窗口；DATA 常开理想二极管；PD POWER 背靠背 N-MOS 由比较器控制；U33/比较器经 ISO1540/ISO7741 隔离到 RP2040',14.0,400,C['muted']))
# inputs
b.append(rect(30,110,190,76,C['blue_fill'],C['blue_stroke'],rx=9,sw=1.8))
b.append(text(125,137,'J1 DATA+PD',15.5,700,C['blue_stroke'],'middle'))
b.append(text(125,158,'USB2 → GL852G',11.4,400,C['muted'],'middle'))
b.append(rect(30,225,190,76,C['blue_fill'],C['blue_stroke'],rx=9,sw=1.8))
b.append(text(125,252,'J2 PD POWER',15.5,700,C['blue_stroke'],'middle'))
b.append(text(125,273,'D+/D− NC',11.4,400,C['muted'],'middle'))
b.append(rect(250,110,140,76,C['yellow_fill'],C['yellow_stroke'],rx=9,sw=1.7))
b.append(text(320,137,'CH224K #1',14.5,700,C['yellow_stroke'],'middle'))
b.append(text(320,158,'PD sink',11.4,400,C['muted'],'middle'))
b.append(rect(250,225,140,76,C['yellow_fill'],C['yellow_stroke'],rx=9,sw=1.7))
b.append(text(320,252,'CH224K #2',14.5,700,C['yellow_stroke'],'middle'))
b.append(text(320,273,'PD sink',11.4,400,C['muted'],'middle'))
# power paths
b.append(rect(450,95,235,105,'#fff8e8',C['yellow_stroke'],rx=9,sw=1.9))
b.append(text(567,123,'DATA 路径',15.5,700,C['yellow_stroke'],'middle'))
b.append(text(567,146,'LTC4359 #1 + N-MOS',13.0,700,C['ink'],'middle'))
b.append(lines(567,167,['理想二极管，常开','VBUS → 公共 5–15V'],11.2,17,anchor='middle'))
b.append(rect(450,220,235,120,'#fff8e8',C['yellow_stroke'],rx=9,sw=1.9))
b.append(text(567,248,'PD POWER 路径',15.5,700,C['yellow_stroke'],'middle'))
b.append(text(567,270,'LTC4359 #2 + 背靠背 N-MOS',12.0,700,C['ink'],'middle'))
b.append(lines(567,292,['SHDN 控制：默认使能','比较器可关断 → 双向阻断'],11.0,17,anchor='middle'))
b.append(arrow([(220,148),(450,148)]))
b.append(arrow([(220,263),(450,263)]))
# comparator
b.append(rect(720,88,265,150,'#f3e8ff',C['purple_stroke'],rx=9,sw=1.9))
b.append(text(852,114,'LM339 + 3.3V 基准',14.5,700,C['purple_stroke'],'middle'))
b.append(lines(740,137,['C1 DATA<8.5V（→ 允许 PD POWER）','C2 PD POWER>4.5V','C3 DATA>4.5V','C4 PD POWER>8.5V'],11.0,19))
b.append(rect(720,258,120,46,C['purple_fill'],C['purple_stroke'],rx=7,sw=1.6))
b.append(text(780,286,'C1 AND C2',12.5,700,C['purple_stroke'],'middle'))
b.append(arrow([(670,263),(720,280)],color='#6d28d9',sw=2.0))
b.append(arrow([(840,281),(785,281)],color='#6d28d9',sw=1.8))
b.append(arrow([(780,258),(780,225),(684,190)],color='#6d28d9',sw=2.0))
# common bus / INA / buck
b.append(rect(720,335,250,75,C['yellow_fill'],C['yellow_stroke'],rx=9,sw=2.0))
b.append(text(845,364,'公共输入 5–15V',15,700,C['yellow_stroke'],'middle'))
b.append(text(845,385,'两路理想二极管 OR',11.2,400,C['muted'],'middle'))
b.append(rect(1000,335,130,75,C['teal_fill'],C['teal_stroke'],rx=8,sw=1.7))
b.append(text(1065,361,'U33 INA226',13,700,C['teal_stroke'],'middle'))
b.append(text(1065,382,'输入 V/I/P',10.8,400,C['muted'],'middle'))
b.append(rect(1160,330,175,85,C['yellow_fill'],C['yellow_stroke'],rx=8,sw=1.8))
b.append(text(1247,357,'LM5176',14.5,700,C['yellow_stroke'],'middle'))
b.append(lines(1247,378,['5–15V→5V/4A','HTSSOP-28 + 外部 MOSFET'],10.8,17,anchor='middle'))
b.append(rect(1380,345,100,60,C['yellow_fill'],C['yellow_stroke'],rx=8,sw=1.8))
b.append(text(1430,370,'5V/4A',12.5,700,C['yellow_stroke'],'middle'))
b.append(text(1430,388,'母线',11.0,400,C['muted'],'middle'))
b.append(arrow([(670,170),(690,190),(720,365)]))
b.append(arrow([(670,278),(700,290),(720,365)]))
b.append(arrow([(970,372),(1000,372)]))
b.append(arrow([(1130,372),(1160,372)]))
b.append(arrow([(1335,372),(1380,372)]))
b.append(text(780,335,'',1))
# bootstrap note
b.append(text(720,432,'PD POWER 路径默认使能：上电时 SHDN 内部上拉，确保 PD 供电可启动；3.3V 建立后比较器接管。',11.2,400,C['muted']))
# isolation row
b.append(rect(700,455,690,95,'#ffffff',C['orange_stroke'],rx=8,sw=1.6))
b.append(text(1045,482,'隔离遥测与供电',13.5,700,C['orange_stroke'],'middle'))
b.append(lines(720,500,['U33 I²C → ISO1540 → RP2040 I²C0；C1–C4 → ISO7741 → RP2040 GPIO','主机侧 3.3V LDO（5V 母线）供 U33/比较器/ISO 侧1；隔离侧 3.3V 供 RP2040/ISO 侧2'],11.0,18))
b.append(arrow([(1065,410),(1065,455)],color='#0b5d57',sw=1.8))
# truth table
b.append(rect(450,565,430,150,'#ffffff',C['orange_stroke'],rx=9,sw=1.6))
b.append(text(665,592,'选源规则（DATA 优先 + 5V 兜底）',14.5,700,C['orange_stroke'],'middle'))
b.append(lines(470,618,['① DATA ≥8.5V → 用 DATA（PD 已协商）','② DATA <8.5V 且 PD POWER >4.5V → 用 PD POWER','③ DATA 4.5–8.5V 且 PD POWER 不在位 → 用 DATA 5V','④ 否则 OFF'],12.2,22))
# notes right
b.append(rect(930,565,420,150,'#fff7e0','#b98500',rx=9,sw=1.5))
b.append(text(1140,592,'必须同时修正的两点',13.5,700,'#8a6500','middle'))
b.append(lines(950,618,['• ISOUSB211 上游 VBUS1/VCC1 改由 5V 母线供电','  （4.25–5.5V），禁止直接接 J1 的 15V','• ISO1540/ISO7741 与主机 3.3V LDO 均跨隔离带','  布置，creepage 与 ISOUSB211 同等要求'],11.2,20))
# footer
b.append(line(30,750,1470,750,'#d7dee6',1.4))
b.append(text(30,778,'与 v0.6 的差异：LTC4417 三窗口 + 3×P-MOS 取消；改用 LTC4359 ×2 + 3×N-MOS + LM339 + 74LVC1G08 + ISO1540 + ISO7741 + 主机 3.3V LDO；无 256ms 有效判定窗口。',12.2,400,C['muted']))
b.append(text(30,802,'v0.7 修正基线 · 160×110mm 不变 · 目标 1A/2A / 15W 隔离 / 自动量程不变 · 4×USB-C 全 C 不变 · 主 IC 封装策略不变',11.6,400,C['muted']))
(OUT/'fig7a_input_power_isolated.svg').write_text(svg(1500,830,'\n'.join(b)),encoding='utf-8')
print('written fig7a')
