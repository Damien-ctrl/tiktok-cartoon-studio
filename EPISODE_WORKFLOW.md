# Visual episode workflow

## Environment continuity

Each pack stores `environment_bible.json` locally and in its saved pack record. A location keeps its name, series-specific seed, architecture, dimensions, geography, entrances, windows, furniture, materials, palette, landmarks and camera axis. Name every recurring location exactly as before. Existing locations retain the original profile even when omitted for a whole episode. Legacy packs without structured profiles retain their original prose on resume.

Use `environment_prompts.md` for empty-set references. Save an approved PNG under the indicated `environments/set_….png` path. Subsequent parts copy existing plates from the series without replacing a local copy. This step does not generate images or send plates to a provider. Part A includes the opening environment in every shot. Part B keeps continuity beside each motion block so the pasteable motion stays under 200 characters.

The fields `time_of_day`, `weather`, `light_direction` and `props` carry forward separately for each location. Use `scene_changes` before a shot or `end_changes` after it. For example, `"end_changes":{"props":"Key in blue door, red tin empty on counter"}` replaces the entire props field at that location. For a transfer between sets, update both locations. The recorded closing state carries into the next part.

Run `python -m unittest test_environment_bible` for offline checks of location changes, reference reuse and overwrite protection.

## Episode generation

Use the workspace virtual environment. Generate an offline example with `python make_pack.py --dry-run --duration 90 --mode narrated --tone parable`. Use `--dry-run --mock` for the legacy regression suite plus an offline sample. Add `--render-preview` for dummy motion and synthetic speech tones. Preview files live under previews, never the live episode queue. The authored ferry fixture demonstrates structure. Longer previews split its actions into coverage, and multipart previews exercise continuity with fixture data. They are not new Gemini scripts.

Choose --tone parable, quiet or adventure. Choose --mode narrated or silent. New episodes without a requested duration use 65 to 120 seconds in five-second increments, weighted by tone. --duration 60 means 65s (13 shots). 90, 120, 180 and 300 give 18, 24, 36 and 60 shots. Five seconds per shot. A short cut below 75s overrides the original studio minimum. Use 90 or longer to meet it. --parts 1 requests a standalone, 2 to 4 a series. Finish any active series first.

For production the Gemini free-only gate still applies. --prompts-only skips images but still writes a live pack and records real speech when narrated. --episode ID resumes a saved pack with its original plan. Preserve character_bible.json with the pack. Voice IDs are reserved in silent packs but no voice is generated. The immutable descriptions and seeds support model consistency. Attach approved reference images and review outputs separately.

Put shot_01.mp4 onward in clips. Run `python assemble_episode.py --episode ID`. The editor reads edit_plan.json, or the legacy voice track if absent. Optional --mode and --duration on assembly check compatibility. Silent exports have an instrumental track only. Narrated exports retain word captions. Do not mix mock outputs into release folders.
