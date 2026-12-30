"""Layered vector puppets in a 540 by 960 design space, rasterized at output scale."""
from functools import lru_cache
from math import sin, cos, pi, degrees
import subprocess
import wave

import cv2
import numpy as np
from PIL import Image

FPS = 30
EMOTIONS = ("sad","worried","hopeful","surprised","warm_smile")


SILENCE_RMS = 65  # mono PCM16 units


def lip_levels(speaker, level):
    return (level if speaker=="protagonist" else 0,
            level if speaker=="secondary" else 0)


def envelope(path, frames):
    with wave.open(str(path),"rb") as wav:
        if wav.getsampwidth()!=2 or wav.getframerate()!=48000 or wav.getnchannels()!=1:
            raise ValueError("Expected mono PCM16 at 48 kHz")
        samples = np.frombuffer(wav.readframes(wav.getnframes()),"<i2").astype(np.float32)
    pcm = np.zeros(frames*1600,np.float32)
    pcm[:min(len(samples),len(pcm))] = samples[:len(pcm)]
    rms = np.sqrt(np.mean(pcm.reshape(frames,1600)**2,axis=1))
    level = np.clip((rms-SILENCE_RMS)/max(200,np.percentile(rms,92)),0,1)
    smooth = np.convolve(level,[.18,.56,.26],"full")[1:frames+1]
    return np.where(rms>SILENCE_RMS,smooth,0)


def blinks(seed,duration):
    rng = np.random.default_rng(seed)
    hits = []
    t = rng.uniform(.65,2.4)
    while t<duration:
        hits.append(t)
        t += rng.uniform(2.5,4)
    return hits


@lru_cache(None)
def rgb(color):
    return tuple(bytes.fromhex(color))


class Pen:
    def __init__(self,frame,x,y,scale,angle=0):
        self.frame,self.x,self.y,self.s = frame,x,y,scale
        self.c,self.h,self.angle = cos(angle),sin(angle),degrees(angle)

    def pt(self,x,y):
        return (round(self.x+self.s*(x*self.c-y*self.h)),
                round(self.y+self.s*(x*self.h+y*self.c)))

    def oval(self,x,y,w,h,color):
        cv2.ellipse(self.frame,self.pt(x,y),(max(1,round(self.s*w)),max(1,round(self.s*h))),
                    self.angle,0,360,rgb(color),-1,cv2.LINE_AA)

    def poly(self,color,*pts):
        cv2.fillPoly(self.frame,[np.array([self.pt(*p) for p in pts],np.int32)],rgb(color),cv2.LINE_AA)

    def line(self,color,w,*pts):
        points = np.array([self.pt(*p) for p in pts],np.int32)
        n = max(1,round(w*self.s))
        cv2.polylines(self.frame,[points],False,rgb(color),n,cv2.LINE_AA)
        for point in (points[0],points[-1]):
            cv2.circle(self.frame,tuple(point),n//2,rgb(color),-1,cv2.LINE_AA)

    def arc(self,color,w,x,y,r,bend):
        self.line(color,w,*[(x+r*i/6,y+bend*(1-(i/6)**2)) for i in range(-6,7)])


def ease(v):
    v = min(1,max(0,v))
    return v*v*(3-2*v)


def draw_prop(p,name,t):
    ink = "502d42"
    if name=="glowing_lantern":
        x,y = p.pt(0,6)
        radius = max(1,round(p.s*82))
        h,w = p.frame.shape[:2]
        a,b,c,d = max(0,x-radius),min(w,x+radius),max(0,y-radius),min(h,y+radius)
        if b>a and d>c:
            yy,xx = np.ogrid[c:d,a:b]
            halo = np.maximum(0,1-((xx-x)**2+(yy-y)**2)/radius**2)**2
            patch = p.frame[c:d,a:b]
            cv2.add(patch,(halo[:,:,None]*[98+9*sin(6*t),58,8]).astype(np.uint8),dst=patch)
        p.arc(ink,4,0,-13,11,-16)
        p.poly("ffbe44",(-16,-14),(16,-14),(13,23),(-13,23))
        p.oval(0,6,9,14,"fff9af")
        p.line(ink,4,(-16,-14),(-14,23),(14,23),(16,-14))
        p.poly(ink,(-21,-13),(0,-26),(21,-13))
    elif name=="umbrella":
        p.line(ink,4,(0,0),(0,-184))
        p.arc(ink,4,-7,-1,7,10)
        p.poly("cd4263",(-132,-141),(-106,-179),(-54,-202),(0,-212),(54,-202),(106,-179),(132,-141))
        p.poly("ff8963",(-59,-141),(-38,-186),(0,-212),(38,-186),(59,-141))
        p.oval(0,-212,4,7,ink)
    elif name=="flower":
        p.line("246757",4,(0,15),(0,-28))
        p.oval(8,-6,10,5,"4a9967")
        for j in range(6):
            p.oval(10*cos(j*pi/3),-30+10*sin(j*pi/3),7,7,"ff7591")
        p.oval(0,-30,6,6,"ffdf60")
    elif name=="small_puppy":
        p.line("a34d32",8,(20,4),(31,-1),(34+8*sin(t*13),-15))
        p.oval(0,3,23,22,"df9051")
        p.oval(0,-16,22,20,"f6b568")
        for side in (-1,1):
            p.oval(side*19,-17,8,15,"904534")
            p.oval(side*8,-18,3,4,ink)
            p.oval(side*12,19,8,7,"fff0ca")
        p.oval(0,-9,10,7,"fff0ca")
        p.oval(0,-12,4,3,ink)
        p.oval(0,-3,3,4,"ee6574")
    elif name=="wooden_bench":
        for side in (-1,1):
            p.line(ink,10,(side*75,-60),(side*75,52))
        for y in (-55,-31,0):
            p.line("914537",20,(-98,y),(98,y))
            p.line("da884a",14,(-98,y-2),(98,y-2))
    elif name=="backpack":
        p.arc(ink,6,0,-19,10,-17)
        p.oval(0,-5,26,28,"225d6c")
        p.poly("277d82",(-26,-6),(26,-6),(26,26),(-26,26))
        p.line("ebae52",14,(-13,12),(13,12))
    elif name=="gift_box":
        p.poly("c9496a",(-25,-20),(25,-20),(25,20),(-25,20))
        p.line("fb9161",8,(-26,-18),(26,-18))
        p.line("ffe597",7,(0,-22),(0,20))
        for side in (-1,1):
            p.oval(side*8,-25,8,5,"ffe597")
    elif name in ("letter","envelope_letter"):
        p.poly("fff1c4",(-31,-19),(31,-19),(31,19),(-31,19))
        p.line("c38852",2,(-31,-19),(0,3),(31,-19))
        p.oval(0,3,6,6,"b9373b")


def actor(frame,x,y,size,t,voice,emotion,hits,partner=False,variant=0,prop=None,
          action="talking_gesture",progress=0,clock=0,detail=""):
    unit = frame.shape[1]/540
    phase = t*1.95+partner*2.1
    breath = sin(phase)
    turn = -1 if partner else 1
    move = action in ("walking","running")
    gait = clock*(12 if action=="running" else 7)
    jump = max(0,sin(min(1,clock/.8)*pi)) if action=="jumping_joy" else 0
    arc = sin(pi*progress)
    if detail in ("catch","dust","lift","break"):
        y += 13*size*arc
    sit = action in ("sitting_alone","kneeling")
    y += size*((54 if sit else 0)-65*jump-(abs(sin(gait))*8 if move else 0))
    body = Pen(frame,x*unit,(y+2*breath)*unit,size*unit)
    skin,shadow,hair,shine,shirt,apron = (
        ("d99468","ae5f50","45344d","876375","8ed6c1","276b71") if partner else
        ("ffbf8a","db7856","482333","873e38","fff0cd","ffb637") if variant==0 else
        ("ad5b43","853d39","28213a","563858","ffcba0","cc4c56"))
    ink = "392136"
    # Pelvis, feet and independent shoulder/elbow/wrist chains.
    if action=="sitting_alone":
        draw_prop(Pen(frame,*body.pt(0,122),body.s),"wooden_bench",t)
    for side in (-1,1):
        hip = (side*17,124)
        knee,shoe = (side*24,167),(side*29,210-2*breath)
        if move:
            swing = side*sin(gait)
            lift = max(0,side*cos(gait))
            stride = 55 if action=="running" else 35
            knee = (side*16+stride*.55*swing+15*lift,163-15*lift)
            shoe = (side*15+stride*swing,210-32*lift-9*abs(swing))
        elif sit:
            knee,shoe = (side*45,117),(side*48,158)
            if action=="kneeling" and side<0:
                knee,shoe = (-23,158),(-66,157)
        elif jump:
            shoe = (side*47,210-jump*30)
        body.line("353557",31,hip,knee)
        body.line("454667",25,knee,shoe)
        body.oval(shoe[0]+4,shoe[1]+6,21,10,ink)
        body.oval(shoe[0]+4,shoe[1]+2,21,8,shirt)
    body.oval(0,96 if sit else 105,57,52 if sit else 72,shirt)
    body.line(shadow,27,(0,37),(0,65))
    hem = 125 if sit else 155
    body.poly(apron,(-49,hem),(-31,61),(31,61),(49,hem))
    body.oval(0,hem,49,10,apron)
    body.oval(0,125,26,17,"db7935" if not partner else "23485d")
    body.line(shirt,3,(-25,118),(25,118))
    if detail=="wait":
        body.oval(0,96,52,10+16*progress,"ffe2aa")
        body.poly("258183",(-54,96),(54,96),(31,135),(-31,135))
        body.line("8ce1bd",6,(-53,96),(53,96))
    for side in (-1,1):
        active = side==turn
        lift = (.5+.5*sin(phase+.8)) if active else .12
        if emotion in ("worried","sad"):
            lift *= .48
        elbow = (side*(56+11*lift),102-11*lift)
        angle = (.45+1.45*lift+.12*voice) if active else -.68+.16*breath
        hand = (elbow[0]+side*40*cos(angle),elbow[1]-42*sin(angle))
        if move:
            elbow = (side*46-side*16*sin(gait),100)
            hand = (side*40-side*39*sin(gait),84 if action=="running" else 121)
        if active and action=="waving":
            elbow,hand = (side*81,51),(side*(88+18*sin(clock*11)),8)
        if active and action=="giving_object":
            reach = sin(progress*pi)
            elbow,hand = (side*65,92),(side*(62+42*reach),78-8*reach)
        if active and action=="hugging":
            elbow,hand = (side*63,87),(side*111,69)
        if action=="jumping_joy":
            elbow,hand = (side*70,45),(side*91,12-20*jump)
        if action=="crying_tears" and active:
            elbow,hand = (side*59,64),(side*36,30+5*sin(5*t))
        if prop and prop!="none" and not active:
            hand = (-78*turn,67) if prop=="umbrella" else (-36*turn,109+3*breath)
            if prop=="small_puppy" and action=="hugging":
                hand = (-4*turn,103-20*progress)
            if detail=="shake":
                hand = (-45+8*sin(18*t),94+9*cos(18*t))
            elif detail in ("listen","tilt","read","draw"):
                hand = (-55,114-48*ease(clock/.8))
        if detail=="break":
            elbow,hand = (side*58,90),(side*(15+32*progress),87-12*arc)
        elif detail=="wait":
            elbow,hand = (side*58,88),(side*46,103-4*arc)
        elif active and detail=="lock":
            elbow,hand = (65,90),(93,78+13*sin(2*pi*progress))
        elif active and detail in ("trace","open","lift","dust"):
            elbow = (49,95)
            hand = (25-42*progress,92-26*arc)
            if detail=="dust":
                hand = (62-89*progress,105+12*arc)
        elif active and detail=="catch":
            elbow,hand = (62,101),(48+19*arc,121+10*arc)
        elif active and detail=="taste":
            elbow,hand = (54,87),(17,78-40*sin(pi*progress))
        elif active and detail=="ponder":
            elbow,hand = (48,89),(19,55)
        body.line(shadow,27,(side*36,71),elbow,hand)
        body.line(shirt,25,(side*36,69),elbow,hand)
        if prop=="book" and not active:
            angle = -.16+.045*breath+(.35*sin(17*t) if detail=="shake" else 0)
            item = Pen(frame,*body.pt(hand[0]+18,hand[1]-13),size*unit,angle)
            if detail in ("trace","open","lift","dust","break"):
                span = 43*(ease(clock/.5) if detail=="open" else 1)
                item.poly("ffe6aa",(23,-30),(23+span,-25),(23+span,30),(23,31))
                for row in range(4):
                    item.line("bc8258",1,(26,-14+row*8),(26+span*.7,-11+row*8))
            item.poly("6a2933",(-25,-34),(25,-34),(25,34),(-25,34))
            item.line("ffdb88",2,(-17,-31),(-17,31))
            item.line("ffe6aa",4,(-19,30),(23,30))
            item.poly("ffbe53",(4,-18),(8,-10),(15,-6),(8,-2),(4,6),(0,-2),(-8,-6),(0,-10))
        if prop and prop not in ("book","none","wooden_bench") and not active:
            draw_prop(Pen(frame,*body.pt(hand[0],hand[1]-12),body.s,-.08+.05*breath),prop,t)
        body.oval(*hand,12,14,skin)
        body.oval(hand[0]-side*9,hand[1]-5,5,7,skin)
        if detail=="break" or (active and detail=="taste"):
            hx,hy = hand[0],hand[1]-11
            body.oval(hx,hy,16,14,"ae5438")
            body.oval(hx,hy-3,15,12,"ffbf67")
            body.line("a2482e",2,*[(hx+.9*j*cos(j),hy-3+.8*j*sin(j)) for j in range(13)])
            if detail=="break":
                for j in range(5):
                    body.oval(side*(6+j*3),hy+15+68*((progress*1.6+j*.21)%1),1.7,2,"ffdb91")
        if detail=="lock" and active:
            body.line("ffd485",4,hand,(hand[0]+22,hand[1]))
            body.line("ffd485",4,(hand[0]+19,hand[1]),(hand[0]+19,hand[1]+6))
        if detail in ("dust","shake") and active:
            for k in range(26):
                fall = (t*.8+k*.31)%1
                body.oval(-25+33*sin(k*2.4+t)+fall*31,90+65*fall,1+k%2,1.6,"fff1c7")
        if active:
            body.line(skin,7,hand,(hand[0]+side*3,hand[1]-13-6*lift))
    nod = 2*breath+voice*3+(8*arc if detail in ("read","trace","wait","open") else 0)
    tilt = turn*(.036*sin(t*1.7)+.028*voice+(.085 if emotion=="sad" else -.025))
    look = ease(clock/.55) if action=="looking_back" else 0
    if detail in ("listen","tilt","ponder"):
        tilt += .23*sin(pi*progress)
    head = Pen(frame,(x+size*(3*sin(phase*.65)-11*look))*unit,(y+size*nod)*unit,size*unit,tilt-.19*look)
    head.oval(0,-13,73,74,hair)
    if partner:
        for a in range(7):
            head.oval(-66*cos(a*pi/6),-10-64*sin(a*pi/6),21,21,hair)
    else:
        head.oval(-32,-81,32,27,hair)
        head.oval(-37,-88,19,10,shine)
        head.arc(apron,6,-30,-67,19,4)
    for d in (-1,1):
        head.oval(d*59,12,12,16,skin)
        head.oval(d*61,13,6,8,shadow)
        head.oval(d*63,29,4,5,"ffd76b")
    head.oval(0,1,61,60,shadow)
    head.oval(1,-2,60,60,skin)
    head.oval(-8,-46,58,22,hair)
    head.poly(hair,(-65,-40),(21,-54),(-21,-29),(-47,-20),(-58,1))
    head.poly(hair,(4,-51),(59,-45),(62,3),(49,-18))
    head.arc(shine,4,-24,-49,24,-8)
    blink = min([1.]+[min(1,abs(t-hit)/.105) for hit in hits])
    gaze = turn*(4.4+1.8*sin(t*1.5)-10*look)
    for d in (-1,1):
        ex = d*26
        head.oval(d*38,23,12,6,"e88065" if skin=="ffbf8a" else shadow)
        for j in range(3):
            head.oval(d*(31+j*5),18+j%2*3,1,1,shadow)
        height = (19 if emotion=="surprised" else 15)*blink
        if height>3:
            head.oval(ex,3,16,height,"fff7de")
            head.oval(ex+gaze,4,9,height*.83,"695132")
            head.oval(ex+gaze,4,6,height*.68,ink)
            head.oval(ex+gaze-2,1,2.7,2.7,"ffffff")
        head.arc(ink,2.8,ex,3-height*.36,15,-height*.66 if height>3 else 3)
        by = -26 if emotion=="surprised" else -18
        if action=="crying_tears":
            by += 2*sin(24*t+d)
        slope = 5 if emotion in ("worried","sad") else -1
        head.line(hair,4,(ex-d*12,by-slope),(ex,by-3),(ex+d*11,by+slope))
        if partner:
            cv2.circle(frame,head.pt(ex,4),round(20*head.s),rgb("6b3843"),max(1,round(2*head.s)),cv2.LINE_AA)
    if partner:
        head.line("6b3843",2,(-6,4),(6,4))
    head.line(shadow,3,(1,10),(-2,16),(3,17))
    smile = {"sad":-5,"worried":-2,"surprised":0,"hopeful":3,"warm_smile":6}[emotion]
    if voice<.09:
        head.arc(ink,3,0,32,11,smile)
    else:
        radius = 3+10*voice
        width = 8+voice*4+max(0,smile)*.7
        head.oval(0,33,width,radius,ink)
        head.oval(0,33+radius*.52,width*.58,radius*.32,"e87068")
        if smile>0:
            head.oval(0,33-radius*.55,width*.74,radius*.22,"fff9dd")
    if action=="crying_tears":
        for side in (-1,1):
            fall = ((clock*1.25+side*.23)%1)**2
            head.oval(side*33,19+55*fall,3,5,"9ce6ed")


def layout(scene, index):
    scene["framing"] = scene.get("camera", "wide_two_shot" if index%2==0 else "closeup_emotion")


def render(scene,folder,frames,mock):
    cv2.setNumThreads(2)
    w,h = (540,960) if mock else (1080,1920)
    with Image.open(folder/scene["image"]) as im:
        bg = cv2.GaussianBlur(np.array(im.convert("RGB").resize((w,h))),(0,0),w/420)
    speaker = scene.get("speaker","narrator")
    levels = envelope(folder/scene["voiceover"],frames)
    # Transition handles and adjacent narration never drive the mouth.
    if "start_frame" in scene and "start_ticks" in scene and "end_ticks" in scene:
        ticks = (scene["start_frame"]+np.arange(frames)+.5)*1e7/FPS
        levels[(ticks<scene["start_ticks"]) | (ticks>=scene["end_ticks"])] = 0
    seed = scene["seed"]+scene["number"]
    eyes = [blinks(seed+j,frames/FPS) for j in (0,137)]
    rng = np.random.default_rng(seed)
    particles = rng.random((75,4))
    camera = scene["framing"]
    wide = camera=="wide_two_shot"
    action = scene.get("action","talking_gesture")
    pair = speaker=="secondary" or scene.get("secondary_character",wide)
    start = scene.get("cue_frame",0)/FPS
    duration = max(.35,scene["seconds"]-start)
    prop = scene.get("prop")
    weather = scene["background"].lower()
    rainy = "rain" in weather
    cmd = ["ffmpeg","-nostdin","-v","error","-y","-f","rawvideo","-pix_fmt","rgb24",
           "-s",f"{w}x{h}","-r","30","-i","-","-an","-c:v","libx264","-threads","2",
           "-preset","ultrafast" if mock else "veryfast","-crf","17","-pix_fmt","yuv420p",
           str(folder/scene["clip"])]
    yy,xx = np.mgrid[:160,:90]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        with proc.stdin as stream:
            for i,level in enumerate(levels):
                t = i/FPS
                u = i/(frames-1)
                light = np.exp(-((xx+yy*(.25+.05*sin(t))-56)/13)**2)
                glow = (light[:,:,None]*[37,24,9]).astype(np.uint8)
                frame = cv2.add(bg,cv2.resize(glow,(w,h)))
                p = Pen(frame,0,0,w/540)
                if scene.get("set_view"):
                    # Two depths of incandescent motes in the bakery window.
                    for j in range(12):
                        x = 270+114*sin(3*j+t*.22)
                        y = 104+(j*79-9*t)%235
                        p.oval(x,y,1.7+sin(j+t),1.7+sin(j+t),"ffdf8a")
                if any(s in weather for s in ("hill","park","street","sky")):
                    clouds = frame.copy()
                    for j in range(3):
                        x = (j*236+18*t*(1+j*.3))%760-100
                        y = 140+j*42
                        p.oval(x,y,80,12,"fff1d7")
                        p.oval(x+15,y-8,35,18,"fff1d7")
                    cv2.addWeighted(frame,.23,clouds,.77,0,frame)
                for x,y,z,ph in particles:
                    if rainy:
                        px,py = x*540,(y*960+t*(410+z*130))%960
                        p.line("9bbcd2",1,(px,py),(px-4,py+15))
                    elif cos(t*2+ph*6)>.16:
                        p.oval(x*540+9*sin(t+ph*6),(y*960-13*t*z)%960,1+z,1+z,"ffe09c")
                clock = max(0,t-start)
                progress = ease(clock/duration)
                active = action if t>=start else "talking_gesture"
                close = camera=="closeup_emotion"
                scale = (1.73 if close and pair else 2.23 if close else 1.13 if wide else 1.51)*(1+.055*ease(u))
                y = (385 if close else 706-218*scale)
                dx = 0
                if scene.get("set_view") and not pair:
                    direction = 1 if scene["number"]%2 else -1
                    dx = direction*(36-57*ease(u))
                    if scene.get("detail") in ("trace","lift","read","break"):
                        y -= 24*ease(u)
                if action in ("walking","running"):
                    dx = (progress-.5)*(86 if pair else 220)
                spacing = (70 if close else 104)*scale if pair else 0
                if action=="hugging" and prop!="small_puppy":
                    spacing -= 51*scale*ease(clock/.7)
                x = 270-spacing+dx
                other = 270+spacing+dx
                if not close:
                    for foot in ([x,other] if pair else [x]):
                        p.oval(foot,712,76*scale,10*scale,"523750")
                reverse = pair and scene.get("speaker_side")=="right"
                primary_voice,secondary_voice = lip_levels(speaker,level)
                if reverse:
                    x,other = other,x
                    primary_voice,secondary_voice = secondary_voice,primary_voice
                if pair:
                    response = active if active in ("giving_object","hugging","walking","running") else "talking_gesture"
                    actor(frame,other,y,scale,t+.17,secondary_voice,scene.get("secondary_emotion","warm_smile"),
                          eyes[1],not reverse,variant=scene["variant"],action=response,progress=progress,clock=clock)
                held = None if action=="giving_object" else prop
                if scene.get("book") and held=="none":
                    held = "book"
                actor(frame,x,y,scale,t,primary_voice,scene["emotion"],eyes[0],
                      partner=reverse,variant=scene["variant"],prop=held,action=active,progress=progress,
                      clock=clock,detail=scene.get("detail",""))
                if action=="giving_object":
                    owner = (1 if progress<.5 else -1)*(-1 if reverse else 1)
                    reach = sin(progress*pi)
                    px = 270+owner*(62+42*reach-104)*scale
                    py = y+(78-8*reach)*scale
                    draw_prop(Pen(frame,*p.pt(px,py-17*scale),scale*w/540),prop,t)
                if active=="hugging" and prop!="small_puppy":
                    for sign,color in ((1,"fff0cd"),(-1,"8ed6c1")):
                        p.line(color,22*scale,(270+sign*spacing,y+64*scale),
                               (270+sign*spacing*.38,y+99*scale),(270-sign*spacing*.75,y+80*scale))
                        p.oval(270-sign*spacing*.75,y+80*scale,13,14,"ffc08c")
                stream.write(frame.tobytes())
    if proc.returncode:
        raise RuntimeError("Rig animation encode failed")
