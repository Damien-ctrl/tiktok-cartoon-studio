"""One isolated ZeroGPU attempt. No shell, CLI token or paid inference endpoint."""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import sys

SPACES = ("Lightricks/ltx-video-distilled", "prithivMLmods/Wan2.2-Fast",
          "DeepRat/LTX-Video-ZeroGPU-Optimized")


def generate(spec):
    import requests
    from gradio_client import Client, handle_file
    hf_token = os.getenv("HF_TOKEN")
    if not hf_token:
        raise RuntimeError("Missing HF_TOKEN")
    name = spec["space"]
    if name not in SPACES:
        raise ValueError("Unapproved Space")
    r = requests.get("https://huggingface.co/api/whoami-v2",timeout=10,
                     headers={"Authorization":"Bearer "+hf_token},allow_redirects=False)
    r.raise_for_status()
    account = r.json()
    if account.get("type")!="user" or account.get("isPro") is not False or any(
            org.get("isEnterprise") or org.get("isTeam") for org in account.get("orgs",[])):
        raise RuntimeError("Cannot confirm free personal quota")
    meta = requests.get("https://huggingface.co/api/spaces/"+name,timeout=10).json()
    if not str(meta["runtime"]["hardware"]["current"]).startswith("zero-"):
        raise RuntimeError("ZeroGPU unavailable")
    work = Path.cwd().resolve()
    client = Client(name,hf_token=hf_token,verbose=False,analytics_enabled=False,download_files=str(work),
                    httpx_kwargs={"timeout":55})
    if name==SPACES[1]:
        payload = base64.b64encode((work/"key.png").read_bytes()).decode()
        result = client.predict(api_name="/generate_video",image_b64="data:image/png;base64,"+payload,
            prompt=spec["prompt"],steps=4,negative_prompt="static, blurry",duration_seconds=5,
            guidance_scale=1.0,guidance_scale_2=1.0,seed=spec["seed"],randomize_seed=False)
    else:
        result = client.predict(api_name="/image_to_video",input_image_filepath=handle_file(str(work/"key.png")),
            prompt=spec["prompt"],seed_ui=spec["seed"],randomize_seed=False,height_ui=768,
            width_ui=448,duration_ui=min(5,spec["seconds"]),mode="image-to-video")
    if isinstance(result,(tuple,list)):
        result = result[0]
    if isinstance(result,dict):
        result = result.get("video",result.get("path"))
    if isinstance(result,dict):
        result = result.get("path")
    path = Path(result).resolve()
    if not path.is_relative_to(work) or path.suffix.lower()!=".mp4" or not 0<path.stat().st_size<80000000:
        raise ValueError("Invalid Space video response")
    if path!=work/"response.mp4":
        shutil.copyfile(path,work/"response.mp4")


if __name__=="__main__":
    try:
        generate(json.load(sys.stdin))
    except Exception as exc:
        msg = str(exc).replace(os.getenv("HF_TOKEN") or "[unused]","[redacted]")
        msg = re.sub(r"https?://[^ ]+","[URL]",msg).replace("::",": :")
        print(type(exc).__name__,msg.replace("\n"," | ").replace("\r"," "),file=sys.stderr)
        sys.exit(1)
