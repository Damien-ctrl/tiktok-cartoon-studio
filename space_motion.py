"""Short-lived anonymous Gradio worker. Only the input PNG and motion prompt leave the runner."""
import json
from pathlib import Path
import shutil
import sys


def generate(spec):
    from gradio_client import Client, handle_file
    work = Path.cwd().resolve()
    endpoints = [
        ("lightricks-ltx-video-distilled","/image_to_video"),
        ("bytedance-animatediff-lightning","/generate_image"),
    ]
    if spec["research"]:
        endpoints.insert(1,("mediasynthesismuseum-stable-video-diffusion","/video"))
    for host,route in endpoints:
        try:
            client = Client("https://"+host+".hf.space", verbose=False,
                            download_files=str(work),httpx_kwargs={"timeout":10})
            schema = client.view_api(return_format="dict",print_info=False)
            params = schema["named_endpoints"][route]["parameters"]
            keys = {p["parameter_name"] for p in params}
            image_key = next((k for k in ("input_image_filepath","input_image","image")
                              if k in keys),None)
            if not image_key:
                continue  # Never substitute text-to-video.
            args = {image_key:handle_file(str(work/"key.png")),
                    "prompt":spec["prompt"],"seed":spec["seed"],"seed_ui":spec["seed"],
                    "randomize_seed":False,"height_ui":768,"width_ui":448,
                    "duration_ui":spec["seconds"],"mode":"image-to-video"}
            result = client.predict(api_name=route,**{k:v for k,v in args.items() if k in keys})
            if isinstance(result,(tuple,list)):
                result = result[0]
            if isinstance(result,dict):
                result = result.get("video",result.get("path"))
            if isinstance(result,dict):
                result = result.get("path")
            path = Path(result).resolve()
            if path.is_relative_to(work) and path.suffix.lower()==".mp4" and 0<path.stat().st_size<80_000_000:
                if path != work/"response.mp4":
                    shutil.copyfile(path,work/"response.mp4")
                (work/"provider").write_text(host)
                return
        except Exception as exc:
            print(host,type(exc).__name__,file=sys.stderr)
    raise SystemExit(1)


if __name__=="__main__":
    generate(json.load(sys.stdin))
