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
from step1_story import cli, MIN_SECONDS, MAX_SECONDS

SIZE = (1080,1920)
CLASSIC = "https://image.pollinations.ai/prompt/"
_next_request = 0.0
FPS = 30
HANDLE = 9
SPACE_TIMEOUT = 180


def request_clip(scene,image,work,name,timeout):
    stop = time.monotonic()+timeout
    spec = dict(space=name,prompt=scene["angle"]+". "+scene["motion"],
                seconds=2,seed=scene["seed"])
    env = {k:v for k,v in os.environ.items() if k.upper() in
           {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","LANG","LOCALAPPDATA","VIRTUAL_ENV","HF_TOKEN"}}
    env.update(HOME=str(work),USERPROFILE=str(work),HF_HOME=str(work/"hf"),
               HF_HUB_DISABLE_IMPLICIT_TOKEN="1",GRADIO_ANALYTICS_ENABLED="False")
    result = subprocess.run([sys.executable,str(Path(__file__).with_name("space_motion.py").resolve())],
        input=json.dumps(spec),text=True,env=env,cwd=work,timeout=timeout,capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "Worker failed")
    src = work/"response.mp4"
    raw = subprocess.check_output(["ffmpeg","-v","error","-protocol_whitelist","file",
        "-i",str(src),"-vf","fps=3,scale=32:32,format=gray","-frames:v","18",
        "-f","rawvideo","-"],timeout=max(.01,min(8,stop-time.monotonic())))
    if sum(sum(abs(a-b) for a,b in zip(raw[i-1024:i],raw[i:i+1024]))>1024
           for i in range(1024,len(raw),1024))<3:
        raise ValueError("Static or truncated video")
    return src


def cache_entry(scene):
    identity = json.dumps([scene["prompt"],scene["seed"],scene["number"]],ensure_ascii=False)
    return Path(".motion-cache")/hashlib.sha256(identity.encode()).hexdigest()


def restore_clip(scene,image):
    from space_motion import SPACES
    entry = cache_entry(scene)
    try:
        meta = json.loads((entry/"source.json").read_text())
        video = entry/"source.mp4"
        if meta["provider"] not in SPACES or hashlib.sha256(video.read_bytes()).hexdigest()!=meta["sha256"]:
            return
        with Image.open(entry/"key.png") as im:
            im.verify()
        shutil.copyfile(entry/"key.png",image)
        scene["resumed"] = meta["provider"]
    except (OSError,ValueError,KeyError,TypeError):
        return


def checkpoint_clip(scene,image,src,name):
    entry = cache_entry(scene)
    entry.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(image,entry/"key.png")
    shutil.copyfile(src,entry/"source.mp4")
    (entry/"source.json").write_text(json.dumps(dict(provider=name,
        sha256=hashlib.sha256(src.read_bytes()).hexdigest())))
    Path(".motion-progress").write_text("new clips")


# Conservative quota reservations, not clip durations. None means unverified.
# LTX asks for 60 XL seconds (120 quota seconds) even at 2 seconds.
QUOTA_SECONDS = {"Lightricks/ltx-video-distilled":120,
                 "prithivMLmods/Wan2.2-Fast":None,
                 "DeepRat/LTX-Video-ZeroGPU-Optimized":None}


def select_heroes(scenes):
    climax = next((s for s in scenes[1:-1] if s.get("role")=="climax"),scenes[-2])
    return {scenes[0]["number"],climax["number"],scenes[-1]["number"]}


def motion_clip(scene,folder,mock,last,budget_state=None):
    from space_motion import SPACES
    from parallax import animate
    image = folder/scene["image"]
    dest = image.with_suffix(".mp4")
    frames = round(scene["seconds"]*FPS)+(0 if last else HANDLE)
    scene.update(clip=dest.name,clip_frames=frames)
    if budget_state is None:
        budget_state = {"remaining":44,"blocked":False}
    deadline = time.monotonic()+SPACE_TIMEOUT
    restored = scene.get("resumed")
    attempts = [(-1,restored)] if restored and not mock else []
    if (not mock and scene.get("hero") and not budget_state["blocked"]
            and os.getenv("HF_TOKEN") and scene["source"]=="classic"):
        for name in SPACES:
            charge = QUOTA_SECONDS.get(name)
            if charge and charge<=min(14,budget_state["remaining"]):
                attempts.append((0,name))
                break
        else:
            print(f"Hero {scene['number']}: no verified Space within 14 quota seconds",flush=True)
    for i,name in attempts:
        budget = deadline-time.monotonic()-12
        if budget<=0:
            break
        if i>=0:
            budget_state["remaining"] -= QUOTA_SECONDS[name]
        print(f"Shot {scene['number']} {'restoring' if i<0 else 'requesting'} {name}",flush=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            work = Path(tmp)
            shutil.copyfile(image,work/"key.png")
            try:
                src = cache_entry(scene)/"source.mp4" if i<0 else request_clip(scene,image,work,name,budget)
                graph = ("scale=540:960:force_original_aspect_ratio=decrease,"
                         "pad=540:960:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                         "minterpolate=fps=30:mi_mode=blend,scale=1080:1920:flags=lanczos")
                subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-stream_loop","-1",
                    "-protocol_whitelist","file","-i",str(src),"-vf",graph,"-an","-frames:v",str(frames),
                    "-c:v","libx264","-threads","2","-preset","veryfast","-crf","17","-pix_fmt","yuv420p",
                    str(work/"clip.mp4")],check=True,timeout=max(.1,deadline-time.monotonic()))
                (work/"clip.mp4").replace(dest)
                if i>=0 and os.getenv("RESUME_MOTION")=="true":
                    checkpoint_clip(scene,image,src,name)
                scene["motion_source"] = name
                return
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                message = str(exc).replace(os.getenv("HF_TOKEN") or "[unset]","[redacted]").replace("::",": :")
                print(f"Shot {scene['number']} {name} {type(exc).__name__}: {message}",flush=True)
                if any(k in message.lower() for k in ("quota","runs limit","rate limit")):
                    budget_state["blocked"] = True
                    print("ZeroGPU unavailable. Remaining shots use cached or local motion.",flush=True)
                    break
    animate(image,dest,scene,frames,mock)
    scene["motion_source"] = "local-depth-parallax"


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
                    # Retain the character description, camera and action on long-path errors.
                    url = classic_url(" ".join((scene["prompt"].split("\n",1)[0][:180],
                        scene.get("angle",""),scene.get("visual","")[:130],
                        scene.get("motion","")[:90],"3D animated film still, vertical, no text")))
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
Style: Pop,Arial,78,&H00FFFFFF,&H0000FFFF,&H00171125,&H60000000,-1,0,0,0,100,100,0,0,1,5,2,2,80,120,430,1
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
    cuts = [0]
    for i in range(1,len(groups)):
        midpoint = (groups[i-1][-1][1]+groups[i][0][0])/2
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
        scene.update(seconds=(b-a)/FPS,voiceover=base.name+".wav",srt=base.name+".srt",
                     ass=base.name+".ass",last_word_end_ticks=timed[-1][1])


async def build(e,folder,cfg,mock):
    folder.mkdir(parents=True,exist_ok=True)
    review = False
    # Complete speech first. Never mix voices or regenerate images on a TTS failure.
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
    heroes = select_heroes(e["scenes"])
    budget_state = {"remaining":44,"blocked":False}
    print("Hero scenes",sorted(heroes),"with a 14-second quota ceiling each",flush=True)
    for scene in e["scenes"]:
        scene["hero"] = scene["number"] in heroes
        base = folder / f'scene-{scene["number"]:02}'
        image = base.with_suffix(".png")
        marker = base.with_suffix(".source")
        if not mock and os.getenv("RESUME_MOTION")=="true":
            restore_clip(scene,image)
        if scene.get("resumed") or (marker.exists() and marker.read_text()=="classic" and image.exists()):
            source = "classic"
        else:
            if not mock and os.getenv("RESUME_MOTION")=="true":
                source = await asyncio.to_thread(saved_frame,scene,image,cfg)
            else:
                source = await asyncio.to_thread(frame,scene,image,cfg,mock)
            marker.write_text(source)
        if source=="fallback":
            raise RuntimeError("Classic keyframe unavailable. Cannot create real video.")
        scene.update(image=image.name,source=source,speech_overrun=False)
        if source in ("classic","mock"):
            await asyncio.to_thread(motion_clip,scene,folder,mock,scene is e["scenes"][-1],budget_state)
            print(f'Shot {scene["number"]}: {scene["motion_source"]}',flush=True)
        if mock:
            with Image.open(image) as im:
                assert im.size==SIZE
                im.verify()
            words = json.loads((folder/scene["voiceover"]).with_suffix(".words.json").read_text())
            assert (folder/scene["srt"]).read_text(encoding="utf-8").count("-->")==len(words)
            assert (folder/scene["ass"]).read_text(encoding="utf-8-sig").count("Dialogue:")==len(words)
            assert abs(words[0][0])<=1e7/FPS and words[-1][1]<=round(scene["seconds"]*1e7)+1e7/FPS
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
