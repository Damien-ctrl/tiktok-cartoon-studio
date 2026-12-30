"""Process the oldest scripted episode. Offline: --dry-run --mock --parts 3."""
import asyncio
import html
import io
import json
import time
import wave
from pathlib import Path
from urllib.parse import quote, urlsplit

from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

import database
from step1_story import cli

SIZE = (1080,1920)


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


def frame(scene,dest,cfg,mock):
    if mock:
        placeholder(scene,dest)
        return "mock"
    import requests
    base = cfg["POLLINATIONS_URL"]
    parsed = urlsplit(base)
    if (parsed.scheme!="https" or parsed.netloc not in ("pollinations.ai","gen.pollinations.ai")
            or "{encoded_prompt}" not in parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Expected an HTTPS Pollinations path with {encoded_prompt}")
    url = base.replace("{encoded_prompt}",quote(scene["prompt"],safe=""))
    headers = {}
    if cfg.get("POLLINATIONS_API_KEY"):
        headers["Authorization"] = "Bearer "+cfg["POLLINATIONS_API_KEY"]
    params = dict(width=1080,height=1920,nologo="true",seed=scene["seed"])
    for attempt in range(4):
        try:
            with requests.get(url,headers=headers,params=params,timeout=(10,90),
                              allow_redirects=False) as res:
                if res.status_code==200:
                    with Image.open(io.BytesIO(res.content)) as im:
                        ImageOps.fit(im.convert("RGB"),SIZE,method=Image.Resampling.LANCZOS).save(dest)
                    return "pollinations"
                if res.status_code not in (408,429,500,502,503,504):
                    raise RuntimeError(f"Pollinations returned {res.status_code}. Check access.")
        except (requests.Timeout,requests.ConnectionError,UnidentifiedImageError):
            pass
        if attempt < 3:
            time.sleep(2**attempt)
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


async def narrate(scene,voice,base,mock):
    timing = base.with_suffix(".words.json")
    audio = base.with_suffix(".wav" if mock else ".mp3")
    if timing.exists() and audio.exists() and audio.stat().st_size:
        return json.loads(timing.read_text(encoding="utf-8"))
    words = []
    text = scene["narration"]
    if mock:
        tokens = text.split()
        dt = scene["seconds"]*10_000_000//len(tokens)
        words = [(i*dt,(i+1)*dt,w) for i,w in enumerate(tokens)]
        with wave.open(str(audio),"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE","NONE"))
            wav.writeframes(bytes(scene["seconds"]*32000))
    else:
        import edge_tts
        speech = edge_tts.Communicate(text,voice,rate="-3%",boundary="WordBoundary")
        with audio.open("wb") as out:
            async for chunk in speech.stream():
                if chunk["type"]=="audio":
                    out.write(chunk["data"])
                elif chunk["type"]=="WordBoundary":
                    start = chunk["offset"]
                    words.append((start,start+chunk["duration"],html.unescape(chunk["text"])))
    if not words or not audio.stat().st_size:
        raise RuntimeError("No timed speech returned")
    timing.write_text(json.dumps(words,ensure_ascii=False),encoding="utf-8")
    return words


async def build(e,folder,cfg,mock):
    folder.mkdir(parents=True,exist_ok=True)
    review = False
    for scene in e["scenes"]:
        base = folder / f'scene-{scene["number"]:02}'
        image = base.with_suffix(".png")
        marker = base.with_suffix(".source")
        if marker.exists() and marker.read_text()=="pollinations" and image.exists():
            source = "pollinations"
        else:
            source = await asyncio.to_thread(frame,scene,image,cfg,mock)
            marker.write_text(source)
        words = await narrate(scene,e["voice"],base,mock)
        captions(words,base)
        over = words[-1][1] > scene["seconds"]*10_000_000
        # The editor can fit a modest overrun while preserving word sync.
        review |= words[-1][1] > scene["seconds"]*12_500_000 or source=="fallback"
        scene.update(image=image.name,source=source,voiceover=base.name+(".wav" if mock else ".mp3"),
                     srt=base.name+".srt",ass=base.name+".ass",speech_overrun=over,
                     last_word_end_ticks=words[-1][1])
        if mock:
            with Image.open(image) as im:
                assert im.size==SIZE
                im.verify()
            assert base.with_suffix(".srt").read_text(encoding="utf-8").count("-->")==len(words)
            assert base.with_suffix(".ass").read_text(encoding="utf-8-sig").count("Dialogue:")==len(words)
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
        conn.execute("UPDATE episodes SET status=? WHERE id=?",(e["status"],row["id"]))
        print(e["status"],folder.name if mock else folder/"manifest.json")


async def check_word_stream(folder):
    """Test Edge event parsing and both subtitle formats without calling Edge."""
    from unittest.mock import Mock, patch

    async def events():
        yield {"type":"audio","data":b"offline fixture"}
        yield {"type":"WordBoundary","offset":1_250_000,"duration":2_500_000,"text":"Look"}
        yield {"type":"WordBoundary","offset":6_700_000,"duration":4_200_000,"text":"closely"}

    fake = Mock()
    fake.Communicate.return_value.stream = events
    base = folder/"word-test"
    with patch.dict("sys.modules", {"edge_tts":fake}):
        words = await narrate({"narration":"Look closely"}, "en-US-AvaNeural", base, False)
    assert fake.Communicate.call_args.kwargs["boundary"] == "WordBoundary"
    captions(words,base)
    srt = base.with_suffix(".srt").read_text(encoding="utf-8")
    ass = base.with_suffix(".ass").read_text(encoding="utf-8-sig")
    assert "00:00:00,125 --> 00:00:00,375\nLook" in srt
    assert "00:00:00,670 --> 00:00:01,090\nclosely" in srt
    assert "0:00:00.67,0:00:01.09,Pop" in ass
    print("PASS simulated Edge word offsets and SRT/ASS conversion")


def check_busy(scene,folder):
    """Exercise the real retry branch against a local fake, with no network or delay."""
    from unittest.mock import MagicMock, patch
    fake = MagicMock()
    fake.get.return_value.__enter__.return_value.status_code = 503
    cfg = {"POLLINATIONS_URL":"https://pollinations.ai/image/{encoded_prompt}"}
    dest = folder/"fallback.png"
    with patch.dict("sys.modules",{"requests":fake}), patch.object(time,"sleep") as sleep:
        source = frame(scene,dest,cfg,False)
        assert source=="fallback" and fake.get.call_count==4
        assert [call.args[0] for call in sleep.call_args_list]==[1,2,4]
        assert fake.get.call_args.kwargs["params"]["seed"]==scene["seed"]
        with Image.open(dest) as im:
            assert im.size==SIZE
    print("PASS simulated HTTP 503 backoff and Pillow fallback")


if __name__=="__main__":
    cli(process)
