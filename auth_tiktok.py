"""TikTok web OAuth. Register a matching HTTPS redirect URI with TikTok."""
import json
import os
import secrets
import subprocess
import time
import webbrowser
from getpass import getpass
from urllib.parse import urlencode, urlsplit, parse_qs

import config

TOKEN = config.ROOT / "tiktok_token.json"
SCOPES = "user.info.basic,video.publish,video.upload"
API = "https://open.tiktokapis.com/v2/"


def exchange(cfg, **fields):
    import requests
    res = requests.post(API+"oauth/token/",timeout=30,allow_redirects=False,
                        data=dict(client_key=cfg["TIKTOK_CLIENT_KEY"],
                                  client_secret=cfg["TIKTOK_CLIENT_SECRET"],**fields))
    body = res.json()
    if not res.ok or not body.get("access_token") or not body.get("refresh_token"):
        raise RuntimeError("TikTok OAuth failed. Check credentials, redirect and grants.")
    body["expires_at"] = int(time.time())+int(body["expires_in"])
    return body


def store(tokens):
    if os.getenv("GITHUB_ACTIONS")=="true":
        # GITHUB_TOKEN cannot write Actions secrets. Never commit a rotated refresh token.
        if not os.getenv("GH_TOKEN"):
            raise RuntimeError("Missing secret rotation credential")
        for field in ("refresh_token","access_token"):
            subprocess.run(["gh","secret","set","TIKTOK_"+field.upper(),"--repo",
                            os.environ["GITHUB_REPOSITORY"]],input=tokens[field],
                           text=True,check=True,capture_output=True)
        return
    tmp = TOKEN.with_suffix(".json.tmp")
    with open(tmp,"w",opener=lambda p,f:os.open(p,f,0o600)) as out:
        json.dump(tokens,out)
    tmp.replace(TOKEN)


def authorize(open_browser=False):
    cfg = config.load(generation=False)
    uri = cfg["TIKTOK_REDIRECT_URI"]
    if not cfg["TIKTOK_CLIENT_KEY"] or not cfg["TIKTOK_CLIENT_SECRET"] or not uri.startswith("https://"):
        raise ValueError("Configure TikTok credentials and registered HTTPS redirect URI")
    state = secrets.token_urlsafe(32)
    query = urlencode(dict(client_key=cfg["TIKTOK_CLIENT_KEY"],scope=SCOPES,
                           response_type="code",redirect_uri=uri,state=state),safe=",")
    url = "https://www.tiktok.com/v2/auth/authorize/?"+query
    print(url,flush=True)
    if open_browser:
        webbrowser.open(url)
    callback = urlsplit(getpass("Paste the full redirected URL (hidden): ").strip())
    params = parse_qs(callback.query)
    if (callback[:3]!=urlsplit(uri)[:3] or not secrets.compare_digest(
            params.get("state",[""])[0],state) or not params.get("code")):
        raise ValueError("Incorrect redirect, OAuth state or authorization code")
    store(exchange(cfg,grant_type="authorization_code",code=params["code"][0],redirect_uri=uri))


def access(cfg,force=False):
    if TOKEN.exists() and os.getenv("GITHUB_ACTIONS")!="true":
        saved = json.loads(TOKEN.read_text())
    else:
        saved = {"access_token":cfg["TIKTOK_ACCESS_TOKEN"],"refresh_token":cfg["TIKTOK_REFRESH_TOKEN"]}
    if force or not saved.get("access_token") or saved.get("expires_at",float("inf"))<time.time()+90:
        if not saved.get("refresh_token"):
            raise RuntimeError("Authorize with auth_tiktok.py first")
        if os.getenv("GITHUB_ACTIONS")=="true" and not os.getenv("GH_TOKEN"):
            raise RuntimeError("Configure TIKTOK_ROTATION_PAT before automated refresh")
        saved = exchange(cfg,grant_type="refresh_token",refresh_token=saved["refresh_token"])
        store(saved)
        cfg.update(TIKTOK_ACCESS_TOKEN=saved["access_token"],TIKTOK_REFRESH_TOKEN=saved["refresh_token"])
    return saved["access_token"]


if __name__=="__main__":
    authorize(open_browser=False)
