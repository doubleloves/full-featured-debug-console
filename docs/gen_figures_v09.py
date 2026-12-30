from pathlib import Path
OUT=Path('out/figures'); OUT.mkdir(exist_ok=True)
FONT="'Helvetica Neue','PingFang SC','Hiragino Sans GB',Arial,sans-serif"
def esc(s): return s.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
def rect(x,y,w,h,fill,stroke='none',rx=0,sw=0,opacity=1):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" opacity="{opacity}"/>'
def text(x,y,s,size=8,weight=400,fill='#e2e8f0',anchor='start',spacing=None):
    ls=f' letter-spacing="{spacing}"' if spacing else ''
    return f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{ls}>{esc(s)}</text>'
def line(x1,y1,x2,y2,color='#24324a',sw=0.6):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{sw}"/>'
def circle(cx,cy,r,fill,stroke='none',sw=0): return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def poly(points,color='#6ee7b7',sw=1.2):
    pts=' '.join(f'{x},{y}' for x,y in points)
    return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"/>'

b=[]
# outer background + device frame
b.append(rect(0,0,400,320,'#f7f9fb'))
b.append(text(20,24,'2.0″ 240×320 IPS TFT · 横向 320×240 · 仪表盘 UI 概念',12,700,'#1f2937'))
b.append(rect(20,36,360,264,'#111827','#0b1220',rx=14,sw=1.2))
b.append(rect(24,40,352,256,'#0b1220','#1f2937',rx=11,sw=0.8))
# UI coordinate system: 320x240 -> 352x256? use scale 1.1, translate
# screen area 320x240 at scale 1.1 = 352x264; we want 256 high -> use 320x240 scaled 1.0667. Simpler use 1.0 with screen 320x240 centered.
# Redraw: frame 20,36 size 360x264; screen 27,48 size 320x240 exactly.
# Replace frame/screen to avoid mismatch
b=[b[0],b[1],rect(20,36,334,264,'#111827','#0b1220',rx=14,sw=1.2),rect(27,48,320,240,'#0b1220','#1f2937',rx=9,sw=0.8)]
# group transform to UI coords 320x240 at (27,48)
b.append('<g transform="translate(27,48)">')
# UI background
b.append(rect(0,0,320,240,'#0b1220'))
# top bar
b.append(rect(0,0,320,22,'#111d31'))
b.append(line(0,22,320,22,'#23324a',0.5))
b.append(text(8,14.5,'UDB-1',7.2,700,'#e2e8f0',spacing='0.3'))
b.append(circle(53,10,1.8,'#34d399'))
b.append(text(58,14.5,'INPUT  DATA 15.0V · 18.4W',5.6,500,'#a7f3d0'))
b.append(text(312,14.5,'14:32',5.8,400,'#94a3b8','end'))
# page row
b.append(text(8,36,'仪表盘',8.2,700,'#f8fafc'))
b.append(text(311,36,'1 / 5',5.6,400,'#94a3b8','end'))
# card helper
cards=[
 (6,'INPUT','输入', '#6ee7b7','15.02','0.62','9.31','源: DATA · 隔离 5V',[ (2,18),(10,16),(18,17),(26,14),(34,15),(42,12),(50,13),(58,11),(66,12),(74,10),(82,10),(90,8) ]),
 (111,'TARGET','目标', '#7dd3fc','3.30','1.48','4.88','ON · 3.3V · limit 2.0A',[ (2,15),(10,14),(18,15),(26,13),(34,14),(42,12),(50,13),(58,12),(66,13),(74,11),(82,12),(90,11) ]),
 (216,'EXT','外供', '#fcd34d','12.00','0.35','4.20','AUTO · HIGH 0–5A',[ (2,17),(10,16),(18,16),(26,15),(34,15),(42,14),(50,14),(58,13),(66,13),(74,12),(82,12),(90,11) ]),
]
for ci,(x,en,cn,col,v,i,p,note,pts) in enumerate(cards):
    b.append(rect(x,46,98,116,'#121c2e','#20314d',rx=6,sw=0.8))
    b.append(text(x+9,59,en,5.2,700,col,spacing='0.5'))
    b.append(text(x+9,68,cn,5.4,500,'#94a3b8'))
    # big voltage
    b.append(text(x+9,91,v,17.5,700,'#f8fafc'))
    # unit positioned right after number; use width roughly
    unit_x = x+9 + len(v)*8.6
    b.append(text(unit_x,91,'V',6.2,500,'#94a3b8'))
    # current / power
    b.append(text(x+9,105,i,7.0,600,'#e2e8f0'))
    b.append(text(x+9+len(i)*4.1+2,105,'A',4.8,400,'#94a3b8'))
    b.append(text(x+9,117,p,7.0,600,'#e2e8f0'))
    b.append(text(x+9+len(p)*4.1+2,117,'W',4.8,400,'#94a3b8'))
    b.append(text(x+9,129,note,4.7,400,'#94a3b8'))
    # sparkline area
    b.append(line(x+9,138,x+89,138,'#1f2d44',0.45))
    sx=x+9; sy=151; sw=80; sh=8
    sp=[]
    for j,val in enumerate(pts):
        xx=sx+j*sw/(len(pts)-1)
        yy=sy-1-(val[1]-8)*0.9
        sp.append((round(xx,2),round(yy,2)))
    b.append(poly(sp,col,1.0))
    # bar
    b.append(rect(x+9,158,80,1.6,'#1e2b42',rx=0.8))
    b.append(rect(x+9,158,80*[0.58,0.74,0.35][ci],1.6,col,rx=0.8,opacity=0.9))
# status row
b.append(line(6,169,314,169,'#23324a',0.5))
b.append(text(8,181,'TARGET',5.2,700,'#7dd3fc'))
b.append(text(36,181,'ON  3.3V  1.48A  limit 2.0A',5.3,400,'#cbd5e1'))
b.append(text(8,191,'EXT',5.2,700,'#fcd34d'))
b.append(text(25,191,'HIGH 0–5A  12.00V  0.35A',5.3,400,'#cbd5e1'))
b.append(text(312,181,'MACRO',5.2,700,'#94a3b8','end'))
b.append(text(312,191,'boot_esp32 · 3/4',5.0,400,'#cbd5e1','end'))
# key hints
keys=['PWR','RST','BOOT','AUTO','MENU']
for idx,k in enumerate(keys):
    x=6+idx*62.2
    fill='#0e7490' if k=='MENU' else '#162338'
    stroke='#22d3ee' if k=='MENU' else '#2a3d5c'
    b.append(rect(x,205,56,23,fill,stroke,rx=5,sw=0.8))
    b.append(text(x+28,219,k,6.2,700,'#f8fafc','middle',spacing='0.4'))
b.append('</g>')
# small note below frame (on outer background)
b.append(text(27,312,'概念示意；最终页面/字体/图标以固件为准。',7.0,400,'#64748b'))
svg=f'''<svg xmlns="http://www.w3.org/2000/svg" width="400" height="320" viewBox="0 0 400 320">
{chr(10).join(b)}
</svg>'''
(OUT/'fig9a_ui_dashboard.svg').write_text(svg,encoding='utf-8')
print('written fig9a')
