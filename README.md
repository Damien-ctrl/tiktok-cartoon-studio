# Muse production packs

## Read-only performance feedback

Before Gemini writes a new episode, the generator refreshes @pocketparables3d metrics via TikTok Display API video.list. Use a token authorized for video.list. Configure TIKTOK_ACCESS_TOKEN, TIKTOK_REFRESH_TOKEN, TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET in the ignored .env. The existing publishing authorization may lack this read scope. Refresh replaces the token pair locally. If no verified API videos are available, a bounded HTTP fallback reads public TikTok page metadata without login, browser control or challenge bypasses. Public pages may omit all counters.

Run `python tiktok_analytics.py` for a standalone refresh. The local database stores the latest verified counts and captions in tiktok_metrics and creative details in pack_features. The tables join by episode_id. Unique caption matches ignore hashtags, part prefixes, spacing and punctuation. For an edited caption use `python tiktok_analytics.py --link EPISODE_ID VIDEO_ID` with a verified video already fetched. Publishing receipts are separate. Keep the production database local.

Only the immediately preceding pack informs the next prompt. Below 500 views or below 4% likes per view triggers a faster opening and stronger question. Otherwise Gemini gets the successful pacing, tone and hook style. Missing measurements leave guidance neutral. If a refresh fails, the latest saved data remains available. No public caption or account secret is passed to Gemini by the analytics module. Generated results still need editorial review.

Offline checks use `python tiktok_analytics.py --dry-run --mock` and `python make_pack.py --dry-run --mock` with temporary databases. The analytics command also accepts `--dry-run` alone.

## Assemble a finished vertical cut

Use Python 3.11+ with the dependencies in requirements.txt, FFmpeg with libass, and ffprobe on PATH. In the project root on Windows run:

```powershell
.venv\Scripts\python.exe assemble_episode.py --episode 1
```

Place shot_01.mp4 through shot_16.mp4 in `packs/episode_1_the_hidden_page/clips/` before running. Leave extra takes outside this directory. Use the Muse durations in Part B of muse_prompts.md. For Episode 1, shot 06 covers two lines in a single 6-second source clip. Longer shots are trimmed. Speed ranges from 0.8× to 1.12×. A clip too short for this range triggers an error with its required length.

Assembly uses voice/voiceover.wav, voice/words.ass and voice/timing.json without contacting a speech service. Changing the voice lines invalidates this timing. Source audio is replaced with narration and the original local piano bed. The editor writes `final_tiktok.mp4`, `captions.ass` and `assembly.json` beside the prompts after validation. Rerunning replaces these outputs. Nothing is published.

Use `python assemble_episode.py --episode 1 --dry-run --mock` to test with synthetic tones and color cards under `mock/`. This mode never reads real clips, calls speech services or replaces a live edit.

[Episode 1 · The Hidden Page](packs/episode_1_the_hidden_page.md)

Use Python 3.11 or later. Run locally from this folder.

- `python make_pack.py --show 1` prints an existing pack without advancing the series.
- `python make_pack.py --dry-run --mock` checks standalone and multipart tracking in temporary databases.
- `python make_pack.py` saves the next episode to `packs/` and prints it. Keep the Markdown and database together.

The saved Clara premiere uses local writing and requires no API call. For new writing install python-dotenv and configure GEMINI_API_KEY in the ignored .env file. Only set FREE_ONLY_CONFIRMED=true after confirming the key cannot incur charges. This is a user attestation. The program cannot inspect billing. It sends story context to Gemini 3.5 Flash Lite and stops on failure.

PACKED records the script and advances the series counter before narration. If speech generation fails, resume with python make_pack.py --episode ID. No video is rendered or published. The legacy renderer workflow is manual only. Keep it separate from pack production. Muse generation is a separate manual step subject to your account allowance.

The database rejects duplicate series premises, episode slots and scripts using normalized text. The generator checks character names and saved descriptions across series and preserves cast references within a series. Review paraphrased stories or renamed lookalikes manually.
## Voice-first packs

Run `python make_pack.py --voice Ava` to use Ava for a new narrator. New stories otherwise default to Andrew. Continuations inherit the previous saved narrator when available. Named dialogue uses the other voice. Creating a new recording sends the voice lines to Microsoft via edge-tts, including when skipping images with `--prompts-only`. Existing recordings are reused after checking the script, audio hash and frame count. To intentionally regenerate a take, move the existing voice folder aside and run `python make_pack.py --episode ID --voice Ava --prompts-only` before ordering clips.

Each Part B heading shows the minimum whole seconds of source footage at the editor's 0.8× speed floor, followed by the final edited duration. Pick the next longer available duration if needed. Use the timed Part B headings over the original script estimates.

## Muse frame packs

Run `python make_pack.py` for a new story part. To rebuild an existing episode without advancing, use `python make_pack.py --episode 1`. Add `--prompts-only` to skip image requests. Each pack keeps the original script alongside a directory with `muse_prompts.md` and `frames/`. The Hidden Page combines the roll split and falling crumbs in shot 06.

Rendering needs FFmpeg on PATH and a Pollinations key with balance and usage access. After confirming account rights and free-only use, set `POLLINATIONS_API_KEY` and `POLLINATIONS_FREE_ONLY_CONFIRMED=true` in the untracked .env. Never commit a key. The renderer checks for zero paid balance and sufficient free tier before each request at 0.002 Pollen per image (0.034 for 17). Missing credentials leave prompts ready. Changed pricing, missing balance detail or generation errors stop rendering. Resume with `--episode ID` because story registration precedes rendering.

The first listed actor supplies the single model seed in group shots. Seeds aid continuity without guaranteeing identity. Review each PNG before animation. Existing files are preserved, so move any rejected frame aside before resuming. Local Lanczos scaling and center cropping produce 1080×1920 PNGs. Use `python make_pack.py --dry-run --mock` for isolated offline tests.

### TikTok sound metadata

New episode Markdown upload kits check the seven-day UK chart, then the global chart. Run `python tiktok_analytics.py --sound` to recheck at upload. No music is downloaded or added. TikTok can deny unauthenticated chart requests. A refusal, missing mood or missing rights evidence leaves the original mix intact. Reconfirm the exact name and artist in UK Commercial Sounds for the intended placement before using a track.

Optional fallback if the public chart is inaccessible: transcribe a same-day Creative Center seven-day chart review into `packs/creative_center.json` in chart order using this format. Replace placeholders with verified values. Mark commercial eligibility only after checking UK availability. This is a trusted local record, not a native TikTok export.

```json
{"date_utc":"YYYY-MM-DD","source":"https://ads.tiktok.com/creative/creativeCenter/trends","GB":[],"GLOBAL":[{"title":"Exact sound title","author":"Exact artist","mood":"Cinematic","is_commercial":true,"commercial_regions":["GB"]}]}
```

See the [episode workflow](EPISODE_WORKFLOW.md) for offline previews, flexible durations, silent and narrated cuts, and persistent character and environment references.
