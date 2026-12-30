"""Offline: python main.py --dry-run --mock --parts 3. Live: see PIPELINE.md."""
import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

import config
import database
import step1_story
import step2_media
from step3_editor import render, verify, OUTPUT
from step4_publish import TikTok, check, creator, digest, update, upload


class MockTikTok:
    def __init__(self,mode):
        self.mode = mode
        self.received = 0
        self.complete = False

    def post(self,route,body):
        if route=="creator_info/query":
            return dict(creator_username="offline",creator_nickname="Mock",
                        privacy_level_options=["PUBLIC_TO_EVERYONE","SELF_ONLY"],
                        max_video_post_duration_sec=90)
        if route=="status/fetch":
            assert self.received==self.expected
            return {"status":"PUBLISH_COMPLETE" if self.complete else
                    "SEND_TO_USER_INBOX" if self.mode=="draft" else "PROCESSING_UPLOAD"}
        assert route==("inbox/video/init" if self.mode=="draft" else "video/init")
        if self.mode!="draft":
            assert body["post_info"]["is_aigc"]
            assert body["post_info"]["privacy_level"]==(
                "SELF_ONLY" if self.mode=="private" else "PUBLIC_TO_EVERYONE")
        self.expected = body["source_info"]["video_size"]
        return {"publish_id":"offline-"+os.urandom(8).hex(),"upload_url":"https://offline.invalid/"}

    def put(self,url,block,headers):
        assert headers["Content-Range"]==f"bytes {self.received}-{self.received+len(block)-1}/{self.expected}"
        self.received += len(block)


def pending(conn):
    return conn.execute("SELECT * FROM episodes WHERE status!='PUBLISHED' ORDER BY id LIMIT 1").fetchone()


def checkpoint():
    if os.getenv("GITHUB_ACTIONS")=="true":
        subprocess.run(["bash",".github/save_state.sh"],check=True)


def media_present(folder):
    try:
        manifest = json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
        return manifest["status"]=="MEDIA_READY" and manifest.get("renderer")==step2_media.RENDERER and bool(manifest["scenes"]) and all(
            item.is_file() and item.stat().st_size>0
            for scene in manifest["scenes"]
            for item in (folder/scene["clip"],folder/scene["image"],folder/scene["voiceover"],
                         (folder/scene["voiceover"]).with_suffix(".words.json")))
    except (OSError,ValueError,KeyError,TypeError):
        return False


def prepare(path,root,cfg,api,mock,parts,dest=OUTPUT):
    # Verify access before consuming any provider quota. Upload checks again at consent.
    mode = cfg["PUBLISH_MODE"]
    info = creator(api,mode,0)
    with database.connect(path) as conn:
        row = pending(conn)
        if row and row["status"]=="MEDIA_READY":
            folder = root/row["series_id"]/f'part-{row["part_number"]:02}'
            if not media_present(folder):
                print("Rebuilding missing runner media from saved episode",row["id"],flush=True)
                update(conn,row["id"],"SCRIPTED")
                row = pending(conn)
    if row is None:
        step1_story.generate(path,cfg,parts,mock)
    if row is None or row["status"] in ("SCRIPTED","REVIEW"):
        step2_media.process(path,root,cfg,mock)
    with database.connect(path) as conn:
        row = pending(conn)
        if row["status"] not in ("MEDIA_READY","MOCK"):
            raise RuntimeError("Media requires review. No automatic upload.")
        folder = root/row["series_id"]/f'part-{row["part_number"]:02}'
        out = render(folder,dest)
        if mode!="draft" and verify(out)>info["max_video_post_duration_sec"]:
            raise RuntimeError("Rendered video exceeds creator duration limit")
        key = digest(out)
        review = dict(sha256=key,mode=mode,creator=info,mock=mock,
                      caption=json.loads(row["script_json"])["caption"],episode=row["id"])
        out.with_name("review.json").write_text(json.dumps(review,ensure_ascii=False,indent=2),
                                                encoding="utf-8")
        update(conn,row["id"],"READY",video_hash=key,post_mode=mode,
               account_id=info.get("creator_username"),artifact_run=os.getenv("GITHUB_RUN_ID"))
        return review


def regenerate(path,cfg,api,mock,dest=OUTPUT):
    if cfg["PUBLISH_MODE"]!="private":
        raise ValueError("Regeneration requires private mode")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        staged = root/"candidate.db"
        with database.connect(path) as conn, database.connect(staged) as candidate:
            old = pending(conn)
            if not old or old["status"]!="READY" or old["tiktok_publish_id"] or old["post_mode"]!="private":
                raise ValueError("A private, unpublished READY episode is required")
            conn.backup(candidate)
        episode = json.loads(old["script_json"])
        step1_story.recut(episode,cfg,mock)
        with database.connect(staged) as candidate:
            candidate.execute("UPDATE episodes SET script_json=?,status='SCRIPTED' WHERE id=?",
                              (json.dumps(episode),old["id"]))
        review = prepare(staged,root,cfg,api,mock,None,dest)
        with database.connect(staged) as candidate, database.connect(path) as conn:
            fresh = pending(candidate)
            conn.execute("BEGIN IMMEDIATE")
            if pending(conn)!=old or fresh["account_id"]!=old["account_id"]:
                raise RuntimeError("Review or creator changed during regeneration")
            conn.execute("""UPDATE episodes SET script_json=?,video_hash=?,artifact_run=? WHERE id=?""",
                         (fresh["script_json"],fresh["video_hash"],fresh["artifact_run"],old["id"]))
            conn.execute("UPDATE series SET voice=? WHERE series_id=?",
                         (json.loads(fresh["script_json"])["voice"],old["series_id"]))
        print("Regenerated private review without publishing.",flush=True)
        return review


def offline(parts,recut=False):
    simulate_refresh()
    dest = Path("output/mock")/("regenerate" if recut else f"parts-{parts}")/OUTPUT.name
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"test.db"
        lock = None
        for p in range(1,parts+1):
            mode = ("private","draft","public","private")[p-1]
            api = MockTikTok(mode)
            cfg = {"PUBLISH_MODE":mode,"VOICE":config.VOICES[0]}
            if p==1:
                # Simulate the persisted DB from a runner whose files are gone.
                step1_story.generate(path,cfg,parts,True)
                with database.connect(path) as conn:
                    saved = pending(conn)
                    update(conn,saved["id"],"MEDIA_READY")
            if recut and p==1:
                from unittest.mock import patch
                # Exercise the legacy episode without loading the production tracker.
                fixture = dict(title="The Hidden Page",part_number=1,total_parts=4,
                               character_sheet="Clara, a baker",visual_seed=17,
                               voice="en-US-AndrewNeural",
                               scenes=[dict(narration="Mom's book hid secrets.")]*24)
                with patch.object(step1_story,"request_story",side_effect=AssertionError("Unexpected API call")):
                    step1_story.recut(fixture,{},False)
                assert step1_story.valid_beats(fixture["scenes"]) and 62<=fixture["duration"]<=80
                assert fixture["scenes"][-1]["role"]=="cliffhanger"
                assert fixture["voice"]=="en-US-AndrewNeural"
                assert all(s["seed"]==17 and s["emotion"] in step1_story.EMOTIONS and "no characters" in s["prompt"] for s in fixture["scenes"])
                with database.connect(path) as conn:
                    update(conn,saved["id"],"READY",post_mode="private",account_id="offline",
                           artifact_run="previous",video_hash="old")
                legacy = json.loads(saved["script_json"])
                with patch.object(step1_story,"mock_story",side_effect=AssertionError("Expected saved script")):
                    review = regenerate(path,cfg,api,True,dest)
                with database.connect(path) as conn:
                    fresh = pending(conn)
                    assert fresh["status"]=="READY" and fresh["video_hash"]==review["sha256"]
                    assert fresh["id"]==saved["id"] and not api.received and not fresh["tiktok_publish_id"]
                    result = json.loads(fresh["script_json"])
                    assert 11<=len(result["scenes"])<=12 and 62<=result["duration"]<=80
                    assert all(s["motion"] and s["angle"] for s in result["scenes"])
                    def words(script):
                        return " ".join(s["narration"] for s in script["scenes"]).split()
                    assert words(result)==words(legacy)
                return
            review = prepare(path,Path(tmp),cfg,api,True,parts if p==1 else 1,dest)
            with database.connect(path) as conn:
                row = pending(conn)
                if p==1:
                    assert row["id"]==saved["id"] and row["series_id"]==saved["series_id"]
                episode = json.loads(row["script_json"])
                identity = tuple(episode[k] for k in ("series_id","visual_seed","character_sheet",
                                                      "story_outline_json","voice"))
                lock = lock or identity
                assert lock==identity and row["part_number"]==p
                assert episode["scenes"][0]["seconds"]>=5
                assert bool(episode["scenes"][-1]["overlay"])==(p<parts)
                status = upload(conn,row,dest,api,review["sha256"],mode,review["caption"])
                assert status==("DRAFT" if mode=="draft" else "PROCESSING")
                assert conn.execute("SELECT current_part FROM series").fetchone()[0]==p-1
                api.complete = True
                for _ in range(2):
                    assert check(conn,row["id"],api)=="PUBLISHED"
                series = conn.execute("SELECT * FROM series").fetchone()
                assert series["current_part"]==p and (series["status"]=="COMPLETED")== (p==parts)
                print(f"MOCK {mode} {p}/{parts} {status} -> PUBLISHED {series['status']}",flush=True)


def simulate_refresh():
    import auth_tiktok
    from unittest.mock import Mock, patch
    with tempfile.TemporaryDirectory() as tmp, patch.object(auth_tiktok,"TOKEN",Path(tmp)/"mock.json"), \
            patch.dict(os.environ,{"GITHUB_ACTIONS":"false"}), patch.object(auth_tiktok,"exchange") as exchange:
        auth_tiktok.store(dict(access_token="expired",refresh_token="old",expires_at=0))
        exchange.return_value = dict(access_token="new",refresh_token="rotated",expires_at=9999999999)
        cfg = {}
        assert auth_tiktok.access(cfg)=="new" and auth_tiktok.access(cfg)=="new"
        assert exchange.call_count==1 and cfg["TIKTOK_REFRESH_TOKEN"]=="rotated"
        print("PASS offline OAuth refresh and token rotation",flush=True)
    import sys
    hosted = {"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":auth_tiktok.REPO,"GH_TOKEN":"fixture"}
    for status in (401,200):
        http = Mock()
        bad = Mock(status_code=status)
        bad.json.return_value = {"error":{"code":"access_token_invalid"}}
        ok = Mock(status_code=200)
        ok.json.return_value = {"error":{"code":"ok"},"data":{"verified":True}}
        http.post.side_effect = [bad,ok,ok]
        cfg = dict(TIKTOK_ACCESS_TOKEN="expired",TIKTOK_REFRESH_TOKEN="previous")
        with patch.dict(os.environ,hosted,clear=True), patch.dict(sys.modules,{"requests":http}), \
                patch.object(auth_tiktok,"exchange",return_value=dict(access_token="fresh",refresh_token="next")) as issue, \
                patch.object(subprocess,"run") as gh:
            api = TikTok(cfg)
            assert api.post("creator_info/query",{})["verified"]
            assert api.post("creator_info/query",{})["verified"]
            assert issue.call_count==1 and gh.call_count==2
            for call,(name,value) in zip(gh.call_args_list,[
                    ("TIKTOK_REFRESH_TOKEN","next"),("TIKTOK_ACCESS_TOKEN","fresh")]):
                assert call.args[0]==["gh","secret","set",name,"--repo",auth_tiktok.REPO]
                assert call.kwargs["input"]==value and call.kwargs["check"]
            assert http.post.call_args.kwargs["headers"]["Authorization"]=="Bearer fresh"
    print("PASS hosted 401 and invalid-token refresh, both secret writes and reuse",flush=True)


def live(args):
    if args.regenerate:
        cfg = config.load()
        regenerate(config.DB,cfg,TikTok(cfg),False)
        return
    with database.connect(config.DB) as conn:
        row = pending(conn)
        if row and row["status"] in ("UPLOADING","PROCESSING","DRAFT"):
            print(check(conn,row["id"],TikTok(config.load(generation=False))))
            return
        if args.approve:
            if not row or not args.mode or not args.consent:
                raise ValueError("Review required. See PIPELINE.md")
            cfg = config.load(generation=False)
            if args.mode!=cfg["PUBLISH_MODE"]:
                raise ValueError("Selected audience differs from configured mode")
            caption = args.caption or json.loads(row["script_json"])["caption"]
            print(upload(conn,row,OUTPUT,TikTok(cfg),args.approve,args.mode,caption,checkpoint))
            return
        if row and row["status"]=="READY":
            print("Awaiting review of run",row["artifact_run"])
            return
        if row and row["status"] not in ("SCRIPTED","MEDIA_READY"):
            raise RuntimeError("Manual review required: "+row["status"])
    cfg = config.load()
    prepare(config.DB,config.OUTPUT,cfg,TikTok(cfg),False,args.parts)
    print("Prepared for creator review. No upload yet.")


if __name__=="__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock",action="store_true")
    ap.add_argument("--dry-run",action="store_true")
    ap.add_argument("--parts",type=int,choices=range(1,5))
    ap.add_argument("--approve")
    ap.add_argument("--regenerate",action="store_true")
    ap.add_argument("--mode",choices=["public","private","draft"])
    ap.add_argument("--caption")
    ap.add_argument("--consent",action="store_true")
    args = ap.parse_args()
    if args.dry_run!=args.mock:
        ap.error("Specify --dry-run --mock together")
    if args.regenerate and (args.approve or args.consent or args.caption or args.mode):
        ap.error("Regeneration cannot be combined with publishing options")
    if args.mock:
        offline(args.parts or 1,args.regenerate)
    else:
        live(args)
