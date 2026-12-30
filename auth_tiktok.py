"""TikTok web OAuth. Register a matching HTTPS redirect URI with TikTok."""
import argparse
import json
import shutil
import os
import secrets
import subprocess
import time
import webbrowser
from getpass import getpass
from urllib.parse import urlencode, urlsplit, parse_qs

import config

TOKEN = config.ROOT / "tiktok_token.json"
SCOPES = config.SCOPES
STATE = config.ROOT / ".env.oauth-state"
REPO = "Damien-ctrl/tiktok-cartoon-studio"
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
        repo = os.environ["GITHUB_REPOSITORY"]
        if repo.casefold()!=REPO.casefold():
            raise RuntimeError("Unexpected GitHub repository for token rotation")
        for field in ("refresh_token","access_token"):
            name = "TIKTOK_"+field.upper()
            for attempt in range(3):
                try:
                    subprocess.run(["gh","secret","set",name,"--repo",repo],
                                   input=tokens[field],text=True,check=True,
                                   capture_output=True,timeout=45)
                    break
                except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
                    if attempt==2:
                        raise RuntimeError(f"Could not update {name}. Check GH_PAT permissions.") from None
                    time.sleep(2**attempt)
        return
    tmp = TOKEN.with_suffix(".json.tmp")
    with open(tmp,"w",opener=lambda p,f:os.open(p,f,0o600)) as out:
        json.dump(tokens,out)
    tmp.replace(TOKEN)


def sync(cfg,tokens):
    gh = shutil.which("gh")
    if not gh and os.name=="nt":
        candidate = os.path.join(os.environ.get("ProgramFiles",""),"GitHub CLI","gh.exe")
        if os.path.isfile(candidate):
            gh = candidate
    if not gh or subprocess.run([gh,"auth","status","--hostname","github.com"],
                                capture_output=True).returncode:
        raise RuntimeError("Tokens saved locally. Install gh, run gh auth login, then rerun with --sync.")
    values = {k:cfg[k] for k in ("TIKTOK_CLIENT_KEY","TIKTOK_CLIENT_SECRET","PUBLISH_MODE")}
    values.update(TIKTOK_ACCESS_TOKEN=tokens["access_token"],
                  TIKTOK_REFRESH_TOKEN=tokens["refresh_token"])
    if not all(values.values()):
        raise ValueError("Incomplete credentials")
    for name,value in values.items():
        result = subprocess.run([gh,"secret","set",name,"--repo",REPO],
                                input=value,text=True,capture_output=True,timeout=60)
        if result.returncode:
            raise RuntimeError(f"Could not update {name}. Check repository permissions and retry --sync.")
        print("Updated",name)


def authorize(open_browser=False, *, resume=False, url_only=False):
    cfg = config.load(generation=False)
    uri = cfg["TIKTOK_REDIRECT_URI"]
    if not cfg["TIKTOK_CLIENT_KEY"] or not cfg["TIKTOK_CLIENT_SECRET"] or not uri.startswith("https://"):
        raise ValueError("Configure TikTok credentials and registered HTTPS redirect URI")
    if resume:
        saved = json.loads(STATE.read_text())
        if saved["expires"] < time.time() or saved["uri"]!=uri or saved["key"]!=cfg["TIKTOK_CLIENT_KEY"]:
            raise ValueError("Start a fresh login with python auth_tiktok.py")
        state = saved["state"]
    else:
        state = secrets.token_urlsafe(32)
        with open(STATE,"w",opener=lambda p,f:os.open(p,f,0o600)) as f:
            json.dump(dict(state=state,expires=time.time()+1800,uri=uri,key=cfg["TIKTOK_CLIENT_KEY"]),f)
    query = urlencode(dict(client_key=cfg["TIKTOK_CLIENT_KEY"],scope=SCOPES,
                           response_type="code",redirect_uri=uri,state=state),safe=",")
    url = "https://www.tiktok.com/v2/auth/authorize/?"+query
    if not resume:
        print(url,flush=True)
    if url_only:
        return
    if open_browser:
        webbrowser.open(url)
    callback = urlsplit(getpass("Paste the full redirected URL (hidden): ").strip())
    params = parse_qs(callback.query)
    expected = urlsplit(uri)
    if (callback[:2]!=expected[:2] or (callback.path or "/")!=(expected.path or "/")
            or len(params.get("state",[]))!=1 or len(params.get("code",[]))!=1
            or "error" in params or not secrets.compare_digest(params["state"][0],state)):
        raise ValueError("Incorrect redirect, OAuth state or authorization code")
    tokens = exchange(cfg,grant_type="authorization_code",code=params["code"][0],redirect_uri=uri)
    store(tokens)
    STATE.unlink(missing_ok=True)
    print("Saved tiktok_token.json locally.")
    sync(cfg,tokens)


def access(cfg,force=False):
    if TOKEN.exists() and os.getenv("GITHUB_ACTIONS")!="true":
        saved = json.loads(TOKEN.read_text())
    else:
        saved = {"access_token":cfg["TIKTOK_ACCESS_TOKEN"],"refresh_token":cfg["TIKTOK_REFRESH_TOKEN"]}
    if force or not saved.get("access_token") or saved.get("expires_at",float("inf"))<time.time()+90:
        if not saved.get("refresh_token"):
            raise RuntimeError("Authorize with auth_tiktok.py first")
        if os.getenv("GITHUB_ACTIONS")=="true" and not os.getenv("GH_TOKEN"):
            raise RuntimeError("Renew TikTok locally with python auth_tiktok.py --sync or configure GH_PAT")
        saved = exchange(cfg,grant_type="refresh_token",refresh_token=saved["refresh_token"])
        store(saved)
        cfg.update(TIKTOK_ACCESS_TOKEN=saved["access_token"],TIKTOK_REFRESH_TOKEN=saved["refresh_token"])
    return saved["access_token"]


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--sync",action="store_true")
    modes.add_argument("--resume",action="store_true")
    modes.add_argument("--url-only",action="store_true")
    args = parser.parse_args()
    if args.sync:
        cfg = config.load(generation=False)
        access(cfg)
        sync(cfg,json.loads(TOKEN.read_text()))
    else:
        authorize(open_browser=False,resume=args.resume,url_only=args.url_only)
