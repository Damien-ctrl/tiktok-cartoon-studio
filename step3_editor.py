"""Render the episode manifest with FFmpeg, libass and a locally synthesized score."""
import array
import json
import math
import shutil
import subprocess
import wave
from pathlib import Path
from step2_media import HEADER, stamp, HANDLE, RENDERER
from step1_story import MIN_SECONDS, MAX_SECONDS

FONT = Path(__file__).resolve().parent/"assets/fonts/LiberationSans-Bold.ttf"
FPS = 30
OUTPUT = Path("output/final_tiktok.mp4")


def probe(path):
    return json.loads(subprocess.check_output([
        "ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)]))


def verify(path):
    data = probe(path)
    video = next(s for s in data["streams"] if s["codec_type"]=="video")
    audio = next(s for s in data["streams"] if s["codec_type"]=="audio")
    length = float(video["duration"])
    if ((video["width"],video["height"],video["avg_frame_rate"],video["codec_name"],
         audio["codec_name"]) != (1080,1920,"30/1","h264","aac") or
            not MIN_SECONDS<=length<=MAX_SECONDS or abs(float(audio["duration"])-length) > .035):
        raise ValueError("Unexpected video format, duration or A/V drift")
    return length


def piano(path):
    """Original eight-second repeating felt-key texture. Wrap decays across the seam."""
    sr = 24000
    buf = [0.]*(sr*8)
    for bar,chord in enumerate(((48,55,62,64),(45,52,60,67),(41,53,57,64),(43,50,59,62))):
        for delay,note in zip((0,.12,.48,1.16),chord):
            step = 2*math.pi*440*2**((note-69)/12)/sr
            off = int((bar*2+delay)*sr)
            for j in range(4*sr):
                t = j/sr
                env = min(1,t*100)*math.exp(-1.6*t)*min(1,(4-t)*8)
                v = math.sin(step*j)+.23*math.sin(2.002*step*j)+.08*math.sin(3.01*step*j)
                buf[(off+j)%len(buf)] += env*v
    with wave.open(str(path),"wb") as f:
        f.setparams((1,2,sr,0,"NONE","NONE"))
        gain = 24000/max(map(abs,buf))
        f.writeframes(array.array("h",(int(x*gain) for x in buf)).tobytes())


def event(a,b,text,y=1280,color="FFFFFF",size=74):
    clean = text.replace("\\","").replace("{","").replace("}","").replace("\n"," ")
    size = min(size, int(820/max(1,len(clean)*.66)))
    style = (rf"{{\an5\pos(540,{y})\b1\fs{size}\bord7\shad2\3c&H000000&\1c&H{color}&"
             r"\fscx88\fscy88\t(0,85,\fscx100\fscy100)}")
    return f"Dialogue: 0,{stamp(a,True)},{stamp(b,True)},Pop,,0,0,0,,{style}{clean}\n"


def render(folder, dest=OUTPUT):
    folder = Path(folder).resolve()
    dest = Path(dest).resolve()
    dest.parent.mkdir(exist_ok=True,parents=True)
    e = json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    if e["status"] not in ("MOCK","MEDIA_READY") or any(s["source"]=="fallback" for s in e["scenes"]):
        raise ValueError("Unapproved media or voice overrun")
    if not 18<=len(e["scenes"])<=22 or e.get("renderer")!=RENDERER or any(
        s.get("motion_source")!="procedural-rig" or s.get("framing")!=s.get("camera")
        for i,s in enumerate(e["scenes"])):
        raise ValueError("Rebuild media with 18 to 22 choreographed beats")
    fonts = folder/"caption-fonts"
    fonts.mkdir(exist_ok=True)
    shutil.copyfile(FONT,fonts/FONT.name)
    args = ["ffmpeg","-nostdin","-y","-loglevel","info","-nostats","-filter_complex_threads","2"]
    graph, streams, subs = [], [], [HEADER]
    frames = 0
    for i,s in enumerate(e["scenes"]):
        sound = folder/s["voiceover"]
        if e["status"]!="MOCK":
            stream = probe(folder/s["clip"])["streams"][0]
            if (stream["width"],stream["height"],stream["avg_frame_rate"],int(stream["nb_frames"]))!=(
                    1080,1920,"30/1",s["clip_frames"]):
                raise ValueError(f"Production beat {i+1} is not a full-resolution render")
        duration = float(probe(sound)["format"]["duration"])
        # Conform each voice track to a frame boundary before assigning camera time.
        # Keep breathing space on short lines and speed up only genuine overruns.
        count = round(s["seconds"]*FPS)
        if s["start_frame"]!=frames or s["end_frame"]!=frames+count:
            raise ValueError("Action and narration clocks diverged")
        if s["clip_frames"]!=count+(HANDLE if i<len(e["scenes"])-1 else 0):
            raise ValueError("Incorrect overlap handle")
        if abs(duration-count/FPS)>.001:
            raise ValueError("Voice slice does not match scene frame count")
        start = round(frames*10_000_000/FPS)
        frames += count
        words = json.loads(sound.with_suffix(".words.json").read_text(encoding="utf-8"))
        for j,(a,b,text) in enumerate(words):
            subs.append(event(start+a,start+b,text.upper(),color="00E6FF" if j%2 else "FFFFFF"))
        args += ["-threads","1","-i",s["clip"],"-i",s["voiceover"]]
        graph += [
            f"[{2*i}:v]fps=30,setsar=1,format=yuv444p,settb=1/30,setpts=N[v{i}]",
            f"[{2*i+1}:a]aresample=48000,aformat=channel_layouts=stereo,apad,"
            f"atrim=end_sample={count*1600},asetpts=N/SR/TB[a{i}]"]
        if i:
            transition = "fade"
            graph.append(f"[cut{i-1}][v{i}]xfade=transition={transition}:duration={HANDLE/FPS:.8f}:"
                         f"offset={(frames-count)/FPS:.6f}[cut{i}]")
        else:
            graph.append("[v0]null[cut0]")
        streams.append(f"[a{i}]")
    n = len(streams)
    length = frames/FPS
    ticks = round(length*10_000_000)
    p,total = e["part_number"],e["total_parts"]
    if total>1:
        subs.append(event(0,ticks,f"PART {p} OF {total}",220,"FFFFFF",60))
        if p<total:
            subs.append(event(ticks-28_000_000,ticks,f"FOLLOW FOR PART {p+1} ➔",890,"00E6FF",72))
    (folder/"pop.ass").write_text("".join(subs),encoding="utf-8-sig")
    piano(folder/"bed.wav")
    args += ["-stream_loop","-1","-i","bed.wav"]
    graph.append("".join(streams)+f"concat=n={n}:v=0:a=1[voice]")
    graph.append(f"[cut{n-1}]trim=end_frame={frames},scale=1080:1920,format=yuv420p[cut]")
    layers = ""
    if total>1:
        layers += "drawbox=x=316:y=163:w=448:h=114:c=black@0.72:t=fill,"
        if p<total:
            layers += f"drawbox=x=75:y=790:w=930:h=200:c=black@0.82:t=fill:enable='gte(t,{length-2.8})',"
    graph += [f"[cut]{layers}ass=pop.ass:fontsdir=caption-fonts[out]",
              f"[{2*n}:a]atrim=end_sample={frames*800},aresample=48000,volume=-20dB,"
              f"afade=out:st={length-1}:d=1[bed]",
              "[voice][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.96:latency=1[mix]"]
    tmp = dest.with_suffix(".partial.mp4")
    preset = "ultrafast" if e["status"]=="MOCK" else "veryfast"
    print(f"{RENDERER} 1080x1920 30 fps libx264 {preset} CRF 22, ASS Liberation Sans Bold",flush=True)
    result = subprocess.run(args+["-filter_complex",";".join(graph),"-map","[out]","-map","[mix]",
                         "-c:v","libx264","-preset",preset,
                         "-crf","22","-threads","4","-pix_fmt","yuv420p","-fps_mode","cfr",
                         "-c:a","aac","-b:a","160k","-movflags","+faststart",str(tmp)],
                   cwd=folder,stderr=subprocess.PIPE,text=True,encoding="utf-8",errors="replace")
    selected = [line for line in result.stderr.splitlines() if "fontselect:" in line]
    for line in selected:
        print(line,flush=True)
    if result.returncode:
        raise RuntimeError(result.stderr[-2000:])
    if not any("liberationsans-bold" in line.lower().replace(" ","") for line in selected):
        raise RuntimeError("Caption font substitution detected. Check bundled Liberation Sans Bold.")
    seconds = verify(tmp)
    if abs(seconds-length)>.02:
        raise ValueError(f"Expected {length}s, got {seconds}s")
    tmp.replace(dest)
    keys = ("number","parent_scene","narration","start_ticks","end_ticks","cue_ticks",
            "start_frame","end_frame","cue_frame","action","prop","camera","emotion",
            "speaker","speaker_side","secondary_character","secondary_emotion","detail","set_view","source","performance")
    timeline = [dict((k,beat[k]) for k in keys if k in beat) for beat in e["scenes"]]
    dest.with_name("choreography.json").write_text(json.dumps(
        dict(fps=FPS,ticks_per_second=10_000_000,beats=timeline),indent=2,ensure_ascii=False),
        encoding="utf-8")
    print(f"ffprobe PASS 1080x1920 H.264 AAC 30fps {seconds:.3f}s",flush=True)
    return dest
