"""Process the oldest scripted episode. Offline: --dry-run --mock --parts 3."""
import asyncio
import html
import hashlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

import database
from config import VOICES
from step1_story import cli, MIN_SECONDS, MAX_SECONDS, art_direction, STYLE, choreography
import character_animator as rig
import bakery

SIZE = (1080,1920)
CLASSIC = "https://image.pollinations.ai/prompt/"
_next_request = 0.0
FPS = 30
HANDLE = 4
RENDERER = "storybook-v3"


def direct_beat(s):
    """Block Clara's action on the original narration clock, including the memory scenes."""
    detail = s["detail"]
    view = ("window","window","window","oven","oven","oven","oven","oven",
            "shelves","shelves","shelves","shelves","window","window","window","window",
            "shelves","shelves","shelves","shelves","window","window")[s["number"]-1]
    s.update(set_view=view,background="midnight bakery, "+view,
             speaker_side="left",performance=detail)
    if detail in ("lock","wait","taste","break","catch","dust","ponder"):
        s["book"] = False
    if detail in ("guide","ponder"):
        s["secondary_character"] = True
    if detail=="guide":
        s.update(action="hugging",secondary_emotion="warm_smile")
    if detail=="lock":
        s.update(action="walking",emotion="worried")
    if detail=="draw":
        s["emotion"] = "surprised"
    if detail=="read":
        s["emotion"] = "sad"
    if s["secondary_character"]:
        s["camera"] = "wide_two_shot"
    elif detail in ("read","listen","lift","trace","break","taste","draw"):
        s["camera"] = "closeup_emotion"
    else:
        s["camera"] = "medium_action"
    # Do not let an unrelated word (such as "gift") delay a staged gesture.
    if s["cue_frame"]>s["end_frame"]-s["start_frame"]-12:
        s.update(cue_frame=0,cue_ticks=s["start_ticks"])


def cache_entry(scene):
    identity = json.dumps([scene["prompt"],scene["seed"],scene["number"]],ensure_ascii=False)
    return Path(".motion-cache")/hashlib.sha256(identity.encode()).hexdigest()


def motion_clip(scene,folder,mock,last):
    frames = round(scene["seconds"]*FPS)+(0 if last else HANDLE)
    scene.update(clip=f'beat-{scene["number"]:02}.mp4',
                 clip_frames=frames,motion_source="procedural-rig")
    rig.render(scene,folder,frames,mock)


def placeholder(scene, dest):
    """Local storyboard plate. Never approve this as generated footage."""
    im = Image.new("RGB", SIZE, "#302448")
    draw = ImageDraw.Draw(im)
    x = 300 + (scene["seed"]+scene["number"]*37)%480
    draw.ellipse((x-210,425,x+210,845),fill="#ffce87")
    draw.polygon([(0,950),(320,690),(760,1100),(1080,800),(1080,1920),(0,1920)],
                 fill="#834761")
    draw.ellipse((-450,1230,1720,2500),fill="#412f56")
    im.save(dest,compress_level=1)


def classic_url(prompt):
    # Keep the prompt in one path segment even when a proxy decodes it first.
    clean = "".join(" " if c in "/\\?#%" or not c.isprintable() else c for c in prompt)
    return CLASSIC + quote(" ".join(clean.split()),safe="")


def frame(scene,dest,cfg,mock):
    global _next_request
    if mock:
        placeholder(scene,dest)
        return "mock"
    import requests
    url = classic_url(scene["prompt"])
    compact = False
    params = dict(width=576,height=1024,nologo="true",seed=scene["seed"])
    for attempt in range(4):
        delay = _next_request - time.monotonic()
        if delay>0:
            time.sleep(delay)
        _next_request = time.monotonic()+46
        try:
            with requests.get(url,params=params,timeout=(10,90),
                              allow_redirects=False) as res:
                if res.status_code==200:
                    with Image.open(io.BytesIO(res.content)) as im:
                        ImageOps.fit(im.convert("RGB"),SIZE,method=Image.Resampling.LANCZOS).save(dest)
                    return "classic"
                if res.status_code in (404,414):
                    if compact or attempt==3:
                        raise RuntimeError(f"Classic keyframe unavailable (HTTP {res.status_code}). Keeping prior review.")
                    url = classic_url(scene.get("background","lanterns")[:75]+" "+STYLE)
                    compact = True
                    print(f"Classic HTTP {res.status_code}, retrying compact prompt",flush=True)
                elif res.status_code not in (408,429,500,502,503,504):
                    raise RuntimeError(f"Pollinations returned {res.status_code}. Check access.")
        except (requests.Timeout,requests.ConnectionError,UnidentifiedImageError):
            pass
        if attempt < 3:
            _next_request += 2**attempt
    placeholder(scene,dest)
    return "fallback"


def stamp(ticks,ass=False):
    # Edge offsets are in 100 ns units. Round only at serialization.
    unit = 100_000 if ass else 10_000
    scale = 100 if ass else 1000
    seconds, frac = divmod((ticks+unit//2)//unit,scale)
    minutes, sec = divmod(seconds,60)
    h,m = divmod(minutes,60)
    if ass:
        return f"{h}:{m:02}:{sec:02}.{frac:02}"
    return f"{h:02}:{m:02}:{sec:02},{frac:03}"


HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Pop,Liberation Sans,78,&H00FFFFFF,&H0000FFFF,&H00171125,&H60000000,-1,0,0,0,100,100,0,0,1,5,2,2,80,120,430,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def captions(words,base):
    srt, ass = [], [HEADER]
    for i,(start,end,text) in enumerate(words,1):
        if end<=start or start<0:
            raise ValueError("Invalid word boundary")
        safe = text.replace("\n"," ").replace("\r"," ")
        srt.append(f"{i}\n{stamp(start)} --> {stamp(end)}\n{safe}\n\n")
        safe = safe.replace("\\","").replace("{","").replace("}","")
        pop = r"{\fscx85\fscy85\t(0,75,\fscx100\fscy100)}"
        ass.append(f"Dialogue: 0,{stamp(start,True)},{stamp(end,True)},Pop,,0,0,0,,{pop}{safe}\n")
    base.with_suffix(".srt").write_text("".join(srt),encoding="utf-8")
    base.with_suffix(".ass").write_text("".join(ass),encoding="utf-8-sig")


class SpeechUnavailable(RuntimeError):
    pass


async def edge_audio(text,voice,rate):
    import edge_tts
    for attempt in range(3):
        words, data = [], bytearray()
        try:
            async with asyncio.timeout(55):
                speech = edge_tts.Communicate(text,voice,rate=rate,boundary="WordBoundary")
                async for chunk in speech.stream():
                    if chunk["type"]=="audio":
                        data.extend(chunk["data"])
                    elif chunk["type"]=="WordBoundary":
                        start = chunk["offset"]
                        words.append((start,start+chunk["duration"],html.unescape(chunk["text"])))
                if not words or not data:
                    raise SpeechUnavailable("Missing audio or timing")
                return data,words
        except Exception as exc:
            if not (isinstance(exc,(OSError,SpeechUnavailable)) or
                    type(exc).__module__.split(".")[0] in ("edge_tts","aiohttp")):
                raise
            if attempt==2:
                raise SpeechUnavailable(f"{voice} unavailable after three attempts") from exc
            print(f"Edge TTS {type(exc).__name__}, retrying {voice}",flush=True)
            await asyncio.sleep((5,20)[attempt])


async def saved_take(text,voice,rate):
    if os.getenv("RESUME_MOTION")!="true":
        return await edge_audio(text,voice,rate)
    key = hashlib.sha256(json.dumps([voice,rate,text]).encode()).hexdigest()
    entry = Path(".motion-cache")/"speech"/key
    try:
        data = (entry/"take.mp3").read_bytes()
        timing = (entry/"words.json").read_bytes()
        if hashlib.sha256(data+timing).hexdigest()==(entry/"digest").read_text():
            words = json.loads(timing)
            print(f"Restored continuous narration {voice} {rate}",flush=True)
            return data,words
    except (OSError,ValueError):
        pass
    data,words = await edge_audio(text,voice,rate)
    timing = json.dumps(words).encode()
    entry.mkdir(parents=True,exist_ok=True)
    (entry/"take.mp3").write_bytes(data)
    (entry/"words.json").write_bytes(timing)
    (entry/"digest").write_text(hashlib.sha256(data+timing).hexdigest())
    Path(".motion-progress").write_text("narration")
    print("Checkpointed narration and word timings locally",flush=True)
    return data,words


def saved_frame(scene,image,cfg):
    entry = cache_entry(scene)
    key = entry/"key.png"
    try:
        if hashlib.sha256(key.read_bytes()).hexdigest()==(entry/"key.sha256").read_text():
            with Image.open(key) as im:
                im.verify()
            shutil.copyfile(key,image)
            print(f"Restored keyframe {scene['number']}",flush=True)
            return "classic"
    except (OSError,ValueError):
        pass
    source = frame(scene,image,cfg,False)
    if source=="classic":
        entry.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(image,key)
        (entry/"key.sha256").write_text(hashlib.sha256(key.read_bytes()).hexdigest())
        Path(".motion-progress").write_text("keyframe")
        print(f"Checkpointed keyframe {scene['number']} locally",flush=True)
    return source


async def soundtrack(e,folder,voice,mock):
    scenes = e["scenes"]
    lines = [" ".join(s["narration"].split()) for s in scenes]
    text = " ".join(lines)
    rate = -4
    if mock:
        words = []
        start = 0
        for line,s in zip(lines,scenes):
            tokens = line.split()
            dt = int(s["seconds"]*10_000_000)
            words.extend((start+i*dt//len(tokens),start+(i+1)*dt//len(tokens),w)
                         for i,w in enumerate(tokens))
            start += dt
        pcm = bytes(round(start/1e7*48000)*2)
    else:
        while True:
            data,words = await saved_take(text,voice,f"{rate:+d}%")
            pcm = subprocess.check_output(["ffmpeg","-v","error","-i","pipe:0","-ac","1",
                "-ar","48000","-f","s16le","-"],input=bytes(data),timeout=45)
            measured = max(len(pcm)/96000,words[-1][1]/1e7)
            if measured<=MAX_SECONDS or rate==6:
                break
            rate = min(6,math.ceil((100+rate)*measured/(MAX_SECONDS-1))-100) if rate==-4 else 6
            print(f"Take lasted {measured:.2f}s. Retrying {voice} at {rate:+d}%.",flush=True)
    e["speech_rate"] = f"{rate:+d}%"
    # Match by letters, so split contractions do not shift later boundaries.
    def norm(t):
        return "".join(c for c in t.casefold() if c.isalnum())
    if norm(text)!=norm("".join(w[2] for w in words)):
        raise SpeechUnavailable("Voice boundaries differ from narration")
    groups = []
    pos = 0
    for line in lines:
        remaining = len(norm(line))
        first = pos
        while remaining>0 and pos<len(words):
            remaining -= len(norm(words[pos][2]))
            pos += 1
        if remaining or first==pos:
            raise SpeechUnavailable("Invalid scene alignment")
        groups.append(words[first:pos])
    length = max(len(pcm)/96000,words[-1][1]/1e7)
    target = min(MAX_SECONDS,max(MIN_SECONDS,length))
    total = math.ceil(target*FPS)
    tempo = length/target
    if tempo!=1:
        # Fit the entire take once, retaining pitch and scaling the same word clock.
        print(f"Global tempo {tempo:.4f} for {target:.2f}s",flush=True)
        pcm = subprocess.check_output(["ffmpeg","-v","error","-f","s16le","-ar","48000","-ac","1",
            "-i","-","-af",f"apad=pad_dur=0.1,atempo={tempo}","-f","s16le","-"],input=pcm,timeout=45)
    if len(scenes) in (11,12) and all("emotion" in s for s in scenes):
        aligned = [[(round(a/tempo),round(b/tempo),w) for a,b,w in group] for group in groups]
        plan = choreography(scenes,aligned)
        if not 18<=len(plan)<=22:
            raise SpeechUnavailable("Insufficient words for the action timeline")
        scenes = [s for s,_ in plan]
        groups = [part for _,part in plan]
        tempo = 1
        e["scenes"] = scenes
        e["visual_beats"] = scenes
    cuts = [0]
    for i in range(1,len(groups)):
        midpoint = groups[i][0][0]
        left = len(groups)-i
        cuts.append(max(cuts[-1]+FPS,min(round(midpoint*FPS/1e7/tempo),total-left*FPS)))
    cuts.append(total)
    e["duration"] = total/FPS
    for scene,a,b,group in zip(scenes,cuts,cuts[1:],groups):
        base = folder / f'scene-{scene["number"]:02}-{voice}'
        with wave.open(str(base.with_suffix(".wav")),"wb") as wav:
            wav.setparams((1,2,48000,0,"NONE","NONE"))
            wav.writeframes(pcm[a*3200:b*3200].ljust((b-a)*3200,bytes(1)))
        # Caption offsets may cross a cut. The editor restores absolute time.
        offset = round(a*1e7/FPS)
        timed = [(round(x/tempo)-offset,round(y/tempo)-offset,t) for x,y,t in group]
        base.with_suffix(".words.json").write_text(json.dumps(timed),encoding="utf-8")
        captions([(max(0,x),max(1,y),t) for x,y,t in timed],base)
        scene.update(start_frame=a,end_frame=b,cue_frame=max(0,round(scene.get("cue_ticks",offset)*FPS/1e7)-a),
                     seconds=(b-a)/FPS,voiceover=base.name+".wav",srt=base.name+".srt",
                     ass=base.name+".ass",last_word_end_ticks=timed[-1][1])


async def build(e,folder,cfg,mock):
    folder.mkdir(parents=True,exist_ok=True)
    review = False
    # Complete speech first. Never mix voices or regenerate images on a TTS failure.
    for i,s in enumerate(e["scenes"],1):
        art_direction(e,s,i)
    voices = [e["voice"]]
    if e["part_number"]==1 and not mock:
        voices.extend(v for v in VOICES if v!=e["voice"])
    for voice in voices:
        try:
            await soundtrack(e,folder,voice,mock)
            print(f"Continuous narration: {voice}, {e['speech_rate']}, {len(e['scenes'])} scenes, {e['duration']:.2f}s, mock={mock}",flush=True)
            e["voice"] = voice
            break
        except SpeechUnavailable:
            if voice==voices[-1]:
                raise
            print("Retrying the complete first episode with the alternate Edge voice.")
    e["renderer"] = RENDERER
    clara = e.get("title")=="The Hidden Page" and e["part_number"]==1
    print(f"Render {RENDERER}, mock={mock}, illustrated bakery={clara}, beats={len(e['scenes'])}",flush=True)
    backgrounds = {}
    for index,scene in enumerate(e["scenes"]):
        if clara:
            direct_beat(scene)
        rig.layout(scene,index)
        base = folder / f'scene-{scene["number"]:02}'
        image = base.with_suffix(".png")
        key = scene["set_view"] if clara else scene["prompt"]
        if key in backgrounds:
            source,previous = backgrounds[key]
            shutil.copyfile(previous,image)
        else:
            if clara:
                bakery.plate(key,image)
                source = "local-illustration"
            elif not mock and os.getenv("RESUME_MOTION")=="true":
                source = await asyncio.to_thread(saved_frame,scene,image,cfg)
            else:
                source = await asyncio.to_thread(frame,scene,image,cfg,mock)
            backgrounds[key] = source,image
        if source=="fallback":
            raise RuntimeError("Classic background unavailable. Review preserved.")
        scene.update(image=image.name,source=source,speech_overrun=False)
        if source in ("classic","mock","local-illustration"):
            await asyncio.to_thread(motion_clip,scene,folder,mock,scene is e["scenes"][-1])
            print(f'Shot {scene["number"]}: {scene["motion_source"]} {source} '
                  f'{scene["camera"]} {scene["action"]} {scene.get("detail","")}',flush=True)
        if mock:
            with Image.open(image) as im:
                assert im.size==SIZE
                im.verify()
            words = json.loads((folder/scene["voiceover"]).with_suffix(".words.json").read_text())
            assert (folder/scene["srt"]).read_text(encoding="utf-8").count("-->")==len(words)
            assert (folder/scene["ass"]).read_text(encoding="utf-8-sig").count("Dialogue:")==len(words)
            assert words[-1][1]>0
    e["status"] = "MOCK" if mock else "REVIEW" if review else "MEDIA_READY"
    (folder/"manifest.json").write_text(json.dumps(e,ensure_ascii=False,indent=2),encoding="utf-8")


def process(path,output,cfg,mock):
    with database.connect(path) as conn:
        # Serialize consumers so two workers cannot spend generation quota on one scene.
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("""SELECT * FROM episodes WHERE status IN ('SCRIPTED','REVIEW')
                              ORDER BY id LIMIT 1""").fetchone()
        if not row:
            raise RuntimeError("No pending episode. Run step1_story.py first.")
        e = json.loads(row["script_json"])
        folder = Path(output)/e["series_id"]/f'part-{e["part_number"]:02}'
        asyncio.run(build(e,folder,cfg,mock))
        if mock:
            check_busy(e["scenes"][0],folder)
            asyncio.run(check_word_stream(folder))
        script = json.loads(row["script_json"])
        script["voice"] = e["voice"]
        conn.execute("UPDATE series SET voice=? WHERE series_id=?",(e["voice"],row["series_id"]))
        conn.execute("UPDATE episodes SET status=?,script_json=? WHERE id=?",
                     (e["status"],json.dumps(script,ensure_ascii=False),row["id"]))
        print(e["status"],folder.name if mock else folder/"manifest.json")


async def check_word_stream(folder):
    """Test Edge event parsing and both subtitle formats without calling Edge."""
    from unittest.mock import Mock, patch

    attempts = []
    async def events():
        attempts.append(1)
        if len(attempts)==1:
            yield {"type":"audio","data":b"partial"}
            error = type("ConnectionClosedBeforeAudio",(Exception,),{"__module__":"edge_tts.exceptions"})
            raise error("1006")
        if len(attempts)==2:
            return
        yield {"type":"audio","data":b"offline fixture"}
        yield {"type":"WordBoundary","offset":1_250_000,"duration":2_500_000,"text":"Look"}
        yield {"type":"WordBoundary","offset":6_700_000,"duration":4_200_000,"text":"closely"}

    fake = Mock()
    fake.Communicate.return_value.stream = events
    base = folder/"word-test"
    with patch.dict("sys.modules", {"edge_tts":fake}), patch.object(asyncio,"sleep"):
        data,words = await edge_audio("Look closely","en-US-AvaNeural","-4%")
    assert len(attempts)==3 and data==b"offline fixture"
    assert fake.Communicate.call_args.kwargs["boundary"] == "WordBoundary"
    captions(words,base)
    srt = base.with_suffix(".srt").read_text(encoding="utf-8")
    ass = base.with_suffix(".ass").read_text(encoding="utf-8-sig")
    assert "00:00:00,125 --> 00:00:00,375\nLook" in srt
    assert "00:00:00,670 --> 00:00:01,090\nclosely" in srt
    assert "0:00:00.67,0:00:01.09,Pop" in ass
    print("PASS simulated Edge word offsets and SRT/ASS conversion")
    assert fake.Communicate.call_args.kwargs["rate"]=="-4%"


def check_busy(scene,folder):
    """Exercise the real retry branch against a local fake, with no network or delay."""
    from unittest.mock import MagicMock, patch
    fake = MagicMock()
    fake.get.return_value.__enter__.return_value.status_code = 503
    cfg = {}
    dest = folder/"fallback.png"
    with patch.dict("sys.modules",{"requests":fake}), patch.object(time,"sleep") as sleep, \
            patch.object(time,"monotonic",return_value=100), patch(__name__+"._next_request",0):
        source = frame(scene,dest,cfg,False)
        assert source=="fallback" and fake.get.call_count==4
        assert [call.args[0] for call in sleep.call_args_list]==[47,48,50]
        assert fake.get.call_args.kwargs["params"]["seed"]==scene["seed"]
        with Image.open(dest) as im:
            assert im.size==SIZE
        response = fake.get.return_value.__enter__.return_value
        response.status_code = 200
        buf = io.BytesIO()
        Image.new("RGB",(576,1024),"orange").save(buf,"PNG")
        response.content = buf.getvalue()
        assert frame(scene,dest,cfg,False)=="classic"
        assert sleep.call_args.args==(46,)
        assert fake.get.call_args.args[0].startswith(CLASSIC)
        assert "headers" not in fake.get.call_args.kwargs
        with Image.open(dest) as im:
            assert im.size==SIZE and im.getpixel((0,0))==(255,165,0)
        fixture = dict(scene,prompt="Fox in a red/blue coat\r\nEyes? #1% " + "snow "*180)
        response404 = MagicMock(status_code=404)
        fake.get.return_value.__enter__.side_effect = [response404,response]
        assert frame(fixture,dest,cfg,False)=="classic"
        first,second = [call.args[0] for call in fake.get.call_args_list[-2:]]
        assert len(second)<len(first) and second.startswith(CLASSIC)
        assert all(code not in first for code in ("%0A","%0D","%2F","%23","%3F","%25"))
        assert sleep.call_args.args==(47,)
        print("PASS simulated Classic 404 recovery")
    print("PASS Classic spacing, retry, fallback and local 1080x1920 upscale")


if __name__=="__main__":
    cli(process)
