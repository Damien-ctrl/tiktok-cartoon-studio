"""TikTok v2. Never treat an accepted upload or an inbox draft as a published post."""
import hashlib
from urllib.parse import urlsplit

import auth_tiktok
import database
from step3_editor import verify

LEVEL = {"public":"PUBLIC_TO_EVERYONE","private":"SELF_ONLY"}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


class TikTok:
    def __init__(self,cfg):
        self.cfg = cfg

    def post(self,route,body):
        import requests
        token = auth_tiktok.access(self.cfg)
        for attempt in range(2):
            res = requests.post(auth_tiktok.API+"post/publish/"+route+"/",json=body,
                headers={"Authorization":"Bearer "+token},timeout=40,allow_redirects=False)
            if res.status_code not in (200,401):
                raise RuntimeError(f"TikTok HTTP {res.status_code} on {route}")
            payload = res.json() if res.status_code==200 else {}
            err = payload.get("error",{}).get("code")
            if res.status_code==401 or err=="access_token_invalid":
                if attempt:
                    raise RuntimeError("TikTok rejected the refreshed token")
                # access persists BOTH rotated secrets before retrying this request.
                token = auth_tiktok.access(self.cfg,force=True)
                continue
            if err!="ok":
                raise RuntimeError(f"TikTok rejected {route}: {err}")
            return payload["data"]
        raise RuntimeError("TikTok authorization failed")

    def put(self,url,block,headers):
        import requests
        try:
            result = requests.put(url,data=block,headers=headers,timeout=180,allow_redirects=False)
        except requests.RequestException:
            raise RuntimeError("Interrupted media transfer. Reconcile the saved receipt.") from None
        if result.status_code not in (201,206):
            raise RuntimeError(f"Upload HTTP {result.status_code}")


def creator(api,mode,seconds):
    if mode=="draft":
        return {}
    info = api.post("creator_info/query",{})
    if LEVEL[mode] not in info["privacy_level_options"]:
        raise RuntimeError("Privacy selection unavailable for this creator/app")
    if seconds>info["max_video_post_duration_sec"]:
        raise RuntimeError("Video exceeds creator duration limit")
    return info


def update(conn,eid,status,**values):
    if not set(values)<= {"video_hash","artifact_run","post_mode","tiktok_publish_id","account_id"}:
        raise ValueError("Invalid update")
    fields = ["status=?"]+[f"{k}=?" for k in values]
    conn.execute("UPDATE episodes SET "+",".join(fields)+" WHERE id=?",
                 (status,*values.values(),eid))
    conn.commit()


def check(conn,eid,api):
    row = conn.execute("SELECT * FROM episodes WHERE id=?",(eid,)).fetchone()
    if row["status"]=="PUBLISHED":
        return "PUBLISHED"
    if not row["tiktok_publish_id"]:
        raise RuntimeError("No receipt. Reconcile the prior attempt before resubmitting.")
    result = api.post("status/fetch",{"publish_id":row["tiktok_publish_id"]})
    status = result["status"]
    if status=="PUBLISH_COMPLETE":
        database.published(conn,eid)
        return "PUBLISHED"
    if status=="FAILED":
        update(conn,eid,"FAILED")
        raise RuntimeError("TikTok processing failed. Review before retry.")
    stage = "DRAFT" if status=="SEND_TO_USER_INBOX" else "PROCESSING"
    update(conn,eid,stage)
    return stage


def upload(conn,row,path,api,approval,mode,caption,checkpoint=lambda:None):
    if row["status"]!="READY" or row["post_mode"]!=mode:
        raise ValueError("Wrong episode state or mode")
    if not approval or approval!=row["video_hash"] or approval!=digest(path):
        raise ValueError("Approval must match the reviewed video SHA-256")
    if not caption.strip() or len(caption)>2200:
        raise ValueError("Invalid caption")
    info = creator(api,mode,verify(path))
    if info.get("creator_username")!=row["account_id"]:
        raise RuntimeError("Creator changed since review")
    size = path.stat().st_size
    chunk = min(size,10*1024**2)
    count = size//chunk
    body = {"source_info":{"source":"FILE_UPLOAD","video_size":size,
                           "chunk_size":chunk,"total_chunk_count":count}}
    route = "inbox/video/init"
    if mode!="draft":
        route = "video/init"
        body["post_info"] = dict(title=caption,privacy_level=LEVEL[mode],is_aigc=True,
                                  disable_comment=True,disable_duet=True,disable_stitch=True)
    # Claim before the first side effect. An ambiguous failure must not cause a duplicate.
    claim = conn.execute("UPDATE episodes SET status='INITIALIZING' WHERE id=? AND status='READY'",
                         (row["id"],))
    if claim.rowcount!=1:
        raise RuntimeError("Another run claimed this episode")
    conn.commit()
    checkpoint()
    result = api.post(route,body)
    update(conn,row["id"],"UPLOADING",tiktok_publish_id=result["publish_id"])
    checkpoint()
    url = result["upload_url"]
    if urlsplit(url).scheme!="https":
        raise ValueError("Insecure TikTok upload URL")
    with path.open("rb") as f:
        for i in range(count):
            start = f.tell()
            block = f.read(chunk if i<count-1 else size-start)
            api.put(url,block,{"Content-Type":"video/mp4","Content-Length":str(len(block)),
                       "Content-Range":f"bytes {start}-{f.tell()-1}/{size}"})
    update(conn,row["id"],"PROCESSING")
    return check(conn,row["id"],api)
