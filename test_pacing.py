"""Offline duration regression tests with timed PCM fixtures."""
import asyncio
import io
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import wave

import step2_media as media


async def check(lengths, rates, target):
    calls = []
    episode = dict(scenes=[dict(number=i, narration="Look closely.")
                           for i in range(1,12)])

    async def speak(text, voice, rate):
        duration = lengths[len(calls)]
        calls.append(rate)
        data = io.BytesIO()
        with wave.open(data,"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE","NONE"))
            wav.writeframes(bytes(duration*32000))
        tokens = text.split()
        ticks = duration*10_000_000
        return data.getvalue(), [(i*ticks//len(tokens),(i+1)*ticks//len(tokens),w)
                                 for i,w in enumerate(tokens)]

    with tempfile.TemporaryDirectory() as tmp, patch.object(media,"edge_audio",speak):
        root = Path(tmp)
        await media.soundtrack(episode,root,media.VOICES[0],False)
        assert calls==rates and episode["duration"]==target
        samples = 0
        for scene in episode["scenes"]:
            path = root/scene["voiceover"]
            words = json.loads(path.with_suffix(".words.json").read_text())
            assert abs(words[0][0])<=10_000_000/30
            with wave.open(str(path)) as wav:
                samples += wav.getnframes()
            assert abs(words[-1][1]/1e7-scene["seconds"])<=1/30
        assert samples==target*48000
        print("PASS", lengths, calls, target)


if __name__=="__main__":
    if sys.argv[1:]!=["--dry-run","--mock"]:
        raise SystemExit("Use --dry-run --mock")
    for case in [([59],["-4%"],62),([62],["-4%"],62),([84],["-4%"],84),
                 ([95],["-4%"],95),([98,94],["-4%","+1%"],94),
                 ([98,96,93],["-4%","+1%","+6%"],93),([110,99],["-4%","+6%"],95)]:
        asyncio.run(check(*case))
