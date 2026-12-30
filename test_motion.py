"""Offline regression checks for both full-resolution clip paths."""
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
import step2_media as media
import space_motion


def check_adapter(folder):
    client = Mock()
    client.handle_file.side_effect = str
    api = client.Client.return_value
    keys = ["input_image_filepath", "mode", "prompt", "duration_ui", "seed_ui"]
    api.view_api.return_value = {"named_endpoints": {"/image_to_video": {
        "parameters": [{"parameter_name": k} for k in keys]}}}
    downloaded = folder / "generated.mp4"
    downloaded.write_bytes(b"adapter fixture")
    api.predict.return_value = ({"video": str(downloaded)}, 17)
    with patch.dict(sys.modules, gradio_client=client), patch.object(Path, "cwd", return_value=folder):
        space_motion.generate(dict(research=False, prompt="rain falls", seconds=3.2, seed=17))
    api.predict.assert_called_once_with(api_name="/image_to_video",
        input_image_filepath=str(folder / "key.png"), mode="image-to-video",
        prompt="rain falls", duration_ui=3.2, seed_ui=17)
    assert (folder / "response.mp4").read_bytes() == downloaded.read_bytes()
    print("PASS simulated Gradio upload and download")


def check(folder):
    shot = dict(number=1, seconds=3, seed=17, visual="bridge", motion="rain falls",
                image="frame.png", source="classic")
    image = folder / shot["image"]
    Image.new("RGB", media.SIZE, "#382958").save(image)
    run = subprocess.run

    def worker(cmd, **kwargs):
        if "space_motion.py" not in str(cmd):
            return run(cmd, **kwargs)
        assert kwargs["timeout"] == 45
        assert not {"HF_TOKEN", "GEMINI_API_KEY", "GH_TOKEN"}.intersection(kwargs["env"])
        if busy:
            raise subprocess.TimeoutExpired(cmd, 45)
        work = kwargs["cwd"]
        (work / "provider").write_text("synthetic")
        return run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=180x320:rate=24:duration=2", str(work / "response.mp4")],
                   check=True)

    for busy in (True, False):
        with patch.object(subprocess, "run", side_effect=worker):
            media.motion_clip(shot, folder, False, False)
        assert shot["motion_source"] == ("local-parallax" if busy else "synthetic")
        clip = folder / shot["clip"]
        info = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "stream=width,height,nb_frames", "-of", "csv=p=0", str(clip)])
        assert info.strip() == b"1080,1920,96", info
        frames = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(clip),
            "-vf", "fps=1,scale=90:160,format=gray", "-f", "rawvideo", "-"])
        assert len(frames) >= 28800 and frames[:14400] != frames[14400:28800]
        print("PASS", shot["motion_source"], info.strip().decode())


if __name__ == "__main__":
    if sys.argv[1:] != ["--dry-run", "--mock"]:
        raise SystemExit("Use --dry-run --mock")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
        check_adapter(Path(tmp).resolve())
