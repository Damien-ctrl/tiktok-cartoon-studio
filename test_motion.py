"""Offline regression checks for both full-resolution clip paths."""
import os
import asyncio
from contextlib import chdir
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw
import step2_media as media
import space_motion


def first_shot_checkpoint(folder):
    shot = dict(number=1,seed=7,prompt="fox in snow",source="classic",image="key.png",
                hero=True,seconds=1,angle="wide",motion="fox hops")
    def draw(scene,image,cfg,mock):
        Image.new("RGB",media.SIZE,"orange").save(image)
        return "classic"
    with (chdir(folder), patch.dict(os.environ,RESUME_MOTION="true"),
          patch.object(media,"edge_audio",return_value=(b"fixture",[[0,100,"Hello"]])) as speech,
          patch.object(media,"frame",side_effect=draw) as frame,
          patch.object(media,"request_clip",side_effect=ValueError("ZeroGPU quota exhausted")) as request):
        for attempt in range(2):
            work = folder/str(attempt)
            work.mkdir()
            assert asyncio.run(media.saved_take("Hello","Andrew","-4%"))[0]==b"fixture"
            assert media.saved_frame(shot,work/shot["image"],{})=="classic"
            if not attempt:
                state = dict(remaining=44,blocked=False)
                with (patch.dict(media.QUOTA_SECONDS,{space_motion.SPACES[0]:14}),
                      patch("parallax.animate") as local):
                    media.motion_clip(shot,work,False,False,state)
                    media.motion_clip(shot,work,False,False,state)
                    assert state["blocked"] and local.call_count==2
                    assert shot["motion_source"]=="local-depth-parallax"
                assert Path(".motion-progress").is_file()
        assert speech.await_count==frame.call_count==request.call_count==1
        asyncio.run(media.saved_take("Updated","Andrew","-4%"))
        assert speech.await_count==2
        print("PASS first-shot quota recovery and changed narration invalidation")


def check_adapter(folder):
    client = Mock()
    client.handle_file.side_effect = str
    api = client.Client.return_value
    http = Mock()
    http.get.return_value.json.return_value = dict(type="user",isPro=False,
        runtime={"hardware":{"current":"zero-a10g"}})
    downloaded = folder / "generated.mp4"
    downloaded.write_bytes(b"adapter fixture")
    api.predict.return_value = ({"video": str(downloaded)}, 17)
    with patch.dict(sys.modules, gradio_client=client, requests=http), patch.object(Path, "cwd", return_value=folder):
        space_motion.generate(dict(space=space_motion.SPACES[0], prompt="rain falls", seconds=3.2, seed=17))
    assert client.Client.call_args.kwargs["hf_token"]=="fixture"
    api.predict.assert_called_once_with(api_name="/image_to_video",
        input_image_filepath=str(folder / "key.png"), mode="image-to-video",
        prompt="rain falls", duration_ui=2, seed_ui=17,randomize_seed=False,height_ui=768,width_ui=448)
    assert (folder / "response.mp4").read_bytes() == downloaded.read_bytes()
    print("PASS simulated Gradio upload and download")


def check(folder):
    shot = dict(number=1, seconds=3, seed=17, angle="wide",visual="bridge", motion="rain falls",
                image="frame.png", source="classic")
    image = folder / shot["image"]
    Image.new("RGB", media.SIZE, "#382958").save(image)
    im = Image.open(image).convert("RGB")
    ImageDraw.Draw(im).ellipse((280,360,800,1500),fill="orange")
    im.save(image)
    shot["hero"] = True
    run = subprocess.run

    def worker(cmd, **kwargs):
        if "space_motion.py" not in str(cmd):
            return run(cmd, **kwargs)
        assert 0<kwargs["timeout"]<=180 and kwargs["env"]["HF_TOKEN"]=="fixture"
        assert not {"GEMINI_API_KEY", "GH_TOKEN"}.intersection(kwargs["env"])
        if busy:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        work = kwargs["cwd"]
        (work / "provider").write_text("synthetic")
        return run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=180x320:rate=24:duration=2", str(work / "response.mp4")],
                   check=True)

    for busy in (True, False):
        with (patch.object(subprocess, "run", side_effect=worker),
              patch.dict(media.QUOTA_SECONDS,{space_motion.SPACES[0]:14})):
            media.motion_clip(shot,folder,False,False)
        assert shot["motion_source"]==("local-depth-parallax" if busy else space_motion.SPACES[0])
        clip = folder / shot["clip"]
        info = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "stream=width,height,nb_frames", "-of", "csv=p=0", str(clip)])
        assert info.strip() == b"1080,1920,99", info
        frames = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(clip),
            "-vf", "fps=1,scale=90:160,format=gray", "-f", "rawvideo", "-"])
        assert len(frames) >= 28800 and frames[:14400] != frames[14400:28800]
        print("PASS", shot["motion_source"], info.strip().decode())


def check_budget(folder):
    scenes = [dict(number=n,image="frame.png",seconds=5,source="classic") for n in range(1,12)]
    scenes[7]["role"] = "climax"
    heroes = media.select_heroes(scenes)
    assert heroes=={1,8,11}
    for price,expected in [(120,0),(14,3)]:
        state = dict(remaining=44,blocked=False)
        with (patch.dict(media.QUOTA_SECONDS,{space_motion.SPACES[0]:price}),
              patch.object(media,"request_clip",side_effect=ValueError("busy")) as req,
              patch("parallax.animate") as local):
            for s in scenes:
                s["hero"] = s["number"] in heroes
                media.motion_clip(s,folder,False,False,state)
            assert req.call_count==expected and state["remaining"]==44-expected*price
            assert local.call_count==11
            if expected:
                assert [call.args[0]["number"] for call in req.call_args_list]==[1,8,11]
    print("PASS hard budget and hero selection")


if __name__ == "__main__":
    if sys.argv[1:] != ["--dry-run", "--mock"]:
        raise SystemExit("Use --dry-run --mock")
    with patch.dict(os.environ,HF_TOKEN="fixture"), tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
        check_budget(Path(tmp))
        check_adapter(Path(tmp).resolve())
        first_shot_checkpoint(Path(tmp).resolve())
