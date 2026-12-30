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


def envelope(path, frames):
    with wave.open(str(path),"rb") as wav:
        if wav.getsampwidth()!=2 or wav.getframerate()!=48000 or wav.getnchannels()!=1:
            raise ValueError("Expected mono PCM16 at 48 kHz")
        samples = np.frombuffer(wav.readframes(wav.getnframes()),"<i2").astype(np.float32)
    pcm = np.zeros(frames*1600,np.float32)
    pcm[:min(len(samples),len(pcm))] = samples[:len(pcm)]
    rms = np.sqrt(np.mean(pcm.reshape(frames,1600)**2,axis=1))
    level = np.clip((rms-65)/max(200,np.percentile(rms,92)),0,1)
    return np.convolve(level,[.18,.56,.26],"full")[1:frames+1]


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


def actor(frame,x,y,size,t,voice,emotion,hits,partner=False,variant=0,prop=None):
    unit = frame.shape[1]/540
    phase = t*1.95+partner*2.1
    breath = sin(phase)
    turn = -1 if partner else 1
    body = Pen(frame,x*unit,(y+2*breath)*unit,size*unit)
    skin,shadow,hair,shine,shirt,apron = (
        ("d99468","ae5f50","45344d","876375","8ed6c1","276b71") if partner else
        ("ffbf8a","db7856","482333","873e38","fff0cd","ffb637") if variant==0 else
        ("ad5b43","853d39","28213a","563858","ffcba0","cc4c56"))
    ink = "392136"
    # Pelvis, feet and independent shoulder/elbow/wrist chains.
    for side in (-1,1):
        body.line("353557",33,(side*22,136),(side*29,210-2*breath))
        body.oval(side*33,215-2*breath,23,11,ink)
        body.oval(side*34,211-2*breath,22,8,shirt)
    body.oval(0,105,57,72,shirt)
    body.line(shadow,27,(0,37),(0,65))
    body.poly(apron,(-49,158),(-31,61),(31,61),(49,158))
    body.oval(0,155,49,10,apron)
    body.oval(0,125,26,17,"db7935" if not partner else "23485d")
    body.line(shirt,3,(-25,118),(25,118))
    for side in (-1,1):
        active = side==turn
        lift = (.5+.5*sin(phase+.8)) if active else .12
        if emotion in ("worried","sad"):
            lift *= .48
        elbow = (side*(56+11*lift),102-11*lift)
        angle = (.45+1.45*lift+.12*voice) if active else -.68+.16*breath
        hand = (elbow[0]+side*40*cos(angle),elbow[1]-42*sin(angle))
        if prop and not active:
            hand = (-35,114+3*breath)
        body.line(shadow,27,(side*36,71),elbow,hand)
        body.line(shirt,25,(side*36,69),elbow,hand)
        if prop and not active:
            item = Pen(frame,*body.pt(hand[0]+18,hand[1]-13),size*unit,-.16+.045*breath)
            if prop=="letter":
                item.poly("ba633f",(-36,-22),(36,-22),(36,23),(-36,23))
                item.poly("fff1c4",(-34,-20),(34,-20),(34,20),(-34,20))
                item.line("d39962",2,(-34,-20),(0,4),(34,-20))
                item.oval(0,3,6,6,"b9373b")
            else:
                item.poly("6a2933",(-25,-34),(25,-34),(25,34),(-25,34))
                item.line("ffdb88",2,(-17,-31),(-17,31))
                item.line("ffe6aa",4,(-19,30),(23,30))
                item.poly("ffbe53",(4,-18),(8,-10),(15,-6),(8,-2),(4,6),(0,-2),(-8,-6),(0,-10))
        body.oval(*hand,12,14,skin)
        body.oval(hand[0]-side*9,hand[1]-5,5,7,skin)
        if active:
            body.line(skin,7,hand,(hand[0]+side*3,hand[1]-13-6*lift))
    nod = 2*breath+voice*3
    tilt = turn*(.036*sin(t*1.7)+.028*voice+(.085 if emotion=="sad" else -.025))
    head = Pen(frame,(x+size*3*sin(phase*.65))*unit,(y+size*nod)*unit,size*unit,tilt)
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
    gaze = turn*(4.4+1.8*sin(t*1.5))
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
    if emotion=="sad":
        head.oval(35,19+14*((t*.38)%1),2.4,4,"9ce6ed")


def layout(scene, index):
    scene["framing"] = "wide" if index%2==0 else "reaction"


def render(scene,folder,frames,mock):
    cv2.setNumThreads(2)
    w,h = (540,960) if mock else (1080,1920)
    with Image.open(folder/scene["image"]) as im:
        bg = cv2.GaussianBlur(np.array(im.convert("RGB").resize((w,h))),(0,0),w/420)
    levels = envelope(folder/scene["voiceover"],frames)
    seed = scene["seed"]+scene["number"]
    eyes = [blinks(seed+j,frames/FPS) for j in (0,137)]
    rng = np.random.default_rng(seed)
    particles = rng.random((75,4))
    wide = scene["framing"]=="wide"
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
                slide = max(0,1-t/.6)**3
                leave = max(0,1-(frames-1-i)/16)**3
                if wide:
                    p.oval(270,727,252,26,"492b45")
                    memory = frame.copy() if prop else None
                    actor(frame,399+255*(slide+leave),434,1.25,t+.17,0,
                          "hopeful" if t<1.8 else "warm_smile",eyes[1],True)
                    if memory is not None:
                        cv2.addWeighted(frame,.77,memory,.23,0,frame)
                    actor(frame,139-250*(slide+leave),435,1.26,t,level,scene["emotion"],eyes[0],
                          variant=scene["variant"],prop=prop)
                else:
                    actor(frame,265+16*sin(u*pi),405+14*u,2.58+.18*u,t,level,
                          scene["emotion"],eyes[0],variant=scene["variant"],prop=prop)
                stream.write(frame.tobytes())
    if proc.returncode:
        raise RuntimeError("Rig animation encode failed")
