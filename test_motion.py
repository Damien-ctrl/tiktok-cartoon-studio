"""Offline rig and encoder regression test with a synthetic audio envelope."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

import cv2
import numpy as np

import character_animator as rig
import step2_media as media


def check(folder):
    scene = dict(number=1,seed=19,background="rainy city street at dusk",
                 image="plate.png",voiceover="take.wav",variant=0,seconds=3,
                 emotion="worried",prop="letter")
    media.placeholder(scene,folder/scene["image"])
    t = np.arange(144000)/48000
    pcm = np.sin(t*2*np.pi*210)*np.select([t<1,t<2],[0,3500],14000)
    with wave.open(str(folder/"take.wav"),"wb") as w:
        w.setparams((1,2,48000,0,"NONE","NONE"))
        w.writeframes(pcm.astype("<i2").tobytes())
    levels = rig.envelope(folder/"take.wav",99)
    assert levels[8]==levels[-1]==0 and .1<levels[45]<.5 and levels[75]>.9
    gaps = np.diff(rig.blinks(17,45))
    assert gaps.min()>=2.5 and gaps.max()<=4
    def pose(level,emotion="worried",hits=()):
        frame = np.zeros((960,540,3),np.uint8)
        rig.actor(frame,270,400,2.5,1,level,emotion,hits)
        return frame
    assert len({pose(0,mood).tobytes() for mood in rig.EMOTIONS})==5
    assert np.any(pose(0)[450:540]!=pose(1)[450:540])
    assert np.any(pose(0)[355:440]!=pose(0,hits=[1])[355:440])
    for i in range(2):
        rig.layout(scene,i)
        media.motion_clip(scene,folder,False,True)
        path = folder/scene["clip"]
        info = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams",
            "-of","json",str(path)]))["streams"][0]
        assert (info["width"],info["height"],info["avg_frame_rate"],info["nb_frames"])==(
            1080,1920,"30/1","90")
        cap = cv2.VideoCapture(str(path))
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES,24)
            ok,a = cap.read()
            cap.set(cv2.CAP_PROP_POS_FRAMES,65)
            ok2,b = cap.read()
            assert ok and ok2 and np.mean(cv2.absdiff(a,b))>1
        finally:
            cap.release()
        print("PASS",scene["framing"],"1080x1920 30fps")
    print("PASS WAV response, five emotions, blinking and motion")


if __name__=="__main__":
    if sys.argv[1:]!=["--dry-run","--mock"]:
        raise SystemExit("Use --dry-run --mock")
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp))
