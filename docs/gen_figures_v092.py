from pathlib import Path
OUT=Path('out/figures'); OUT.mkdir(exist_ok=True)
FONT="'Helvetica Neue','PingFang SC','Hiragino Sans GB',Arial,sans-serif"
C={'ink':'#1f2937','muted':'#5b6573','line':'#94a3b8','teal':'#0b4f5c','teal2':'#0b5d57','blue':'#e8f1f8','blue_s':'#1f4e79','orange':'#fdf1e4','orange_s':'#b35c00','green':'#e6f4f1','green_s':'#0b5d57','red':'#b91c1c'}
def esc(s): return s.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
def rect(x,y,w,h,fill,stroke='none',rx=0,sw=0,dash=None,opacity=1):
    d=f' stroke-dasharray="{dash}"' if dash else ''
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" opacity="{opacity}"{d}/>'
def text(x,y,s,size=15,weight=400,fill=None,anchor='start'):
    fill=fill or C['ink']
    return f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{esc(s)}</text>'
def line(x1,y1,x2,y2,color=None,sw=2,dash=None):
    color=color or C['line']; d=f' stroke-dasharray="{dash}"' if dash else ''
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}"{d}/>'
def circle(cx,cy,r,fill='none',stroke=None,sw=2,dash=None):
    stroke=stroke or C['line']; d=f' stroke-dasharray="{dash}"' if dash else ''
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>'
def arrow(x1,y1,x2,y2,color=None,sw=2):
    color=color or C['muted']
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}" marker-start="url(#a)" marker-end="url(#a)"/>'
b=[]
b.append('<defs><marker id="a" markerWidth="8" markerHeight="8" refX="4" refY="4" orient="auto"><path d="M1,1 L7,4 L1,7" fill="none" stroke="#5b6573" stroke-width="1.4"/></marker></defs>')
b.append(rect(0,0,1600,1180,'#ffffff'))
b.append(text(70,52,'UDB-1 v0.9.2 机械接口（顶层概念）',27,700,C['teal']))
b.append(text(70,82,'4×M3 定位孔优先：中心距边 8mm、孔距 164×104mm；右侧 5×4mm 香蕉改 3+2 两排；180×120mm',16,500,C['muted']))
# board
BX,BY,BW,BH=170,170,1260,840
b.append(rect(BX,BY,BW,BH,'#ffffff','#17465a',rx=10,sw=3))
# zones
host_w=58*7; iso_w=10*7
b.append(rect(BX+3,BY+3,host_w-3,BH-6,C['blue'],'none'))
b.append(rect(BX+host_w,BY+3,iso_w,BH-6,C['orange'],'none'))
b.append(rect(BX+host_w+iso_w,BY+3,BW-host_w-iso_w-3,BH-6,'#f8fbfa','none'))
b.append(line(BX+host_w,BY,BX+host_w,BY+BH,C['orange_s'],2,'8 6'))
b.append(line(BX+host_w+iso_w,BY,BX+host_w+iso_w,BY+BH,C['orange_s'],2,'8 6'))
b.append(text(BX+20,BY+35,'HOST 58mm',15,700,C['blue_s']))
b.append(text(BX+host_w+iso_w+18,BY+35,'TARGET 112mm',15,700,C['teal2']))
b.append(text(BX+host_w+iso_w/2,BY+BH/2,'ISO 10mm',13,700,C['orange_s'],'middle'))
# hole pattern
hole_r=11.2; keep_r=24.5
holes=[(BX+56,BY+56),(BX+BW-56,BY+56),(BX+56,BY+BH-56),(BX+BW-56,BY+BH-56)]
for hx,hy in holes:
    b.append(circle(hx,hy,keep_r,'none',C['orange_s'],2,'6 4'))
    b.append(circle(hx,hy,hole_r,'#ffffff','#1f2937',3))
    b.append(line(hx-18,hy,hx+18,hy,'#1f2937',1.5))
    b.append(line(hx,hy-18,hx,hy+18,'#1f2937',1.5))
# dimension: overall width/height
b.append(arrow(BX,120,BX+BW,120)); b.append(text(BX+BW/2,110,'180 mm',15,600,C['muted'],'middle'))
b.append(arrow(125,BY,125,BY+BH)); b.append(text(110,BY+BH/2,'120 mm',15,600,C['muted'],'middle'))
# hole pitch dimensions
yb=BY+BH+50
b.append(arrow(holes[0][0],yb,holes[1][0],yb)); b.append(text((holes[0][0]+holes[1][0])/2,yb+20,'164 mm（孔中心距）',14,600,C['muted'],'middle'))
xr=BX+BW+55
b.append(arrow(xr,holes[0][1],xr,holes[2][1])); b.append(text(xr+18,(holes[0][1]+holes[2][1])/2,'104 mm',14,600,C['muted']))
# edge offset note
b.append(text(BX+6,BY-12,'孔中心距边 8mm',12,600,C['orange_s']))
# connector helper
def block(x,y,w,h,label,sub=None,fill='#dbeafe',stroke='#1f4e79',fs=11,label_y=None,lw=None):
    out=[rect(x,y,w,h,fill,stroke,rx=4,sw=1.8)]
    out.append(text(x+w/2, label_y if label_y else y+h/2+4, label, fs, 700, stroke, 'middle'))
    if sub: out.append(text(x+w/2, (label_y if label_y else y+h/2+4)+14, sub, 8.5, 400, C['muted'], 'middle'))
    return out
# top edge connectors
y=BY; x=BX+host_w+iso_w+16
for w,lab in [(33*7,'JTAG 20'),(14*7,'SWD10'),(10*7,'SWD4'),(8*7,'TRIG'),(18*7,'2×隔离 USB-C')]:
    b+=block(x,y,w,15,lab,fill='#dbeafe',stroke='#1f4e79',fs=10,label_y=y-7)
    x+=w+9
# left usb-c
b.append(rect(BX-2,BY+160,10,18*7,'#dbeafe','#1f4e79',rx=3,sw=1.8))
b.append(rect(BX-2,BY+530,10,18*7,'#dbeafe','#1f4e79',rx=3,sw=1.8))
b.append(text(BX+16,BY+222,'J1 DATA+PD',12,600,C['blue_s']))
b.append(text(BX+16,BY+592,'J2 PD POWER',12,600,C['blue_s']))
# right edge DB9 / 5-pin / bananas
xr0=BX+BW-10*7
b+=block(xr0,BY+25*7,10*7,31*7,'DB9','RS232',fill='#dbeafe',stroke='#1f4e79',fs=11)
b+=block(xr0,BY+58*7,10*7,25*7,'5-pin','RS485/422',fill='#dbeafe',stroke='#1f4e79',fs=11)
# banana cluster: x right 30mm, y top 84..104mm
cl_x=BX+BW-30*7; cl_y=BY+84*7; cl_w=30*7; cl_h=20*7
b.append(rect(cl_x,cl_y,cl_w,cl_h,'#fff7df','#7a5a00',rx=8,sw=2,dash='6 4'))
# 3+2 jacks
cols3=[cl_x+30,cl_x+cl_w/2,cl_x+cl_w-30]
top_y=cl_y+cl_h*0.28; bot_y=cl_y+cl_h*0.72
for i,cx in enumerate(cols3):
    b.append(circle(cx,top_y,14,'#ffffff','#7a5a00',2))
    b.append(text(cx,top_y+4,['IN+','IN−','GND'][i],9,700,'#7a5a00','middle'))
for i,cx in enumerate([cols3[1]-25,cols3[1]+25]):
    b.append(circle(cx,bot_y,14,'#ffffff','#7a5a00',2))
    b.append(text(cx,bot_y+4,['OUT+','OUT−'][i],9,700,'#7a5a00','middle'))
b.append(text(cl_x-8,cl_y-12,'5×4mm 香蕉 3+2：IN± / OUT± / GND',11,700,'#7a5a00','end'))
# bottom connectors
y=BY+BH-15; x=BX+host_w+iso_w+16
for w,lab in [(20.3*7,'TTL0 1×8'),(20.3*7,'TTL1 1×8'),(15.2*7,'目标控制'),(25.4*7,'扩展 2×10'),(10*7,'目标电源')]:
    b+=block(x,y,w,15,lab,fill='#dbeafe',stroke='#1f4e79',fs=10,label_y=y+35)
    x+=w+6
# display + keys (zone concept)
dx,dy,dw,dh=BX+host_w+iso_w+52*7, BY+30*7, 47*7, 36*7
b.append(rect(dx,dy,dw,dh,'#f3e8ff','#6d28d9',rx=8,sw=2))
b.append(text(dx+dw/2,dy+dh/2-6,'2.0″ TFT',16,700,'#6d28d9','middle'))
b.append(text(dx+dw/2,dy+dh/2+18,'约 47×36mm 横放',11,500,'#6d28d9','middle'))
for i in range(5):
    kx=dx+i*(dw/5)+4; kw=dw/5-8
    b.append(rect(kx,dy+dh+18,kw,40,'#ede9fe','#6d28d9',rx=5,sw=1.5))
    b.append(text(kx+kw/2,dy+dh+44,['PWR','RST','BOOT','AUTO','MENU'][i],8.5,600,'#6d28d9','middle'))
b.append(text(dx,dy-12,'2.0″ TFT 螺柱加高（H=10mm 默认）；5 键在屏外',11,600,'#6d28d9'))
# display standoffs 4x M2.5 at module corners
for sx,sy in [(dx+30,dy+30),(dx+dw-30,dy+30),(dx+30,dy+dh-30),(dx+dw-30,dy+dh-30)]:
    b.append(circle(sx,sy,8,'#fef3c7','#92400e',2))
    b.append(circle(sx,sy,3,'#92400e'))
b.append(text(dx+dw/2,dy+dh-28,'4×M2.5 铜柱 + 屏下可布器件（≤8mm）',9.5,600,'#5b21b6','middle'))
# hole callout
b.append(text(70,1102,'4×M3 定位孔：Ø3.2 成品孔 / Ø7 禁布（暂定 NPTH）',12,600,C['orange_s']))
# footer
b.append(text(70,1140,'连接器位置为区域示意；4×M3 孔中心不变；2.0″ TFT 由 4×M2.5 铜柱抬高（H=10mm 默认），屏下可布低矮器件，5 键仍在屏外；最终 MPN/伸出量随 PCB 结构图冻结。',12,400,C['muted']))
svg=f'''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1180" viewBox="0 0 1600 1180">
{chr(10).join(b)}
</svg>'''
(OUT/'fig9b_mechanical_180x120.svg').write_text(svg,encoding='utf-8')
print('written fig9b')

# ================= Side view: raised TFT on standoffs =================
b=[]
b.append(rect(0,0,1600,950,'#ffffff'))
b.append(text(70,62,'2.0″ TFT 螺柱加高（侧视概念）：屏下区域释放为器件区',27,700,C['teal']))
b.append(text(70,95,'H=10mm 默认（8–15mm 可调）；屏下器件 ≤8mm；铜柱 4×M2.5；4×M3 板角定位孔不变',16,500,C['muted']))
# enclosure top line
b.append(line(160,440,1450,440,'#64748b',3,'12 8'))
b.append(text(160,424,'外壳顶面/显示窗（限高目标 <32mm；侧视示意，不按比例）',13,600,C['muted']))
# PCB
b.append(rect(220,650,1120,24,'#d1fae5','#0b5d57',rx=2,sw=2))
b.append(text(260,666,'PCB 1.6mm',13,700,C['teal2']))
# PCB top y=650; display bottom y=540 => H=110 px; display top y=490
# under-screen components: must be below y=650-88? H=10mm ~110px, clearance 2mm~22px, component height 8mm~88px -> top 562
# use stylized boxes 70-88px high
b.append(rect(700,560,95,90,'#e8f1f8','#1f4e79',rx=6,sw=2))
b.append(text(747.5,607,'RP2040',10,700,C['blue_s'],'middle'))
b.append(rect(810,585,95,65,'#e8f1f8','#1f4e79',rx=6,sw=2))
b.append(text(857.5,622,'自动量程',9,700,C['blue_s'],'middle'))
b.append(rect(920,575,80,75,'#e8f1f8','#1f4e79',rx=6,sw=2))
b.append(text(960,617,'INA/电源',8.5,700,C['blue_s'],'middle'))

# standoffs (two visible)
for sx in [650,1200]:
    b.append(rect(sx,540,16,110,'#f5d08a','#92400e',rx=3,sw=2))
    b.append(rect(sx-8,530,32,12,'#fde68a','#92400e',rx=2,sw=2))
    b.append(rect(sx-8,646,32,12,'#fde68a','#92400e',rx=2,sw=2))
b.append(text(940,478,'4×M2.5 铜柱 H=10mm（4 点固定）；屏下器件 ≤8mm',12,700,'#92400e','middle'))
# display module
b.append(rect(610,490,660,50,'#f3e8ff','#6d28d9',rx=6,sw=2))
b.append(text(940,522,'2.0″ TFT 模块（约 47×36mm，带 4 安装孔）',16,700,'#6d28d9','middle'))
# FPC/header from display to board
b.append(rect(1260,500,14,150,'#fde68a','#92400e',rx=3,sw=1.5))
b.append(text(1282,610,'FPC/排线',11,600,'#92400e'))
b.append(text(1282,628,'让位/走线',11,600,'#92400e'))
# dimensions
# H between PCB top and display bottom
b.append(arrow(560,650,560,540)); b.append(text(535,595,'H=10mm',12,700,C['muted'],'end'))
# component height
b.append(arrow(470,650,470,560)); b.append(text(445,605,'≤8mm',12,700,C['muted'],'end'))
# top height from PCB bottom 674 to enclosure top 330
b.append(arrow(1380,674,1380,440)); b.append(text(1398,560,'<32mm',13,700,C['muted']))
# display window
b.append(rect(600,428,680,14,'#e2e8f0','#64748b',rx=3,sw=1.5))
b.append(text(940,416,'显示窗（外壳）',11,600,C['muted'],'middle'))
# notes
b.append(text(70,820,'结论：屏幕不需要整块禁布区；屏下只受“铜柱孔 + 屏下器件限高 + FPC 让位”约束，可布 RP2040/自动量程/INA 等低矮器件。',13,500,C['ink']))
b.append(text(70,852,'5 个按键仍在显示模块外侧/下方，不能被屏盖住；4×M3 板角定位孔与显示铜柱是两组独立孔。',13,500,C['ink']))
b.append(text(70,884,'若屏下最高件 >8mm，选 H=片高+2mm（如 12–15mm）并复核外壳顶面 <32mm；铜柱可为黄铜/尼龙，需绝缘/防松。',12,400,C['muted']))
svg=f'''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="950" viewBox="0 0 1600 950">
{chr(10).join(b)}
</svg>'''
(OUT/'fig9c_display_standoff_side.svg').write_text(svg,encoding='utf-8')
print('written fig9c')
