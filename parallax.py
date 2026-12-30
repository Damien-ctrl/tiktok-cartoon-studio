"""Local layered camera animation. The foreground estimate is not a rig."""
import math
import subprocess

import cv2
import numpy as np
from PIL import Image


def layers(image):
    h,w = image.shape[:2]
    small = cv2.resize(image,(270,480),interpolation=cv2.INTER_AREA)
    y,x = np.mgrid[:480,:270]
    d = ((x-135)/110)**2+((y-248)/229)**2
    labels = np.where(d<1,cv2.GC_PR_FGD,cv2.GC_PR_BGD).astype("uint8")
    labels[d>1.65] = cv2.GC_BGD
    labels[d<.025] = cv2.GC_FGD
    try:
        cv2.grabCut(small,labels,None,None,None,3,cv2.GC_INIT_WITH_MASK)
        mask = (labels%2)*255
    except cv2.error:
        mask = np.zeros_like(labels)
    if not .06 < mask.mean()/255 < .79:
        mask = np.uint8(d<.68)*255
    mask = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
    hole = cv2.dilate(mask,np.ones((9,9),np.uint8))
    fill = cv2.inpaint(small,hole,5,cv2.INPAINT_TELEA)
    clean = cv2.resize(fill,(w,h),interpolation=cv2.INTER_CUBIC)
    soft = cv2.resize(cv2.GaussianBlur(hole,(0,0),2),(w,h))
    bg = cv2.blendLinear(clean,image,soft.astype("float32")/255,1-soft.astype("float32")/255)
    alpha = cv2.resize(cv2.GaussianBlur(mask,(0,0),1.7),(w,h))
    return bg,cv2.merge((*cv2.split(image),alpha))


def animate(image,dest,scene,frames,mock=False):
    cv2.setNumThreads(2)
    w,h = (360,640) if mock else (1080,1920)
    with Image.open(image) as im:
        plate = np.array(im.convert("RGB").resize((w,h),Image.Resampling.LANCZOS))
    bg,fg = layers(plate)
    direction = 1 if scene["number"]%2 else -1
    rng = np.random.default_rng(scene["seed"]+scene["number"])
    motes = rng.random((32,4))
    light = np.zeros((160,90,3),np.uint8)
    cv2.circle(light,(25,32),33,(32,19,6),-1)
    light = cv2.GaussianBlur(light,(0,0),20)
    def move(layer,scale,dx,dy,breath=0):
        sy = scale+breath
        matrix = np.float32([[scale,0,w*(dx+.5*(1-scale))],[0,sy,h*(dy+.70*(1-sy))]])
        return cv2.warpAffine(layer,matrix,(w,h),borderMode=cv2.BORDER_REFLECT_101)
    tmp = dest.with_suffix(".partial.mp4")
    cmd = ["ffmpeg","-v","error","-y","-f","rawvideo","-pix_fmt","rgb24",
           "-s",f"{w}x{h}","-r","30","-i","-","-an","-c:v","libx264","-threads","2",
           "-preset","ultrafast" if mock else "veryfast","-crf","17","-pix_fmt","yuv420p",str(tmp)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        with proc.stdin as stream:
            for i in range(frames):
                t = i/30
                u = .5-.5*math.cos(math.pi*i/max(1,frames-1))
                pan = direction*(u-.5)
                push = u if scene["number"]%3 else 1-u
                back = move(bg,1.055+.025*push,.019*pan,.008*u)
                front = move(fg,1.07+.057*push,.058*pan+.003*math.sin(t*1.4),
                             -.009*u,.006*math.sin(t*1.9))
                r,g,b,a = cv2.split(front)
                weight = a.astype("float32")/255
                frame = cv2.blendLinear(cv2.merge((r,g,b)),back,weight,1-weight)
                glow = cv2.resize(np.roll(light,int(13*pan),axis=1),(w,h))
                frame = cv2.addWeighted(frame,1,glow,.55+.22*math.sin(t*1.2),0)
                for x,y,z,phase in motes:
                    px = int(w*((x+.018*math.sin(t+phase*6)+pan*.12*z)%1))
                    py = int(h*((y-t*(.01+.024*z))%1))
                    radius = max(1,int(w*.003*z))
                    patch = frame[max(0,py-radius):py+radius+1,max(0,px-radius):px+radius+1]
                    power = z*(.5+.5*math.sin(phase*6+t*1.7))
                    cv2.add(patch,(55*power,40*power,20*power),dst=patch)
                stream.write(frame.tobytes())
    if proc.returncode:
        raise RuntimeError("Local parallax encode failed")
    tmp.replace(dest)
