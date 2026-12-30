"""Offline rig and encoder regression test with a synthetic audio envelope."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave
from unittest.mock import patch

import cv2
import numpy as np

import character_animator as rig
import step2_media as media
import step1_story as story


def check_choreography():
    lines = [
        ("I walked beside the lantern", "then ran under the umbrella"),
        ("A girl sat alone on a bench", "crying as her shoulders shook"),
        ("I handed her a gift box", "and she hugged her friend"),
        ("She waved with a flower", "then knelt beside a small puppy"),
        ("I jumped for joy", "then looked back at the backpack"),
        ("I whispered to my mother", "and offered her the letter"),
    ]*2
    scenes,groups = [],[]
    now = 0
    for i,clauses in enumerate(lines[:11]):
        group = []
        for clause in clauses:
            tokens = clause.split()
            for j,word in enumerate(tokens):
                group.append((now+j*30000000//len(tokens),now+(j+1)*30000000//len(tokens),word))
            now += 30000000
        groups.append(group)
        scenes.append(dict(emotion="hopeful",number=i+1))
    beats = story.choreography(scenes,groups)
    assert all(b["speaker"]=="narrator" for b,_ in beats)
    line = "She whispered please stay here beside me"
    spoken = [(i*100,(i+1)*100,w) for i,w in enumerate(line.split())]
    for role in ("protagonist","secondary"):
        scene = dict(emotion="worried",beats=[dict(speaker="narrator",text="She whispered,"),
                    dict(speaker=role,text="“Please stay here beside me.”")])
        (intro,_),(reply,_) = story.choreography([scene],[spoken])
        assert intro["speaker"]=="narrator" and reply["speaker"]==role
        assert reply["start_ticks"]==200 and reply["secondary_character"]
    assert len(beats)==22 and [w for _,part in beats for w in part]==[w for g in groups for w in g]
    assert {b["action"] for b,_ in beats}==set(story.ACTIONS)
    assert {b["prop"] for b,_ in beats}==set(story.PROPS)
    assert {b["camera"] for b,_ in beats}==set(story.CAMERAS)
    assert beats[3][0]["speaker_side"]=="right" and beats[3][0]["secondary_character"]
    for b,part in beats:
        assert b["cue_ticks"] in {w[0] for w in part}
        assert b["secondary_emotion"] in rig.EMOTIONS
        frame = np.zeros((960,540,3),np.uint8)
        rig.actor(frame,270,400,1.2,1,.2,b["emotion"],[],prop=b["prop"],
                  action=b["action"],progress=.5,clock=.3)
        rig.draw_prop(rig.Pen(frame,270,430,1),b["prop"],.6)
    print("PASS 22 aligned beats, all actions, props and camera modes")


def check(folder):
    scene = dict(number=1,seed=19,background="rainy city street at dusk",
                 image="plate.png",voiceover="take.wav",variant=0,seconds=3,
                 emotion="worried",prop="envelope_letter")
    media.placeholder(scene,folder/scene["image"])
    t = np.arange(144000)/48000
    pcm = np.sin(t*2*np.pi*210)*np.select([t<1,t<2],[0,3500],14000)
    pcm[70*1600:71*1600] = 40
    with wave.open(str(folder/"take.wav"),"wb") as w:
        w.setparams((1,2,48000,0,"NONE","NONE"))
        w.writeframes(pcm.astype("<i2").tobytes())
    levels = rig.envelope(folder/"take.wav",99)
    assert levels[69]>.1 and levels[70]==0 and levels[71]>.1
    for role in ("narrator","protagonist","secondary"):
        for side in ("left","right"):
            calls = []
            def capture(frame,x,y,size,t,voice,emotion,hits,partner=False,**kwargs):
                calls.append((partner,voice))
            trial = dict(scene,speaker=role,speaker_side=side,secondary_character=True,
                         framing="wide_two_shot",clip="trial.mp4")
            with patch.object(rig,"actor",capture):
                rig.render(trial,folder,72,True)
            assert len(calls)==144
            for i in (0,69,70,71):
                voices = dict(calls[2*i:2*i+2])
                for partner,name in enumerate(("protagonist","secondary")):
                    assert (voices[partner]>0)==(role==name and i in (69,71))
    print("PASS narration, dialogue on both sides and one-frame quiet gap")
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
        check_choreography()
        check(Path(temp))
