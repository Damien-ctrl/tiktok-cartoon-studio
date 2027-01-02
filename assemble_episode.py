"""Build one vertical cut from a saved Muse pack. No publishing or database access."""
import argparse
import asyncio
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from step2_media import edge_audio, HEADER
from step3_editor import FONT, event, piano, probe

ROOT = Path(__file__).resolve().parent
SR, FPS = 24000, 30
SAMPLES = SR // FPS
PCM = ["-ar", str(SR), "-ac", "1", "-f", "s16le"]
VOICES = {"Andrew": "en-US-AndrewNeural", "Ava": "en-US-AvaNeural"}


def ff(*args, data=None, cwd=None):
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                           "-y", *args], input=data, stdout=subprocess.PIPE,
                          check=True, cwd=cwd).stdout


def script(path):
    return parse_script(path.read_text(encoding="utf8"))


def parse_script(text):
    body = text.split("## Part B", 1)[-1]
    beats = []
    for block in re.split(r"(?m)^### ", body)[1:]:
        title = block.splitlines()[0].split(" · ",1)[0].strip()
        entries = re.findall(r"(?m)^\*\*Voice\*\* \[([^\]\n]+)\] (.+)$", block)
        if title != f"shot_{len(beats)+1:02}.png" or len(entries) != 1:
            raise ValueError(f"Check shot order and voice line for {title}")
        beats.append(entries[0])
    expected = re.search(r"\*\*Mode\*\* narrated · (\d+) shots",body)
    if len(beats)!=(int(expected[1]) if expected else 16):
        raise ValueError("Shot count differs from pack")
    return beats


def clips(folder, count):
    found = {}
    for f in folder.iterdir():
        if f.suffix.lower() != ".mp4":
            continue
        match = re.fullmatch(r"shot_(\d+)\.mp4", f.name, re.I)
        if not match or int(match[1]) in found:
            raise ValueError(f"Unexpected or duplicate clip: {f.name}")
        found[int(match[1])] = f
    expected = set(range(1, count+1))
    if set(found) != expected:
        raise ValueError(f"Missing or extra shots in {folder}: {sorted(expected ^ set(found))}")
    return [found[i] for i in sorted(found)]


def dummy_take(line):
    # Synthetic test tones and a deliberate 400 ms dead pause in every beat.
    parts, marks = [], []
    pos = 0
    for i, word in enumerate(line.split()):
        t = np.arange(9600)/SR
        tone = 6500*np.sin(2*np.pi*(300+20*i)*t)*np.minimum(1, np.minimum(t,.4-t)*100)
        marks.append((pos, pos+len(t), word))
        parts.append(tone.astype("<i2").tobytes())
        silence = 9600 if i == 1 else 1440
        parts.append(bytes(2*silence))
        pos += len(t)+silence
    return b"".join(parts), marks


def tighten(raw, marks):
    # Cut in the middle of long inter-word gaps. Measure every edited phrase
    # independently so captions after a cut never accumulate timing drift.
    starts = [0] + [i for i in range(1, len(marks))
                    if marks[i][0]-marks[i-1][1] > SR//4]
    out, adjusted = bytearray(), []
    for i,j in zip(starts, starts[1:]+[len(marks)]):
        first = max(0, marks[i][0]-720)
        last = marks[j][0]-720 if j < len(marks) else len(raw)//2
        offset = len(out)//2
        chunk = raw[2*first:2*last]
        cleaned = ff(*PCM, "-i", "pipe:0", "-af",
                     "silenceremove=stop_periods=-1:stop_duration=0.25:"
                     "stop_threshold=-48dB:stop_silence=0.07", *PCM, "pipe:1", data=chunk)
        # If a short residual gap remains after splitting, cap the tail.
        cleaned = cleaned[:2*(marks[j-1][1]-first+2400)]
        if not cleaned or len(cleaned)//2 < marks[j-1][0]-first:
            raise ValueError("Speech timing does not match decoded audio")
        out.extend(cleaned)
        adjusted.extend((offset+a-first, offset+b-first, w) for a,b,w in marks[i:j])
    return bytes(out), adjusted


def voice_map(cast,narrator,previous=None):
    assigned={"NARRATOR":VOICES[narrator]}
    available=[*VOICES.values(),"en-US-JennyNeural","en-US-GuyNeural"]
    for name in cast:
        if name in (previous or {}) and previous[name] in available and previous[name] not in assigned.values():
            assigned[name]=previous[name]
    for name in cast:
        if name=="NARRATOR":
            raise ValueError("Reserved character name")
        if name not in assigned:
            assigned[name]=next(v for v in available if v not in assigned.values())
    return assigned


async def narration(beats, mock, narrator, voices=None):
    takes = []
    for speaker, line in beats:
        if mock:
            raw, marks = dummy_take(line)
        else:
            voice = narrator if speaker == "NARRATOR" else ("Andrew" if narrator=="Ava" else "Ava")
            mp3, words = await edge_audio(line, voices[speaker] if voices else VOICES[voice], "-14%")
            raw = ff("-f", "mp3", "-i", "pipe:0", *PCM, "pipe:1", data=mp3)
            marks = [(round(a*SR/1e7), round(b*SR/1e7), w) for a,b,w in words]
        clean, cues = tighten(raw, marks)
        if mock and len(raw)-len(clean) < SR*.5:
            raise AssertionError("Long mock pause survived")
        takes.append((clean, cues))
    return takes


def timeline(takes, work, slots=None):
    tempo = min(1, sum(len(raw) for raw,_ in takes)/(2*SR*64))
    if slots:
        tempo=1
    if tempo < .8:
        raise ValueError("Narration too short for a natural 63s edit. Expand the script.")
    frames, track = [], bytearray()
    captions = HEADER.replace(",100,100,0,0,1,5,", ",100,100,0,0,3,5,")
    for index,(raw, marks) in enumerate(takes):
        original = len(raw)
        if slots:
            tempo=max(1, original/(2*SAMPLES*(slots[index]-3)))
            if tempo>1.25:
                raise ValueError(f"Shorten voice beat {index+1} before rendering")
        if tempo != 1:
            raw = ff(*PCM, "-i", "pipe:0", "-af", f"atempo={tempo}", *PCM, "pipe:1", data=raw)
        ratio = len(raw)/original
        base = len(track)//2
        count = slots[index] if slots else math.ceil(len(raw)/(2*SAMPLES))
        if len(raw)>count*2*SAMPLES:
            raise ValueError("Voice exceeds allocated slot")
        frames.append(count)
        track.extend(raw.ljust(count*2*SAMPLES,b"\0"))
        for k,(a,b,word) in enumerate(marks):
            stop = marks[k+1][0] if k+1<len(marks) else original//2
            start = base+round(a*ratio)
            end = min(base+round(min(stop,b+1200)*ratio), len(track)//2)
            if end <= start:
                raise ValueError("Invalid word timing")
            captions += event(round(start*1e7/SR), round(end*1e7/SR), word, y=960, size=96)
    (work/"voice.raw").write_bytes(track)
    (work/"captions.ass").write_text(captions, encoding="utf8")
    return frames


def muse_seconds(frames):
    # ceil((frames / FPS) * 0.8), using integer arithmetic at exact boundaries.
    return (4*frames + 5*FPS-1)//(5*FPS)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_voice(work, beats, narrator, frames, mock=False):
    with wave.open(str(work/"voiceover.wav"), "wb") as out:
        out.setparams((1,2,SR,0,"NONE","NONE"))
        out.writeframes((work/"voice.raw").read_bytes())
    info = dict(narrator=narrator, voice=VOICES[narrator], mock=mock, fps=FPS,
                beats=beats, frames=frames, muse_seconds=list(map(muse_seconds,frames)),
                audio_sha256=digest(work/"voiceover.wav"))
    (work/"timing.json").write_text(json.dumps(info, indent=2, ensure_ascii=False)+"\n", encoding="utf8")


def load_voice(folder, beats, work=None, *, mock=False):
    info = json.loads((folder/"timing.json").read_text(encoding="utf8"))
    frames = info["frames"]
    if (info["mock"] != mock or info["fps"] != FPS or info["beats"] != list(map(list,beats))
            or len(frames) != len(beats) or any(type(n)!=int or n<=0 for n in frames)
            or info["muse_seconds"] != list(map(muse_seconds,frames))
            or info["audio_sha256"] != digest(folder/"voiceover.wav")):
        raise ValueError("Voiceover or script changed. Rebuild the pack before assembly.")
    with wave.open(str(folder/"voiceover.wav"),"rb") as wav:
        if wav.getparams()[:4] != (1,2,SR,sum(frames)*SAMPLES):
            raise ValueError("Saved voiceover does not match the frame clock")
        if work:
            (work/"voice.raw").write_bytes(wav.readframes(wav.getnframes()))
    if work:
        shutil.copyfile(folder/"words.ass",work/"captions.ass")
    return info


def prepare_plan(pack,p,narrator,mock):
    beats=[(s["speaker"],s["line"]) for s in p["shots"]]
    frames=[s["seconds"]*FPS for s in p["shots"]]
    narrator=narrator or next(k for k,v in VOICES.items() if v==p["voices"]["NARRATOR"])
    if p["mode"]=="silent":
        info=dict(frames=frames,fps=FPS,muse_seconds=list(map(muse_seconds,frames)),narrator="Music only")
    else:
        if VOICES[narrator]!=p["voices"]["NARRATOR"]:
            raise ValueError("Use the saved narrator for this pack")
        info=prepare_voice(pack,beats,narrator,mock,frames,p["voices"])
        if info["frames"]!=frames:
            raise ValueError("Timing mismatch")
    plan=dict(mode=p["mode"],tone=p["tone"],duration=p["target"],frames=frames,
              voices=p["voices"] if p["mode"]=="narrated" else {})
    (pack/"edit_plan.json").write_text(json.dumps(plan,indent=2),encoding="utf8")
    return info


def prepare_voice(pack, beats, narrator, mock=False, slots=None, voices=None):
    folder = pack/"voice"
    if folder.exists():
        info = load_voice(folder, beats, mock=mock)
        if narrator and narrator != info["narrator"]:
            raise ValueError("Move the existing voice folder aside before changing narrator")
        return info
    narrator = narrator or "Andrew"
    with tempfile.TemporaryDirectory(dir=pack) as tmp:
        work = Path(tmp)
        takes = asyncio.run(narration(beats,mock,narrator,voices))
        frames = timeline(takes,work,slots)
        save_voice(work,beats,narrator,frames,mock)
        staged = work/"voice"
        staged.mkdir()
        for name in ("voiceover.wav","timing.json"):
            (work/name).replace(staged/name)
        (work/"captions.ass").replace(staged/"words.ass")
        info = load_voice(staged,beats,mock=mock)
        staged.rename(folder)
        return info


def render(paths, frames, work, mock, *, silent=False, tone=None):
    piano(work/"bed.wav")
    if tone:
        score(work,sum(frames)/FPS,tone)
    if not silent:
        shutil.copy(FONT, work/FONT.name)
    inputs, filters, report = [], [], []
    for i,(path,n) in enumerate(zip(paths,frames)):
        meta = probe(path)
        v = next(s for s in meta["streams"] if s["codec_type"]=="video")
        duration = float(v.get("duration") or meta["format"]["duration"])
        target = n/FPS
        speed = min(1.12, duration/target)
        if speed < .8 - 1e-9:
            raise ValueError(f"{path.name} is too short. Supply at least {target*.8:.2f}s of motion.")
        report.append(dict(clip=path.name, start_frame=sum(frames[:i]), frames=n, speed=speed))
        inputs.extend(["-threads","1","-i",path])
        filters.append(f"[{i}:v]setpts=(PTS-STARTPTS)/{speed:.9f},fps=30,"
                       "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
                       "crop=1080:1920,setsar=1,format=yuv420p,tpad=stop_mode=clone:stop=2,"
                       f"trim=end_frame={n},setpts=N/(30*TB)[v{i}]")
    (work/"assembly.json").write_text(json.dumps(report,indent=2))
    m = len(paths)
    subtitles="" if silent else ",ass=captions.ass:fontsdir=."
    filters.append("".join(f"[v{i}]" for i in range(m))+
                   f"concat=n={m}:v=1:a=0{subtitles}[video]")
    audio_args=["-stream_loop","-1","-i","bed.wav"]
    if silent:
        filters.append(f"[{m}:a]atrim=duration={sum(frames)/FPS},volume=-5dB[audio]")
    else:
        audio_args=[*PCM,"-i","voice.raw",*audio_args]
        filters += [f"[{m+1}:a]volume=-20dB[bed]",
                    f"[{m}:a][bed]amix=inputs=2:duration=first:normalize=0,"
                    "alimiter=limit=0.94:latency=1[audio]"]
    ff(*inputs,*audio_args,
       "-filter_complex_threads","2","-filter_complex",";".join(filters),
       "-map","[video]","-map","[audio]","-c:v","libx264","-threads","4",
       "-preset","ultrafast" if mock else "medium","-crf","21" if mock else "17",
       "-r","30","-c:a","aac","-b:a","192k","-ar","48000","-movflags","+faststart",
       "final_tiktok.mp4",cwd=work)
    meta = probe(work/"final_tiktok.mp4")
    video = next(s for s in meta["streams"] if s["codec_type"]=="video")
    audio = next(s for s in meta["streams"] if s["codec_type"]=="audio")
    seconds = float(video["duration"])
    if ((video["width"],video["height"],video["avg_frame_rate"],int(video["nb_frames"]))
            != (1080,1920,"30/1",sum(frames)) or seconds <= 62
            or abs(seconds-float(audio["duration"])) > .035):
        raise ValueError(f"Export validation failed: {seconds}s, {video['nb_frames']} frames")
    print(f"ffprobe PASS 1080x1920 30 fps {seconds:.3f}s {sum(frames)} frames, {audio['codec_name']}")


def score(work,seconds,tone):
    # Revoice the studio's original piano bed in changing registers and dynamics.
    path=work/"bed.wav"
    with wave.open(str(path),"rb") as f:
        riff=np.frombuffer(f.readframes(f.getnframes()),dtype="<i2")
    n=round(seconds*SR)
    mix=np.zeros(n)
    pace={"quiet":.75,"parable":1,"adventure":1.25}[tone]
    step=round(len(riff)/pace)
    for bar,at in enumerate(range(0,n,step)):
        size=min(n-at,step)
        x=np.arange(size)*pace
        section=bar%4
        phrase=np.interp(x,np.arange(len(riff)),riff)
        if section in (1,3):
            phrase=.68*phrase+.32*np.interp((x*2)%len(riff),np.arange(len(riff)),riff)
        if tone=="quiet" and section==2:
            phrase*=.42
        edge=np.minimum(np.arange(size),np.arange(size)[::-1])
        mix[at:at+size]=phrase*np.minimum(1,edge/(.055*SR))
    mix*=np.interp(np.arange(n)/n,[0,.03,.28,.5,.74,.86,.96,1],[0,.7,.55,.85,.48,1,.65,0])
    with wave.open(str(path),"wb") as f:
        f.setparams((1,2,SR,0,"NONE","NONE"))
        f.writeframes(mix.astype("<i2").tobytes())


def assemble(pack, mock, narrator=None, mode=None, duration=None):
    path=pack/"edit_plan.json"
    plan=json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
    silent=plan.get("mode")=="silent"
    if mode and mode!=plan.get("mode","narrated"):
        raise ValueError("Mode differs from the generated pack")
    if duration and max(duration,65)!=plan.get("duration"):
        raise ValueError("Duration differs from the generated pack")
    if plan:
        slots=plan["frames"]
        if not slots or any(type(n)!=int or n<=0 for n in slots) or sum(slots)!=plan["duration"]*FPS:
            raise ValueError("Invalid edit plan")
    if silent:
        names=re.findall(r"(?m)^### (shot_\d+\.png)",(pack/"muse_prompts.md").read_text(encoding="utf8").split("## Part B")[-1])
        if names!=[f"shot_{i:02}.png" for i in range(1,len(slots)+1)]:
            raise ValueError("Silent shots missing or out of order")
        beats=[("","")]*len(slots)
    else:
        beats=script(pack/"muse_prompts.md")
        if plan and len(beats)!=len(slots):
            raise ValueError("Shot count differs from edit plan")
    dest = pack/"mock" if mock else pack
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        work = Path(temp).resolve()
        folder = pack/"clips"
        if mock:
            folder = work/"clips"
            folder.mkdir()
            for i,(_,line) in enumerate(beats,1):
                ff("-f","lavfi","-i",f"color=c=0x{0x123456+i*356473:06x}:s=216x384:r=24",
                   "-vf","drawbox=x=20:y=40:w=176:h=304:color=white:t=2",
                   "-t",str(slots[i-1]/FPS if plan else max(5,len(line.split())*.49)),"-c:v","libx264","-preset","ultrafast",
                   folder/f"shot_{i:02}.mp4")
        paths = clips(folder,len(beats))
        if silent:
            frames=slots
        elif mock:
            frames = timeline(asyncio.run(narration(beats,True,narrator)),work,slots if plan else None)
        else:
            info = load_voice(pack/"voice",beats,work)
            if narrator and narrator != info["narrator"]:
                raise ValueError("Requested voice differs from the timed pack")
            frames = info["frames"]
        if plan and frames!=slots:
            raise ValueError("Voice duration differs from edit plan")
        render(paths,frames,work,mock,silent=silent,tone=plan.get("tone"))
        for name in ("assembly.json","final_tiktok.mp4") + (() if silent else ("captions.ass",)):
            (work/name).replace(dest/name)
    print(dest/"final_tiktok.mp4")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episode",type=int,default=1)
    parser.add_argument("--voice",choices=VOICES,help="Require this saved narrator")
    parser.add_argument("--mock",action="store_true",help="Use local test tones and clips under mock/")
    parser.add_argument("--dry-run",action="store_true")
    parser.add_argument("--mode",choices=("silent","narrated"))
    parser.add_argument("--duration",type=int,choices=(60,90,120,180,300))
    args = parser.parse_args()
    if args.dry_run and not args.mock:
        parser.error("--dry-run requires --mock")
    packs = [p for p in (ROOT/"packs").glob(f"episode_{args.episode}_*") if p.is_dir()]
    if len(packs)!=1:
        parser.error("Expected one pack directory for the episode")
    assemble(packs[0],args.mock,args.voice,args.mode,args.duration)
