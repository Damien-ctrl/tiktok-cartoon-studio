"""Clara's layered bakery set, sharing the park illustration from story-check."""
from pathlib import Path
from math import sin, cos, pi

import numpy as np
from PIL import Image, ImageDraw

PARK = Path(__file__).resolve().parent/"assets"/"storybook"/"park.png"


def plate(view, path):
    # Full-resolution artwork. The window, shelves and pastry case sit on
    # separate depth planes so the room can be reframed around each action.
    sky = Image.open(PARK).convert("RGB")
    room = Image.new("RGB",(1080,1920),"#392849")
    d = ImageDraw.Draw(room)
    def box(x,y,w,h,c,r=0):
        d.rounded_rectangle((x,y,x+w,y+h),radius=r,fill=c)
    def oval(x,y,w,h,c):
        d.ellipse((x-w,y-h,x+w,y+h),fill=c)
    for x in range(0,1080,86):
        box(x,0,80,1350,"#503251")
        box(x+6,0,5,1340,"#653b55")
    center = {"window":540,"oven":290,"shelves":805}[view]
    box(center-360,44,720,1152,"#291e3b",300)
    box(center-340,68,680,1100,"#c37b60",295)
    mask = Image.new("L",(632,1030))
    ImageDraw.Draw(mask).rounded_rectangle((0,0,631,1029),radius=275,fill=255)
    room.paste(sky.resize(mask.size,Image.Resampling.LANCZOS),(center-316,94),mask)
    for x in (center-146,center+146):
        box(x-7,128,14,939,"#362844")
    for y in (388,801):
        box(center-318,y,636,16,"#362844")
    # Two warm wood shelving bays with jars, loaves and a copper oven.
    for x in (center-744,center+350):
        box(x,240,388,838,"#2e203e",23)
        for row in range(3):
            y = 474+row*196
            for j in range(4):
                cx = x+53+92*j
                height = (112,137,88,120)[(row+j)%4]
                if row==1:
                    oval(cx,y-46,44,45,"#ba643c")
                    oval(cx,y-54,42,34,"#f7ad54")
                    for offset in (-19,0,19):
                        d.arc((cx+offset-14,y-78,cx+offset+14,y-34),150,280,fill="#ffdfa1",width=6)
                else:
                    box(cx-35,y-height,70,height,"#71848a",17)
                    box(cx-30,y-height+21,60,height-26,("#f8cd96","#bc664c","#e3a44c","#68a6a1")[j],12)
                    box(cx-34,y-height-9,68,15,"#bb7753",4)
                    box(cx-23,y-height+13,8,height//2,"#ffe4bc",4)
                    oval(cx,y-43,17,13,"#fff0c5")
            box(x-8,y,404,20,"#db8962",6)
            box(x,y+20,388,22,"#774050")
    box(0,1010,1080,300,"#235061")
    for x in range(0,1080,120):
        box(x+4,1040,108,227,"#326474",9)
        oval(x+58,1075,10,10,"#ffb765")
    box(0,986,1080,33,"#df906a")
    box(0,1018,1080,16,"#8c4553")
    if view=="oven":
        box(676,627,360,399,"#a95949",62)
        box(697,651,318,306,"#452139",90)
        box(724,710,265,218,"#dc643b",76)
        for j in range(6):
            oval(752+j*40,871,26,43+17*(j%3),"#ffbd51")
        box(705,962,302,23,"#f8af5e",10)
    for i in range(9):
        y = 1300+76*i
        box(0,y,1080,76,"#835169" if i%2 else "#784662")
        box(0,y,1080,4,"#603b57")
    oval(540,1432,504,98,"#423653")
    oval(540,1432,481,90,"#376174")
    oval(540,1432,450,78,"#32475d")
    # Counter, rolled pastry and blue mixing bowl frame the bottom safe area.
    box(0,1575,1080,360,"#693449")
    box(0,1575,1080,193,"#d88961")
    box(0,1768,1080,19,"#ffb975")
    for x in range(0,1080,170):
        box(x+7,1810,154,130,"#994f51",10)
    for x,y in ((36,1660),(184,1680),(935,1660)):
        oval(x,y,88,41,"#a45442")
        oval(x,y-16,85,44,"#f7b459")
        pts = [(x+int(4*a*cos(a)),y-17+int(2.1*a*sin(a))) for a in np.arange(0,15,.1)]
        d.line(pts,fill="#a45538",width=9)
        d.line([(a,b-6) for a,b in pts],fill="#ffe7ab",width=6)
    box(375,1632,335,22,"#8c4b38",10)
    box(422,1608,235,72,"#edab67",27)
    box(441,1622,189,10,"#ffd697",5)
    # Lanterns and reflected light, applied before the animated foreground.
    for x,y in ((125,266),(954,296)):
        box(x-5,0,10,y,"#271b31")
        d.polygon([(x-75,y),(x,y-59),(x+75,y)],fill="#34213b")
        d.polygon([(x-53,y),(x+53,y),(x+30,y+100),(x-30,y+100)],fill="#ffe398")
        box(x-45,y+95,90,12,"#432534",6)
    yy,xx = np.ogrid[:1920,:1080]
    glow = sum(np.exp(-((xx-x)**2+(yy-y)**2)/31000) for x,y in ((125,315),(954,345)))
    room = Image.fromarray(np.clip(np.asarray(room)+glow[:,:,None]*[88,51,12],0,255).astype(np.uint8))
    room.save(path,compress_level=2)
