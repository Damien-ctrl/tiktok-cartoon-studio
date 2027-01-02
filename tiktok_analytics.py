"""Read-only TikTok performance feedback for the local story generator."""
import argparse
from datetime import datetime, timezone
from html import escape
import json
import os
import re
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import requests
import config
import database as db

HANDLE = "pocketparables3d"
PROFILE = "https://www.tiktok.com/@" + HANDLE
API = "https://open.tiktokapis.com/v2/"
FIELDS = "id,share_url,video_description,duration,view_count,like_count,comment_count,share_count"
ENV = config.ROOT / ".env"
FAILURES = (requests.RequestException, ValueError, TypeError, KeyError, AttributeError, OSError)

CHART = "https://ads.tiktok.com/creative_radar_api/v1/popular_trend/sound/rank_list"
CENTER = "https://ads.tiktok.com/creative/creativeCenter/trends"
MOOD = re.compile(r"\b(emotional|storytelling|cinematic|sentimental|nostalgic|melanchol\w*|"
                  r"heartfelt|tender|reflective|heartwarming|dramatic|suspense\w*|inspirational)\b", re.I)


def chart(http, region):
    params = dict(period=7, page=1, limit=50, rank_type="popular",
                  new_on_board="false", commercial_music="true")
    if region == "GB":
        params["country_code"] = region
    response = http.get(CHART, params=params, timeout=5, allow_redirects=False)
    if response.status_code != 200:
        return []
    payload = response.json()
    if payload.get("code") != 0:
        return []
    data = payload["data"]
    if data.get("country_code", region if region=="GB" else None) != region:
        return []
    return data.get("sound_list") or data.get("list", [])


def pick_sound(rows, region):
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        flags = [row[k] for k in ("is_commercial","commercial_music","approved_for_business_use")
                 if k in row]
        if not flags or not all(flag is True for flag in flags):
            continue
        if row.get("is_copyright") is False:
            continue
        # A worldwide ranking alone cannot establish UK clearance.
        markets = row.get("commercial_regions", ["GB"] if region == "GB" else [])
        if not isinstance(markets, list) or "GB" not in markets:
            continue
        mood = row.get("mood") or row.get("moods") or row.get("mood_tags")
        if isinstance(mood, list):
            mood = " ".join(x for x in mood if isinstance(x, str))
        if not isinstance(mood, str) or not MOOD.search(mood):
            continue
        name = row.get("title") or row.get("music_name") or row.get("sound_name")
        artist = row.get("author") or row.get("artist") or row.get("author_name")
        if all(isinstance(x,str) and x.strip() and x.isprintable() and len(x)<=180
               for x in (name, artist)):
            return tuple(re.sub(r"([\\`*_\[\]])", r"\\\1", escape(x.strip(), quote=False))
                         for x in (name, artist))


def sound_block(http=requests, *, offline=False, snapshot=None):
    today = datetime.now(timezone.utc).date().isoformat()
    header = "### Trending TikTok Sound Recommendation\n\n"
    mix = "100% Original / 8–12% Added Sound"
    result = None
    if not offline:
        for region in ("GB", "GLOBAL"):
            try:
                result = pick_sound(chart(http,region),region)
            except FAILURES:
                continue
            if result:
                source = "live chart"
                break
        if not result and snapshot:
            try:
                saved = json.loads(snapshot.read_text(encoding="utf8"))
                if saved.get("date_utc")==today and saved.get("source")==CENTER:
                    for region in ("GB","GLOBAL"):
                        result = pick_sound(saved.get(region),region)
                        if result:
                            source = "local chart review"
                            break
            except FAILURES:
                pass
    if result:
        name, artist = result
        body = (f"**Sound Name** — {name}  \n**Artist** — {artist}  \n"
                f"**Use it?** Yes, only if still listed in UK Commercial Sounds for this post at upload.  \n"
                f"**Volume** — {mix}  \n"
                f"{'UK' if region=='GB' else 'Global'} · 7 days · {source} · {today} UTC")
    else:
        reason = "Offline preview" if offline else "No verified UK commercial mood match"
        body = (f"**Sound Name** — None verified  \n**Use it?** No. {reason}.  \n"
                f"**Volume** — 100% Original / 0% Added Sound  \n"
                f"If cleared at upload, use {mix}.  \n{today} UTC")
    return header + body + f" · [TikTok Creative Center]({CENTER})\n"


def rotate(http, env, path):
    if not all(env.get(k) for k in ("TIKTOK_CLIENT_KEY","TIKTOK_CLIENT_SECRET","TIKTOK_REFRESH_TOKEN")):
        return None
    res = http.post(API+"oauth/token/", data={
        "client_key": env["TIKTOK_CLIENT_KEY"], "client_secret": env["TIKTOK_CLIENT_SECRET"],
        "grant_type": "refresh_token", "refresh_token": env["TIKTOK_REFRESH_TOKEN"]},
        timeout=10, allow_redirects=False)
    if res.status_code != 200:
        return None
    data = res.json()
    key = data["access_token"]
    refresh = data.get("refresh_token") or env["TIKTOK_REFRESH_TOKEN"]
    if not all(isinstance(v,str) and re.fullmatch(r"[A-Za-z0-9._~+/=-]+",v) for v in (key,refresh)):
        raise ValueError("Unexpected token format")
    # Write the token pair together. Never log OAuth responses.
    old = path.read_text(encoding="utf8") if path.exists() else ""
    for name,val in (("TIKTOK_ACCESS_TOKEN",key),("TIKTOK_REFRESH_TOKEN",refresh)):
        old = re.sub(r"(?m)^(?:export\s+)?"+name+r"\s*=.*\n?", "", old)
        old = old.rstrip()+"\n"+name+"="+val+"\n"
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf8") as f:
        tmp = Path(f.name)
        f.write(old)
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)
    env.update(TIKTOK_ACCESS_TOKEN=key,TIKTOK_REFRESH_TOKEN=refresh)
    return key


def normalize(item, source):
    vid = str(item.get("id",""))
    if not re.fullmatch(r"\d{1,24}",vid):
        return None
    if source == "api":
        url = urlsplit(item.get("share_url",""))
        if url.hostname not in ("www.tiktok.com","tiktok.com") or url.path.rstrip("/").lower()!=f"/@{HANDLE}/video/{vid}":
            return None
        values = [item.get(k) for k in ("view_count","like_count","comment_count","share_count","duration")]
        caption = item.get("video_description")
    else:
        author = item.get("author",{})
        user = author.get("uniqueId") if isinstance(author,dict) else author
        if str(user).lower()!=HANDLE:
            return None
        stats = item.get("stats") or item.get("statsV2") or {}
        values = [stats.get(k) for k in ("playCount","diggCount","commentCount","shareCount")]
        values.append((item.get("video") or {}).get("duration"))
        caption = item.get("desc")
    if not isinstance(caption,str) or not all(re.fullmatch(r"\d{1,18}",str(v)) for v in values):
        return None
    return (vid,caption,*map(int,values),source)


def official(http, env, path):
    token = env.get("TIKTOK_ACCESS_TOKEN")
    refreshed = not token
    if not token:
        token = rotate(http,env,path)
    result, cursor = [], 0
    for _ in range(6):
        if not token:
            break
        res = http.post(API+"video/list/", params={"fields":FIELDS},
                        headers={"Authorization":"Bearer "+token},
                        json={"max_count":20,"cursor":cursor},timeout=10,allow_redirects=False)
        if res.status_code == 401 or (res.status_code in (200,400) and
                res.json().get("error",{}).get("code")=="access_token_invalid"):
            if refreshed:
                break
            token = rotate(http,env,path)
            refreshed = True
            continue
        if res.status_code != 200:
            break
        data = res.json().get("data") or {}
        for item in data.get("videos") or []:
            row = normalize(item,"api")
            if row:
                result.append(row)
        if not data.get("has_more") or not data.get("cursor"):
            break
        cursor = data["cursor"]
    return result


class PublicPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.rows = {}
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self.active = a.get("type")=="application/json" or a.get("id") in ("SIGI_STATE","__UNIVERSAL_DATA_FOR_REHYDRATION__")
        if tag == "a":
            match = re.fullmatch(r"(?:https://www\.tiktok\.com)?/@"+HANDLE+r"/video/(\d{1,24})(?:[?#].*)?",a.get("href") or "")
            if match:
                self.ids.add(match[1])

    def handle_endtag(self, tag):
        if tag=="script":
            self.active=False

    def handle_data(self, data):
        if not self.active:
            return
        try:
            stack=[json.loads(data)]
        except (ValueError,RecursionError):
            return
        while stack:
            x=stack.pop()
            if isinstance(x,list):
                stack.extend(x)
            elif isinstance(x,dict):
                if "author" in x and "video" in x:
                    row=normalize(x,"public")
                    if row:
                        self.rows[row[0]]=row
                stack.extend(x.values())


def fetch(http, env, path=ENV):
    try:
        rows=official(http,env,path)
        if rows:
            return rows
    except FAILURES:
        pass
    page=PublicPage()
    def read(url):
        res=http.get(url,timeout=8,allow_redirects=False)
        if res.status_code==200:
            page.feed(res.text)
            page.close()
            return True
        return False
    try:
        if read(PROFILE):
            for vid in sorted(page.ids-page.rows.keys(),reverse=True)[:5]:
                if not read(PROFILE+"/video/"+vid):
                    break
    except FAILURES:
        pass
    return list(page.rows.values())


def schema(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS pack_features(
      episode_id INTEGER PRIMARY KEY REFERENCES episodes(id),
      hook_style TEXT, series_arc TEXT, pacing TEXT, tone TEXT, expected_caption TEXT);
    CREATE TABLE IF NOT EXISTS tiktok_metrics(
      video_id TEXT PRIMARY KEY, caption TEXT, views INTEGER, likes INTEGER,
      comments INTEGER, shares INTEGER, duration INTEGER, source TEXT,
      episode_id INTEGER UNIQUE REFERENCES episodes(id), fetched_at TEXT);
    """)


def features(c,folder):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='muse_packs'").fetchone():
        return
    for r in c.execute("""SELECT episode_id,pack_json,filename,series_title,part_number,
        e.total_parts,story_outline_json FROM muse_packs m JOIN episodes e ON e.id=m.episode_id
        JOIN series s ON s.series_id=e.series_id"""):
        p=json.loads(r["pack_json"])
        timing=folder/Path(r["filename"]).stem/"voice"/"timing.json"
        pace=[s["seconds"] for s in p["shots"]]
        if timing.exists():
            info=json.loads(timing.read_text(encoding="utf8"))
            pace=[round(n/info["fps"],3) for n in info["frames"]]
        arc=f"{r['series_title']} {r['part_number']}/{r['total_parts']} — "+json.loads(r["story_outline_json"])[r["part_number"]-1]
        c.execute("INSERT OR REPLACE INTO pack_features VALUES(?,?,?,?,?,?)",
            (r["episode_id"],p.get("hook_style") or p["shots"][0]["camera"]+" — "+p["hook"],
             arc,json.dumps(pace),p.get("emotional_tone") or p.get("moral_theme") or p["shots"][0]["sound"],p["caption"]))


def caption_key(s):
    return db.key(re.sub(r"(?i)^\s*part\s+\d+\s*/\s*\d+", "", re.sub(r"#\w+","",s)))


def save(c,rows):
    for row in rows:
        c.execute("""INSERT INTO tiktok_metrics VALUES(?,?,?,?,?,?,?,?,NULL,CURRENT_TIMESTAMP)
          ON CONFLICT(video_id) DO UPDATE SET caption=excluded.caption,views=excluded.views,
          likes=excluded.likes,comments=excluded.comments,shares=excluded.shares,
          duration=excluded.duration,source=excluded.source,fetched_at=CURRENT_TIMESTAMP""",row)
    # Never infer ownership by upload order or confuse a publishing receipt with a video ID.
    available={}
    for vid,caption in c.execute("SELECT video_id,caption FROM tiktok_metrics"):
        available.setdefault(caption_key(caption),[]).append(vid)
    packs={}
    for eid,caption in c.execute("SELECT episode_id,expected_caption FROM pack_features"):
        packs.setdefault(caption_key(caption),[]).append(eid)
    for key,ids in packs.items():
        if key and len(ids)==1 and len(available.get(key,[]))==1:
            c.execute("UPDATE OR IGNORE tiktok_metrics SET episode_id=? WHERE video_id=? AND episode_id IS NULL",
                      (ids[0],available[key][0]))


def feedback(c):
    row=c.execute("""SELECT p.*,views,likes FROM pack_features p
        LEFT JOIN tiktok_metrics t USING(episode_id) ORDER BY episode_id DESC LIMIT 1""").fetchone()
    if not row or row["views"] is None:
        return ""
    if row["views"]<500 or row["likes"]*100 < 4*row["views"]:
        return ("Open shot 1 with a visible mystery or conflict within the first two seconds. "
                "No slow setup. Tighten dialogue beats for faster visual variety. End the caption "
                "with a specific cliffhanger question without spoiling the next part.")
    return ("Repeat the successful hook style, pacing and emotional tone. Preserve the current series arc. "
            "Do not reuse unrelated characters. Previous creative data only: "+
            json.dumps({k:row[k] for k in ("hook_style","pacing","tone","series_arc")}))


def update(path,folder,offline=False,link=None):
    rows=[]
    if not offline:
        from dotenv import dotenv_values
        env={**dotenv_values(ENV),**os.environ}
        rows=fetch(requests,env)
        if not rows:
            print("No verified TikTok metrics returned. Keeping cached measurements.")
    with db.connect(path) as c:
        schema(c)
        features(c,folder)
        save(c,rows)
        if link:
            if not c.execute("""UPDATE tiktok_metrics SET episode_id=? WHERE video_id=?
                AND episode_id IS NULL AND EXISTS(SELECT 1 FROM pack_features WHERE episode_id=?)""",
                (link[0],link[1],link[0])).rowcount:
                raise ValueError("Need an unlinked, verified video and an existing pack")
        return feedback(c)


def dry_run():
    from unittest.mock import Mock
    def response(data,status=200):
        r=Mock(status_code=status)
        r.json.return_value=data
        return r
    with tempfile.TemporaryDirectory() as root:
        sample = dict(title="Mock Song",author="Fixture",mood="Cinematic",is_commercial=True)
        assert not pick_sound([dict(sample,is_commercial=False),dict(sample,mood="Dance")],"GB")
        assert not pick_sound([sample],"GLOBAL")
        chart_http = Mock()
        denied = response({"code":40101})
        def chart_response(song, region="GLOBAL"):
            return response({"code":0,"data":{"country_code":region,"sound_list":[song]}})
        chart_http.get.side_effect = [chart_response(sample,"GB"), denied,
            chart_response(dict(sample,commercial_regions=["GB"])), denied, denied, denied, denied]
        assert "Mock Song" in sound_block(chart_http)
        assert "Global" in sound_block(chart_http)
        snapshot = Path(root)/"chart.json"
        snapshot.write_text(json.dumps(dict(source=CENTER,date_utc="2000-01-01",GB=[sample])))
        assert "None verified" in sound_block(chart_http,snapshot=snapshot)
        snapshot.write_text(json.dumps(dict(source=CENTER,date_utc=datetime.now(timezone.utc).date().isoformat(),GB=[sample])))
        assert "local chart review" in sound_block(chart_http,snapshot=snapshot)
        print("PASS sound recommendations: UK, global, rights, mood, denied and stale charts")
        path=Path(root)/"test.env"
        http=Mock()
        http.get.return_value=Mock(status_code=200,text="<html></html>")
        assert fetch(http,{},path)==[]
        post=dict(id="123",author={"uniqueId":HANDLE},desc="Part 1/4 · Why this book? #story",
                  video={"duration":64},stats=dict(playCount=500,diggCount=20,commentCount=3,shareCount=2))
        http.get.return_value.text='<script type="application/json">'+json.dumps({"item":post})+'</script>'
        http.post.return_value=response({},401)
        rows=fetch(http,{"TIKTOK_ACCESS_TOKEN":"mock"},path)
        assert rows==[("123",post["desc"],500,20,3,2,64,"public")]
        api=dict(id="123",share_url=PROFILE+"/video/123",video_description=post["desc"],
                 duration=64,view_count=500,like_count=20,comment_count=3,share_count=2)
        http.post.side_effect=[response({},401),response(dict(access_token="new",refresh_token="rotated")),
                               response({"data":{"videos":[api]}})]
        env={"TIKTOK_"+k:"mock" for k in ("ACCESS_TOKEN","CLIENT_KEY","CLIENT_SECRET","REFRESH_TOKEN")}
        assert fetch(http,env,path)[0][-1]=="api" and "rotated" in path.read_text()
        assert normalize(dict(api,share_url=PROFILE.replace(HANDLE,"other")+"/video/123"),"api") is None
        with db.connect(Path(root)/"mock.db") as c:
            schema(c)
            assert not feedback(c)
            c.execute("INSERT INTO series VALUES('s','Test',1,0,'x',1,'[]','ACTIVE','date','test','test')")
            c.execute("INSERT INTO episodes(series_id,part_number,total_parts,title,moral_theme,script_json) VALUES('s',1,1,'test','hope','{}')")
            c.execute("INSERT INTO pack_features VALUES(1,'mystery','arc','[4]','warm','Why this book?')")
            assert not feedback(c)
            for views,likes,low in [(0,0,True),(499,100,True),(500,19,True),(500,20,False)]:
                save(c,[normalize(dict(api,view_count=views,like_count=likes),"api")])
                assert feedback(c).startswith("Open" if low else "Repeat")
            assert c.execute("SELECT count(*) FROM tiktok_metrics").fetchone()[0]==1
    print("PASS offline: empty, single public post, OAuth refresh, owner, upsert and thresholds")


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--dry-run",action="store_true")
    cli.add_argument("--sound",action="store_true",help="Print the current upload recommendation only")
    cli.add_argument("--mock",action="store_true")
    cli.add_argument("--link",nargs=2,metavar=("EPISODE","VIDEO_ID"))
    args=cli.parse_args()
    if args.dry_run or args.mock:
        dry_run()
    elif args.sound:
        print(sound_block(snapshot=config.ROOT/"packs"/"creative_center.json"))
    else:
        print(update(config.DB,config.ROOT/"packs",link=args.link) or "No matched previous episode.")
