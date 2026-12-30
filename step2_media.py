"""Process the oldest scripted episode. Offline: --dry-run --mock --parts 3."""
import asyncio
import html
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError

import database
from config import VOICES
from step1_story import cli

SIZE = (1080,1920)
CLASSIC = "https://image.pollinations.ai/prompt/"
_next_request = 0.0
FPS = 30
HANDLE = 6
SPACE_TIMEOUT = 45


def request_clip(scene,image,work):
    """The parent enforces one deadline across queue, generation and download."""
    shutil.copyfile(image,work/"key.png")
    spec = dict(prompt=scene.get("angle","")+". "+scene.get("motion",scene["visual"]),
                seconds=scene["seconds"]+.2,seed=scene["seed"],
                research=os.getenv("SVD_NONCOMMERCIAL_RESEARCH")=="true")
    env = {k:v for k,v in os.environ.items() if k.upper() in
           {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","LANG","LOCALAPPDATA","VIRTUAL_ENV"}}
    env.update(HOME=str(work),USERPROFILE=str(work),HF_HOME=str(work/"hf"),
               HF_HUB_DISABLE_IMPLICIT_TOKEN="1",GRADIO_ANALYTICS_ENABLED="False")
    try:
        subprocess.run([sys.executable,str(Path(__file__).with_name("space_motion.py").resolve())],
                       input=json.dumps(spec),text=True,env=env,cwd=work,check=True,
                       timeout=SPACE_TIMEOUT,capture_output=True)
        src = work/"response.mp4"
        # Reject empty, truncated or visually frozen returns.
        raw = subprocess.check_output(["ffmpeg","-v","error","-protocol_whitelist","file",
            "-i",str(src),"-vf","fps=3,scale=32:32,format=gray","-frames:v","12",
            "-f","rawvideo","-"],timeout=8)
        if len(raw)<4096 or not any(sum(abs(a-b) for a,b in zip(raw[:1024],raw[i:i+1024]))>2048
                                     for i in range(1024,len(raw),1024)):
            return None
        return src
    except (subprocess.SubprocessError,OSError):
        return None


def particles(work,scene):
    rng = random.Random(scene["seed"]+scene["number"])
    rain = "rain" in scene.get("motion","").lower().split()
    for plane in (0,1):
        im = Image.new("RGBA",(720,1280))
        draw = ImageDraw.Draw(im)
        for _ in range(160 if plane==0 else 48):
            x,y = rng.randrange(720),rng.randrange(1280)
            r = rng.randint(1,3) if not plane else rng.randint(4,11)
            a = rng.randint(65,155) if not plane else rng.randint(45,105)
            if rain:
                draw.line((x,y,x-5,y+12+3*r),(189,224,255,a),width=plane+1)
            else:
                draw.ellipse((x-r,y-r,x+r,y+r),fill=(255,220,149,a))
        im.filter(ImageFilter.GaussianBlur(0.55+plane*2)).save(work/f"plane{plane}.png")
    return rain


def motion_clip(scene,folder,mock,last):
    image = folder/scene["image"]
    dest = image.with_suffix(".mp4")
    frames = round(scene["seconds"]*FPS)+(0 if last else HANDLE)
    scene.update(clip=dest.name,clip_frames=frames)
    size = "360x640" if mock else "1080x1920"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        src = None if mock or scene["source"]!="classic" else request_clip(scene,image,work)
        def encode(inputs,graph):
            subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-filter_complex_threads","2",
                *inputs,"-filter_complex",graph,"-map","[out]","-an","-frames:v",str(frames),
                "-c:v","libx264","-threads","2","-preset","ultrafast" if mock else "veryfast",
                "-crf","17","-pix_fmt","yuv420p",str(work/"clip.mp4")],check=True,timeout=100)
            (work/"clip.mp4").replace(dest)
        if src:
            try:
                seconds = float(subprocess.check_output(["ffprobe","-v","error","-protocol_whitelist","file",
                    "-show_entries","format=duration","-of","csv=p=0",str(src)],timeout=6))
                if not .5<=seconds<=20:
                    raise ValueError("Invalid motion duration")
                encode(["-protocol_whitelist","file","-i",str(src)],
                       f"[0:v]setpts=(PTS-STARTPTS)*{frames/FPS/seconds:.9f},fps=30,"
                       "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                       "setsar=1,tpad=stop_mode=clone:stop_duration=0.4[out]")
                scene["motion_source"] = (work/"provider").read_text()
                return
            except (ValueError,OSError,subprocess.SubprocessError):
                pass
        rain = particles(work,scene)
        u = f"(0.5-0.5*cos(PI*on/{frames-1}))"
        zoom,x,y = [(f"1+0.16*{u}","0.5","0.36"),("1.14",u,"0.45"),
                    (f"1.16-0.15*{u}","0.55","0.5"),("1.15","0.5","1-"+u)][(scene["number"]-1)%4]
        far,near = ("-H*0.55+80*t","-H*0.75+175*t") if rain else ("-H*0.18-10*t","-H*0.22-36*t")
        w,h = map(int,size.split("x"))
        graph = (f"[0:v]format=yuv444p,zoompan=z='{zoom}':x='(iw-iw/zoom)*({x})':"
                 f"y='(ih-ih/zoom)*({y})':d={frames}:s={size}:fps=30,setsar=1[cam];"
                 f"[1:v]scale={w*2}:{h*2}[far];[2:v]scale={w*2}:{h*2}[near];"
                 f"[cam][far]overlay=x='-W*0.40+11*t':y='{far}'[mid];"
                 f"[mid][near]overlay=x='-W*0.28-33*t':y='{near}'[out]")
        encode(["-i",str(image),"-i",str(work/"plane0.png"),"-i",str(work/"plane1.png")],graph)
        scene["motion_source"] = "local-parallax"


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


async def narrate(scene,voice,base,mock):
    timing = base.with_suffix(".words.json")
    audio = base.with_suffix(".wav" if mock else ".mp3")
    if timing.exists() and audio.exists() and audio.stat().st_size:
        return json.loads(timing.read_text(encoding="utf-8"))
    words = []
    text = scene["narration"]
    if mock:
        tokens = text.split()
        dt = round(scene["seconds"]*10_000_000)//len(tokens)
        words = [(i*dt,(i+1)*dt,w) for i,w in enumerate(tokens)]
        with wave.open(str(audio),"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE","NONE"))
            wav.writeframes(bytes(round(scene["seconds"]*32000)))
    else:
        rate = "+14%" if len(text.split())>2.6*scene["seconds"] else "-3%"
        data,words = await edge_audio(text,voice,rate)
        tmp = audio.with_suffix(".partial.mp3")
        tmp.write_bytes(data)
        tmp.replace(audio)
    if not words or not audio.stat().st_size:
        raise RuntimeError("No timed speech returned")
    timing.write_text(json.dumps(words,ensure_ascii=False),encoding="utf-8")
    return words


async def build(e,folder,cfg,mock):
    folder.mkdir(parents=True,exist_ok=True)
    review = False
    # Complete speech first. Never mix voices or regenerate images on a TTS failure.
    voices = [e["voice"]]
    if e["part_number"]==1 and not mock:
        voices.extend(v for v in VOICES if v!=e["voice"])
    for voice in voices:
        try:
            for scene in e["scenes"]:
                base = folder / f'scene-{scene["number"]:02}-{voice}'
                words = await narrate(scene,voice,base,mock)
                captions(words,base)
                scene.update(voiceover=base.name+(".wav" if mock else ".mp3"),
                             srt=base.name+".srt",ass=base.name+".ass",
                             last_word_end_ticks=words[-1][1])
            e["voice"] = voice
            break
        except SpeechUnavailable:
            if voice==voices[-1]:
                raise
            print("Retrying the complete first episode with the alternate Edge voice.")
    for scene in e["scenes"]:
        base = folder / f'scene-{scene["number"]:02}'
        image = base.with_suffix(".png")
        marker = base.with_suffix(".source")
        if marker.exists() and marker.read_text()=="classic" and image.exists():
            source = "classic"
        else:
            source = await asyncio.to_thread(frame,scene,image,cfg,mock)
            marker.write_text(source)
        over = scene["last_word_end_ticks"] > scene["seconds"]*10_000_000
        # The editor can fit a modest overrun while preserving word sync.
        review |= scene["last_word_end_ticks"] > scene["seconds"]*12_500_000 or source=="fallback"
        scene.update(image=image.name,source=source,speech_overrun=over)
        if source in ("classic","mock"):
            await asyncio.to_thread(motion_clip,scene,folder,mock,scene is e["scenes"][-1])
            print(f'Shot {scene["number"]}: {scene["motion_source"]}',flush=True)
        if mock:
            with Image.open(image) as im:
                assert im.size==SIZE
                im.verify()
            words = json.loads((folder/scene["voiceover"]).with_suffix(".words.json").read_text())
            assert (folder/scene["srt"]).read_text(encoding="utf-8").count("-->")==len(words)
            assert (folder/scene["ass"]).read_text(encoding="utf-8-sig").count("Dialogue:")==len(words)
            assert words[0][0]==0 and not over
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
        words = await narrate({"narration":"Look closely","seconds":3}, "en-US-AvaNeural", base, False)
    assert len(attempts)==3 and base.with_suffix(".mp3").read_bytes()==b"offline fixture"
    assert fake.Communicate.call_args.kwargs["boundary"] == "WordBoundary"
    captions(words,base)
    srt = base.with_suffix(".srt").read_text(encoding="utf-8")
    ass = base.with_suffix(".ass").read_text(encoding="utf-8-sig")
    assert "00:00:00,125 --> 00:00:00,375\nLook" in srt
    assert "00:00:00,670 --> 00:00:01,090\nclosely" in srt
    assert "0:00:00.67,0:00:01.09,Pop" in ass
    print("PASS simulated Edge word offsets and SRT/ASS conversion")
    # A failure midway must replace the first voice on every scene.
    test = dict(part_number=1,voice=VOICES[0],scenes=[
        dict(number=i,narration="Look closely",seconds=3) for i in (1,2)])
    async def simulate(text,voice,rate):
        if voice==VOICES[0] and simulate.calls:
            raise SpeechUnavailable()
        simulate.calls += 1
        return b"fixture",words
    simulate.calls = 0
    with patch(__name__+".edge_audio",side_effect=simulate), patch(__name__+".frame",return_value="classic"), \
            patch(__name__+".motion_clip",side_effect=lambda scene,*_: scene.update(motion_source="mock")):
        await build(test,folder/"failover",{},False)
    assert test["voice"]==VOICES[1] and all(VOICES[1] in s["voiceover"] for s in test["scenes"])
    print("PASS whole-episode voice recovery")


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
