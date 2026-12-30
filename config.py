import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REDIRECT_URI = "https://damien-ctrl.github.io/"
SCOPES = "user.info.basic,video.publish,video.upload"
DB = ROOT / "tiktok_videos.db"
OUTPUT = ROOT / "tiktok_output"
MODEL = "gemini-3.5-flash-lite"
VOICES = ("en-US-AndrewNeural", "en-US-AvaNeural")


def load(*, generation=True):
    """Only live runs read credentials."""
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    names = ("GEMINI_API_KEY", "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
             "TIKTOK_ACCESS_TOKEN", "TIKTOK_REFRESH_TOKEN", "POLLINATIONS_API_KEY",
             "TIKTOK_REDIRECT_URI")
    cfg = {key: os.getenv(key, "").strip() for key in names}
    cfg["TIKTOK_REDIRECT_URI"] = cfg["TIKTOK_REDIRECT_URI"] or REDIRECT_URI
    cfg["PUBLISH_MODE"] = os.getenv("PUBLISH_MODE", "private").strip().lower()
    cfg["VOICE"] = os.getenv("VOICE", VOICES[0])
    cfg["POLLINATIONS_URL"] = os.getenv("POLLINATIONS_URL",
                                        "https://gen.pollinations.ai/image/{encoded_prompt}")
    if cfg["PUBLISH_MODE"] not in ("public", "private", "draft"):
        raise ValueError("Invalid PUBLISH_MODE")
    if cfg["VOICE"] not in VOICES:
        raise ValueError("Unsupported VOICE")
    if generation and os.getenv("FREE_ONLY_CONFIRMED", "").lower() != "true":
        raise RuntimeError("Verify free-only quotas first or run --dry-run --mock")
    return cfg
