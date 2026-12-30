# Cartoon studio

## Regenerate without publishing

In Run workflow, select **Regenerate**, choose **private**, leave review ID,
hash and caption blank and leave consent unchecked. This requires a pending
private READY episode. The runner creates a new storyboard for the same part
and saves the new review reference only after artifact upload succeeds.
Review the replacement video and use its new run ID and hash for any later
approval. Scheduled runs still wait for review.

Test locally with `python main.py --dry-run --mock --regenerate`.

Use Python 3.11 or newer, FFmpeg and ffprobe with libass, zoompan, AAC and libx264.
Install the Python packages with `python -m pip install -r requirements.txt`.
The editor synthesizes its own piano loop offline. There are no downloaded recordings.
The -18 dB setting is gain on the bed, not measured relative loudness.

## Motion

New episodes use 20–24 shots over 65–75 seconds. Classic keyframes are enlarged
locally from 576×1024 to 1080×1920. Each real keyframe and its motion prompt
can be sent to a public Hugging Face Space. Use only material suitable for
public processing. The anonymous Gradio worker has a single 45-second budget
per shot, including queue time and download. It tries LTX and checks for an
image input before using AnimateDiff. Leave SVD_NONCOMMERCIAL_RESEARCH unset
for publishing. The optional SVD demo is restricted to noncommercial research.

If generation fails or returns a still, FFmpeg moves the camera and two layers
of rain or dust. Check motion_source in the episode or the shot logs for the
provider or local-parallax. Local effects do not animate character joints.
Six extra frames per outgoing clip accommodate each 0.2 s xfade without
shortening narration. Offline tests use smaller proxy clips for the final
1080×1920 encode. Run python test_motion.py --dry-run --mock to exercise
full-size clip conversion and timeout handling with synthetic input.

## Offline verification

Run these from the project root. The offline path uses Pillow, temporary SQLite, placeholder frames,
simulated voice timings, simulated OAuth rotation and simulated TikTok transfers. FFmpeg and
ffprobe run for real. No real token is loaded and no content is sent.

    python main.py --dry-run --mock --parts 1
    python main.py --dry-run --mock --parts 3

The last render is output/final_tiktok.mp4. A pending review is protected by using output/mock instead.
The mock narration is silent. The piano bed is audible. These previews test the transport and layout,
not live service eligibility, voice quality or character likeness.

## Live setup

Use a private repository. The committed SQLite history contains scripts and creator metadata.
Copy .env.example to .env and use a registered TikTok web client with an HTTPS callback.
Run `python auth_tiktok.py` locally and open the printed URL yourself. Paste the complete
redirect URL back into the hidden prompt. Keep tiktok_token.json private.
The OAuth grant must include user.info.basic, video.publish and video.upload.
See [TikTok Login Kit](https://developers.tiktok.com/doc/login-kit-web/) and
[posting guidelines](https://developers.tiktok.com/doc/content-sharing-guidelines/).
TikTok restricts unaudited clients and may reject personal/internal uploader apps.
This workflow is for noncommercial content only. Do not self-approve commercial posts with it.

Configure the six requested GitHub secrets from .env.example, including PUBLISH_MODE.
Pollinations Classic uses no credentials. Requests are spaced at least 45 seconds apart.
Pillow upscales 576×1024 source images to 1080×1920 locally. No paid image fallback.
Add GH_PAT as an Actions repository secret. Use a fine-grained token limited to
this repository with Secrets read and write permission. Keep it out of Git.
The runner uses GH_TOKEN only to write rotated credentials via gh secret set.
Renew the PAT before expiry. A revoked or expired TikTok refresh grant requires
fresh authorization. The two secret writes are separate, with refresh first.
Without that credential run `python auth_tiktok.py --sync` locally when the token
expires. This renews the local grant before updating GitHub Secrets. The hosted job
checks creator access before rendering and rebuilds missing files from the saved script.
Never commit tokens.
Check free-only service access, usage rights, Actions minutes, storage and provider billing controls
first. Set FREE_ONLY_CONFIRMED=true locally or as a repository variable only after verification.
That flag is an operator attestation. It cannot enforce provider-side billing limits.
Use one production runner and one authoritative database. Never run a separate live copy concurrently.

## Operation

The workflow runs at 11:00 and 19:00 UTC (12:00 and 20:00 WAT).
It prepares one pending video or reconciles one receipt. It cannot guarantee two posts a day.
Enable Actions write access for contents and allow the workflow to commit to main.
Unchanged SQLite state causes no empty commits.

1. Run manually with blank inputs or let the schedule prepare a review.
2. Download cartoon-review. Review the full MP4, caption and creator in review.json.
   Check privacy choices in creator. Private maps to SELF_ONLY, public to PUBLIC_TO_EVERYONE.
   Interaction permissions are off. The AI-generated flag is enabled on direct posts.
   For draft, verify the authorized account and finish the caption, AI label and publishing in TikTok.
3. To upload, dispatch on main with the preparation run's numeric ID, video SHA-256,
   selected audience matching PUBLISH_MODE, optional edited caption and explicit consent.
   [TikTok Music Usage Confirmation](https://www.tiktok.com/legal/page/global/music-usage-confirmation/en)
   applies. Uploads require the creator's approval for each video.
4. A later run checks the existing receipt once. Only PUBLISH_COMPLETE advances the series.
   Draft inbox delivery does not count as publication. Never manually resubmit an uncertain upload.
5. FAILED, INITIALIZING without a receipt, or REVIEW requires inspection. Resolve provider access,
   fallbacks or overlong narration before creating more content. Keep the original run and database
   if a state push fails. Recover the latest saved state before allowing another live execution.

For local live operation run `python main.py` to prepare and view output/review.json.
After reviewing, use `python main.py --approve VIDEO_SHA256 --mode private --consent`.
Use --caption to edit the caption. Run without flags to check an existing receipt once.
No GitHub Actions monitoring is required.
