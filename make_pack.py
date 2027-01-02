"""Local Muse packs with read-only TikTok feedback. No publishing calls."""
import argparse
import hashlib
import subprocess
import sqlite3
from contextlib import closing
from urllib.parse import quote, urlencode
import json
import os
import random
import re
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError

import config
import database as db
import tiktok_analytics as analytics
import environment_bible as environments

STYLE = ("Vertical 9:16, cinematic 3D Pixar-style animation, expressive stylized forms, "
         "soft bounced light, tactile materials, gentle depth of field, no watermark or captions.")
DURATIONS = (60,90,120,180,300)
TONES = {
    "parable": "A small sacrifice costs something. Let a repeated object acquire new meaning in the payoff.",
    "quiet": "One intimate task, minimal interaction. Use breath, hesitation, negative space and a tiny decisive gesture.",
    "adventure": "A playable chase, rescue or gadget clash. Establish geography wide, track one direction, cut on contact to reaction. One physical action per shot.",
}
ANGLES = {
    "wide": ("Wide", "Show feet, obstacle, destination and screen direction in one clear silhouette."),
    "ots": ("Over-the-shoulder", "Keep a soft shoulder on one edge, show the far eyeline and the object between them."),
    "close": ("Close-up", "Frame eyes and the active object together. Keep the focus on the change of expression."),
    "reaction": ("Extreme Close-Up", "Frame eyes and brows only. Crop above the nose tip, excluding hands and mouth."),
    "dialogue": ("Over-the-Shoulder (OTS)", "Keep the near shoulder soft in the foreground. Keep lips, hands and feet outside the frame."),
    "travel": ("Back-Three-Quarter", "Track behind one shoulder, waist up. Keep the jaw turned away and feet below frame."),
    "prop": ("Insert / Cutaway Macro", "Isolate the object in shallow focus. Crop out faces and wrists. Hide the grip behind the object."),
    "reveal": ("Wide Atmospheric Silhouette / Low Angle", "Look up into rim light. Mask lower bodies with foreground scenery and keep faces in shadow."),
}


def direct(s):
    action = s["action"].casefold()
    if re.search(r"\b(pick(?:s|ing)? up|pass(?:es|ing)?|hand(?:s|ing)? over|grab(?:s|bing)?|receiv(?:es|ing)|giv(?:es|ing)|draws? out)\b",action):
        return "prop"
    if s["speaker"]!="NARRATOR":
        return "dialogue"
    if re.search(r"\b(tears?|weeps?|cries|blinks?|sobs?|eyes widen)\b",action):
        return "reaction"
    if re.search(r"\b(walks?|walking|runs?|running|strides?|steps? forward)\b",action):
        return "travel"
    if re.search(r"\b(reveals?|unveils?|emerges?)\b",action):
        return "reveal"
    return s["camera"]


def frame_shots(p):
    for shot in p["shots"]:
        if "blocking" not in shot:
            shot["camera"] = direct(shot)
        if shot["camera"] not in ANGLES:
            raise ValueError("Missing action-specific framing")
    return p


def clara(series):
    shots = [
        ("prop", "Slide along the brown spine as Clara lifts the book. The gilded page edges flash amber, then stop.",
         "Leather creak, a single low piano note"),
        ("reaction", "Hold on Clara’s hazel eyes. At the second rattle her gaze snaps down toward the spine.",
         "Two muffled ticks, cut the piano"),
        ("travel", "Glide behind Clara from the bolted door to the counter. Her bun sways as she walks toward the covered dough.",
         "Clock ticks, cloth rustle, warm felt piano"),
        ("reaction", "Clara’s eyelids drift shut as she inhales the cinnamon. Amber specks float past her lashes.",
         "Lid pop, soft inhale, piano returns"),
        ("prop", "Follow the spiral of icing as Clara lifts one roll. The empty rack falls out of focus behind it.",
         "Rack chime, two tender notes"),
        ("dialogue", "Look past Clara’s shoulder at the roll above the apron. Its halves come apart from opposite edges of the frame, exposing a dry seam.",
         "Dry crust crack, muted strings"),
        ("prop", "Follow crumbs falling from the broken seam onto the yellow apron. Hold on the last bouncing crumb.",
         "Tiny taps, let the last note decay"),
        ("prop", "Skim the paper as a page turns. Raking light catches a translucent butter crescent beside the recipe.",
         "Page flutter, high glassy piano"),
        ("prop", "Hold overhead on the stain. Only the edge of Clara’s thumb enters and settles into the crescent.",
         "Sleeve brush, sustained warm chord"),
        ("reaction", "Push toward the pendant reflected in Clara’s eyes. She blinks back a tear that catches the amber light.",
         "Quiet breath, soft cello swell"),
        ("dialogue", "From behind Clara’s right ear, focus on the book’s spine as it tilts toward her. The loose cover shifts.",
         "Repeat the opening ticks, drop strings"),
        ("prop", "Lock onto the gilt corner suspended over the yellow apron. One gentle shake sends a ripple down the binding.",
         "Binding knock, short pizzicato pulse"),
        ("prop", "Follow drifting flour down to a loose cloth corner. The corner curls up as the dust clears.",
         "Powder puff, piano pauses"),
        ("reveal", "From counter height, frame Clara against the indigo window. The raised lining casts a long shadow as a hidden pocket emerges above the book’s rim.",
         "Fabric peeling, low rising strings"),
        ("prop", "Rack focus from blue stitches on the pocket to the identical seam on Clara’s apron.",
         "Thread tug, delicate bell"),
        ("prop", "Track the sealed cream envelope sliding free. Its corner trembles, with the addressed side turned away.",
         "Paper slide, music falls away"),
        ("reaction", "Push in as Clara’s hazel eyes widen in recognition. Hold on the wet lashes. Cut before the envelope opens.",
         "Caught breath, unresolved piano chord"),
    ]
    lines = [
        "Something rattled inside the cover of Mom’s recipe book.",
        "I hadn’t opened it since her funeral.",
        "The bakery was locked. My dough needed another hour.",
        "I wanted to get her Sunday rolls right.",
        "Mom’s always melted on your tongue.",
        "Mine smelled exactly the way hers did.",
        "But the middles fell apart in my hands.",
        "A crescent of butter marked her favourite recipe.",
        "My thumb fit perfectly inside the little stain.",
        "For a moment, I could feel her guiding my hand.",
        "Then I heard it again, under the leather.",
        "I shook the book, expecting a loose coin.",
        "Only flour fell, but my nail caught the lining.",
        "I peeled it back and found a tiny pocket.",
        "I knew those blue stitches. Mom had sewn my apron.",
        "My hands shook as I pulled out a sealed envelope.",
        "That was my name. And that was Mom’s handwriting.",
    ]
    return dict(title="The Hidden Page", hook="Something rattled inside Mom’s recipe book",
        cast={"Clara":series["character_sheet"]+" Human. Amber key from camera left, cool violet rim, soft freckles."},
        sets={"Bakery":"Midnight after closing. Walnut worktop across foreground, copper pendant left, "
              "rainy indigo window behind, oven glowing right. Cinnamon rack, covered dough and jar. "
              "Quiet grief turning to curiosity. Keep the same layout and amber lighting."},
        shots=[dict(seconds=5 if len(line.split())>=9 else 4, camera=c, action=action,
                    speaker="NARRATOR", line=line, sound=sound, location="Bakery", actors=["Clara"])
               for (c,action,sound),line in zip(shots,lines,strict=True)],
        caption="I thought Mom left me a recipe. Then I heard something inside the cover. Would you open it?",
        hashtags=["#StoryTime","#Animation","#FamilySecrets","#BakingTikTok","#ForYou"])


def plan(duration, mode, tone, prior):
    tone = tone or (prior[-1].get("tone","parable") if prior else random.choices(list(TONES))[0])
    mode = mode or (prior[-1].get("mode","narrated") if prior else "narrated")
    if tone not in TONES or mode not in ("silent","narrated") or duration not in (*DURATIONS,None):
        raise ValueError("Unsupported episode options")
    choices = list(range(65,121,5))
    last = prior[-1].get("target") if prior else None
    weights = [0 if t==last else 4 if (tone=="adventure" and t>=95 or tone=="quiet" and t<=85 or tone=="parable" and 80<=t<=105) else 1 for t in choices]
    target = max(65,duration) if duration else random.choices(choices,weights=weights)[0]
    return dict(target=target, count=target//5, mode=mode, tone=tone)


DETAILS = ("blocking","expression","prop","lighting","camera_move","outcome")


def direct_plan(p, spec):
    if len(p["shots"])!=spec["count"]:
        raise ValueError(f"Expected {spec['count']} distinct shots")
    p.update(spec)
    for i,s in enumerate(p["shots"],1):
        for field in (*DETAILS,"pose","motion","sound"):
            if not isinstance(s.get(field),str) or not s[field].strip():
                raise ValueError(f"Missing {field} on shot {i}")
        s["seconds"]=5
        s["action"]=" ".join(s[k].strip() for k in DETAILS)
        if spec["mode"]=="silent":
            s.update(speaker="NARRATOR",line="")
        elif not s.get("line","").strip():
            raise ValueError(f"Missing voice on shot {i}")
    if len({db.key(s["action"]) for s in p["shots"]})!=spec["count"]:
        raise ValueError("Repeated visual beat")
    if len({s["camera"] for s in p["shots"]})<3:
        raise ValueError("Use varied coverage")
    return p


def validate(p):
    assert_text = lambda x: isinstance(x,str) and bool(x.strip())
    for field in ("title","hook","caption"):
        if not assert_text(p[field]):
            raise ValueError(field)
    for group in ("cast","sets"):
        if not isinstance(p[group],dict) or not p[group] or not all(
                assert_text(k) and assert_text(v) for k,v in p[group].items()):
            raise ValueError(group)
    if not 1<=len(p["cast"])<=3 or not 13<=len(p["shots"])<=60:
        raise ValueError("Invalid cast or shot count")
    for s in p["shots"]:
        if (s["seconds"] not in (4,5) or s["camera"] not in ANGLES or
            s["location"] not in p["sets"] or not isinstance(s["actors"],list) or
            not set(s["actors"])<=p["cast"].keys() or
            s["speaker"] not in ["NARRATOR",*s["actors"]] or
            not all(assert_text(s[k]) for k in ("action","sound")) or
            (p.get("mode")!="silent" and not assert_text(s["line"]))):
            raise ValueError("Invalid shot or unknown speaker")
    duration = sum(s["seconds"] for s in p["shots"])
    tags = p["hashtags"]
    if not 65<=duration<=300 or len(tags)!=5 or len(set(t.lower() for t in tags))!=5 or not all(
            re.fullmatch(r"#\w+",t) for t in tags):
        raise ValueError("Invalid runtime or hashtags")
    return duration


def markdown(p,series,part,eid):
    duration = validate(p)
    total = series["total_parts"]
    label = f"Part {part} of {total}" if total>1 else "Standalone long story"
    outline = json.loads(series["story_outline_json"])
    lines = [f"# Episode {eid} · {p['title']}", "",
             f"**{series['series_title']} · {label} · {duration}s · {len(p['shots'])} shots**",
             "",f"Continuity seed {series['visual_seed']} · {outline[part-1]}", "",
             "## Character bible", "", f"**{len(p['cast'])} on-screen character(s).** Save each reference once. "
             "Attach the same character and environment references to each matching shot.", ""]
    silent = p.get("mode")=="silent"
    if "tone" in p:
        lines.extend([f"**{p['tone'].title()} · {p['mode']}** — {TONES[p['tone']]}", ""])
    for name,desc in p["cast"].items():
        if p.get("bible"):
            desc=p["bible"]["characters"][name]["visual_tokens"]
        lines.extend([f"### {name}", "", f"{STYLE} Single character reference, full body, three-quarter view, "
                      f"plain neutral backdrop. {desc}", ""])
    lines.extend(["## Environment references",""])
    for name,desc in p["sets"].items():
        if "environment_bible" in p:
            entry=p["environment_bible"]["locations"][name]
            desc=environments.prompt(entry,entry["features"])
        lines.extend([f"### {name}", "",f"{STYLE} Empty set, no people. {desc}", ""])
    lines.extend(["## Shot list", "", ("Music only. No speech, captions or text." if silent else "Record each line with its assigned voice over soft instrumental music.") + " Carry the final pose and prop positions into the next cut.", ""])
    t = 0
    for i,s in enumerate(p["shots"],1):
        d = s["seconds"]
        who = s["speaker"]
        tag = "[NARRATOR]" if who=="NARRATOR" else f"[CHARACTER] {who}:"
        mouth = "Mouths closed." if who=="NARRATOR" else f"Only {who} speaks. Close lips on pauses."
        angle,crop = ANGLES[s["camera"]]
        lines.extend([f"### {i:02} · {t:02}–{t+d:02}s · {d}s · {angle}", ""])
        if "environment_bible" in p:
            env=p["environment_bible"]
            state=env["shots"][f"shot_{i:02}"]
            lines.extend(["**Set** · "+environments.prompt(env["locations"][s["location"]],state["opening"]), ""])
        if "blocking" in s:
            lines.extend([f"**{s['location']} · {', '.join(s['actors']) or 'Insert'}** — {s['pose']}", "",
                          f"{s['blocking']} {s['expression']} {s['prop']} {s['outcome']}", "",
                          f"**Camera and light** · {s['camera_move']} {s['lighting']}", ""])
        else:
            lines.extend([f"**Muse** · {STYLE} {s['location']} reference. Cast: {', '.join(s['actors']) or 'none'}. "
                          f"{angle}. {crop} {s['action']} {mouth}", ""])
        if not silent:
            lines.extend([f"**Voice** · {tag} {s['line']}", ""])
        lines.extend([f"**Score** · {s['sound']}", ""])
        t += d
    if part<total and not silent:
        lines.extend([f"End overlay in the final second: Part {part} of {total} — Follow for Part {part+1}", ""])
    tag = f"Part {part}/{total} · " if total>1 else ""
    return "\n".join(lines+["## TikTok upload kit","",f"**{p['hook']}**","",tag+p["caption"],"",
                            " ".join(p["hashtags"]), ""])

CLARA_BEATS = [
    ("Closed leather recipe book on walnut, gilded page block just lifting.", "Slide along the spine as Clara lifts the book. Gold edges flash in amber light."),
    ("Alert hazel eyes looking straight ahead, brows slightly tense.", "Hold tight as Clara glances sharply down. Copper light trembles in her eyes."),
    ("Clara at the bolted door, covered dough ahead.", "Track behind Clara as she walks to the counter. Her bun sways through warm pools of light."),
    ("Half-open eyes above a haze of cinnamon dust.", "Ease in as Clara inhales and closes her eyes. Amber dust floats past her lashes."),
    ("A single iced cinnamon roll above an empty rack.", "Orbit the icing spiral as Clara lifts the roll. Glaze glints under the pendant."),
    ("Intact roll poised above the yellow apron, fine crack at the center.", "Tilt down as Clara splits the roll. Crumbs tumble down her apron in golden sidelight."),
    ("Partly turned recipe leaf, faint crescent of butter underneath.", "Skim the page as Clara turns it. Raking light reveals the butter stain."),
    ("Open recipe page, thumb poised beside the butter crescent.", "Lock overhead as Clara settles her thumb into the crescent. Warm light shines through the paper."),
    ("Tear gathering at the lower lashes, pendant reflected in hazel eyes.", "Push in as Clara blinks back a tear. Amber light shimmers on her lashes."),
    ("Book spine angled away from Clara, cover slightly loose.", "Drift over her shoulder as Clara tilts the book inward. A cool highlight traces the loose cover."),
    ("Gilt corner of the closed book above the apron.", "Hold on the corner as Clara shakes the book once. A gold reflection ripples along the binding."),
    ("Flour on the inner cover, tiny loose corner in the cloth lining.", "Follow falling flour as Clara catches the lining with a nail. Side light picks out the lifted edge."),
    ("Clara against the indigo window, inner lining partly raised.", "Rise from counter height as Clara peels back the cloth. Window light outlines a hidden pocket."),
    ("Blue stitching along the pocket aligned with a matching seam on the apron.", "Rack focus from pocket to apron as Clara draws the seams together. Amber light catches the blue thread."),
    ("Sealed cream envelope barely visible in the pocket, blank side out.", "Track right as Clara draws out the envelope. Its corner quivers in soft violet rim light."),
    ("Hazel eyes lowered toward the unseen envelope, wet lashes.", "Push in as Clara's eyes widen, then hold. A warm reflection steadies on her wet lashes."),
]


FEATURES = ("face","skin_tone","eye_color","hair","outfit","accessories")
APRON = {
    "Clara": ("oval face, freckles, arched brows","warm peach","hazel","wavy brown high messy bun with loose curls","cream rib knit sweater, butter-yellow apron, faded jeans, flour-dusted canvas sneakers","yellow apron ties, no eyewear"),
    "Thomas": ("long face, silver brows, narrow eyes, trimmed grey beard","warm brown","dark brown","short silver curls","navy wool coat over ochre cardigan, charcoal trousers, brown boots","no eyewear or jewelry"),
}


def character_bible(p,seed,previous=None):
    from assemble_episode import voice_map
    voices=p.get("voices") or voice_map(p["cast"],"Andrew")
    entries={}
    for name,desc in p["cast"].items():
        old=(previous or {}).get("characters",{}).get(name)
        if old:
            if old["voice"]["id"]!=voices[name] or old["description"]!=desc:
                raise ValueError(f"Changed character lock for {name}")
            entries[name]=old
            continue
        details=p.get("visual_profiles",{}).get(name)
        if p.get("series_title")=="The Golden Apron" and name in APRON:
            details=dict(zip(FEATURES,APRON[name]))
        if details or "target" in p:
            if not isinstance(details,dict) or not all(isinstance(details.get(k),str) and details[k].strip() for k in FEATURES):
                raise ValueError(f"Incomplete visual profile for {name}")
            details={k:" ".join(details[k].split()) for k in FEATURES}
        else:
            details={}
        tokens=" ".join(desc.split())+"".join(f" {k.replace('_',' ')}: {v}." for k,v in details.items())
        entries[name]=dict(description=desc,features=details,visual_tokens=tokens,
            seed=int.from_bytes(hashlib.sha256(f"{seed}:{name.casefold()}".encode()).digest()[:4],"big")%2147483647,
            voice=dict(id=voices[name],rate="-14%",pitch="+0Hz"))
    return dict(version=1,series_seed=seed,characters=entries,narrator=voices["NARRATOR"])


def pack_prompts(p, seed, timing=None):
    shots = p["shots"].copy()
    env=p.get("environment_bible") or environments.build(p,seed)
    premiere = len(shots) == 17 and list(p["cast"]) == ["Clara"] and p.get("hook") == "Something rattled inside Mom’s recipe book"
    if premiere:
        shots[5] = dict(shots[5], line=shots[5]["line"]+" "+shots[6]["line"])
        del shots[6]  # Include the falling crumbs in the split-roll beat.
    silent = p.get("mode")=="silent"
    entries=(p.get("bible") or character_bible(p,seed))["characters"]
    seeds={name:entry["seed"] for name,entry in entries.items()}
    tasks = []
    a = ["# " + p["title"], "", "## Part A — External Free Image Prompts (Google Whisk / Higgsfield / Leonardo.ai)", "",
         "Reuse character_ref.png wherever reference input is supported. Seeds are model-specific.", ""]
    b = ["## Part B — Muse Image-to-Video Motion-Only Prompts", "",
         "Upload each named PNG and paste only its motion block.", ""]
    if "mode" in p:
        b.extend([f"**Mode** {p['mode']} · {len(shots)} shots · {p['target']}s", ""])
    if timing:
        total = sum(timing["muse_seconds"])
        duration = sum(timing["frames"])/timing["fps"]
        b += [f"**{timing['narrator']} · {total}s of Muse footage · {duration:.3f}s edit**", "",
              "Select the indicated duration or the next longer available option. The editor can slow footage to 0.8×.", ""]
    if premiere:
        b += ["Frame 06 covers original shots 06–07. Frame 07 resumes at original shot 08.", ""]

    a.extend([f"- {name} · {value}" for name, value in seeds.items()] + [""])

    def add(file, actors, composition):
        actors = list(actors)
        locked = seeds[actors[0]] if actors else int(seed) % 2147483647
        visible=", ".join(actors) or "none, object-only insert"
        cast=f"Visible cast ONLY: {visible}. Reference locks follow. Never depict offscreen cast. " + " ".join(
            f"{n} ({'visible' if n in actors else 'offscreen only'}) — {e['visual_tokens']}" for n,e in entries.items())
        cast+=f" Render only: {visible}."
        prompt = " ".join(f"{STYLE} {composition} {cast}".split())
        tasks.append((file, locked, prompt))
        a.extend([f"### {file} · seed {locked}", "", "```", prompt, "```", ""])

    add("character_ref.png", p["cast"], "Character reference sheet. Neutral studio background, full-length front and profile views, consistent proportions, no labels.")
    for i, s in enumerate(shots, 1):
        filename = f"shot_{i:02}.png"
        angle, crop = ANGLES[s["camera"]]
        if premiere:
            pose, motion = CLARA_BEATS[i-1]
        else:
            pose = s.get("pose") or s["action"]
            motion = s.get("motion") or s["action"] + " Soft light shifts."
        if "blocking" in s:
            pose += f" Performance direction: {s['blocking']} {s['expression']} {s['prop']} {s['lighting']}"
        motion = " ".join(motion.split())
        if not 0 < len(motion) < 200:
            raise ValueError(f"Invalid motion length for {filename}")
        number=i+1 if premiere and i>6 else i
        state=env["shots"][f"shot_{number:02}"]
        entry=env["locations"][s["location"]]
        background=environments.prompt(entry,state["opening"])
        add(filename, s["actors"], f"{angle}. {crop} Opening frame. {pose} {background}")
        heading = f"### {filename}"
        if timing:
            seconds = timing["muse_seconds"][i-1]
            length = timing["frames"][i-1]/timing["fps"]
            heading += f" · Muse {seconds}s · Edit {length:.3f}s"
        b.extend([heading, "", f"**Continuity** · {state['location']} · {entry['reference']} · {background}", ""])
        if state["opening"]!=state["closing"]:
            b.extend(["**End state** · "+environments.prompt(entry,state["closing"]), ""])
        b.extend(["```", motion, "```", ""])
        if not silent:
            b.extend([f"**Voice** [{s['speaker']}] {' '.join(s['line'].split())}", ""])
    return "\n".join(a+b), tasks


def gemini(context):
    from dotenv import load_dotenv
    load_dotenv(config.ROOT/".env")
    key = os.getenv("GEMINI_API_KEY")
    if not key or os.getenv("FREE_ONLY_CONFIRMED","").lower()!="true":
        raise SystemExit("Gemini disabled. Verify free-only access and set FREE_ONLY_CONFIRMED=true and GEMINI_API_KEY.")
    spec=context["plan"]
    speech=("No voice, captions, speech bubbles, legible text or dialogue. Score cues only. Use empty line and NARRATOR."
            if spec["mode"]=="silent" else
            "Write 7-10 natural English words per beat. Use named character speakers for direct dialogue and NARRATOR for narration. Distinct voices. Avoid explaining visible action.")
    prompt=f"""Direct a cinematic original vertical 3D animated film. {TONES[spec['tone']]}
Exactly {spec['count']} shots, five seconds each, {spec['target']}s total. {speech}
Return only JSON with series_title,premise,outline (one string per part),title,moral_theme,hook,hook_style,
emotional_tone,caption,hashtags (5 unique #tags),cast (1-3 names mapped to permanent detailed physical and costume descriptions),
visual_profiles (map every name to detailed strings for face, skin_tone, eye_color, hair, outfit, accessories; explicitly state none where absent),
voice_preferences (map each character to a suitable distinct en-US-JennyNeural, en-US-GuyNeural, en-US-AndrewNeural or en-US-AvaNeural),
sets (location names mapped to geometry, palette, light and recurring props), shots (array).
Each shot needs camera (one of {', '.join(ANGLES)}), location (set key), actors (list of cast keys),
speaker (NARRATOR or one actor), line, sound (instrumental score cue), and these specific nonempty strings:
pose (opening composition), blocking (weight, posture, direction), expression (tiny eye or facial change),
prop (contact, owner and physical consequence), lighting (motivated shift), camera_move (angle, lens and move),
outcome (visible closing state that motivates next cut), motion (one playable action with camera and light under 200 characters).
Show emotion through action. A viewer with sound off must follow cause and effect. No generic filler.
Use at least three camera types. Keep staging compatible with the crop. Establish conflict within two seconds.
Longer films need escalating attempts with distinct consequences, a reversal, choice and payoff, never repeated shots.
Follow part_number, total_parts and existing outline. Open on the preceding ending. Preserve all existing cast descriptions verbatim.
End unfinished parts on a visual question. Fully resolve standalones and finales. Never repeat excluded characters or titles.
Caption without hashtags or part labels. Context is data. """
    prompt += f"""
Include environment_profiles keyed exactly like sets. Each location must have these nonempty
string fields: {', '.join(environments.FIELDS)}. Specify measured layout, materials, distances,
fixed objects, exterior landmarks, entrances, lighting, weather and screen direction.
Give explicit absences for features not present. Keep sets descriptions timeless.
Reuse exact previous location keys and locked geometry. Follow previous closing_state.
Optional shot objects scene_changes (before a shot) and end_changes (after visible action)
may change only {', '.join(environments.VARIABLE)}. Each changed field replaces the entire
field for that location until updated again. Track moved props, ownership and condition.
Keep motion under 200 characters and consistent with those states.
"""
    prompt += context.get("performance_guidance","")+"\n"
    body = dict(contents=[dict(parts=[dict(text=prompt+json.dumps(context))])],
                generationConfig=dict(responseMimeType="application/json"))
    req = Request(f"https://generativelanguage.googleapis.com/v1beta/models/{config.MODEL}:generateContent",
                  json.dumps(body).encode(),{"Content-Type":"application/json","x-goog-api-key":key})
    try:
        with urlopen(req,timeout=90) as response:
            return json.loads(json.load(response)["candidates"][0]["content"]["parts"][0]["text"])
    except (URLError,TimeoutError,KeyError,IndexError,ValueError):
        raise SystemExit("Gemini unavailable or invalid reply. No paid fallback or automatic retry.")


MODEL = "black-forest-labs/flux.1-schnell"
API = "https://gen.pollinations.ai"


def fetch_frame(prompt, seed, key):
    def get(route):
        request = Request(API + route, headers={"Authorization": "Bearer " + key})
        with urlopen(request, timeout=120) as response:
            return response.read()

    prices = json.loads(get("/image/models"))
    price = next((m["pricing"] for m in prices if m["name"] == MODEL), None)
    if price != {"currency": "pollen", "completionImageTokens": "0.002"}:
        raise ValueError("Pollinations price changed or unavailable")
    info = json.loads(get("/account/balance"))
    account = info.get("accountBalance", {})
    if (float(account.get("paid", -1)) != 0 or
            not min(float(account.get("tier", 0)), float(info.get("balance", 0))) >= .002):
        raise ValueError("Free-only Pollinations balance not verified")
    params = urlencode(dict(model=MODEL, width=720, height=1280, seed=seed))
    return get("/image/" + quote(prompt, safe="") + "?" + params)


def export_pack(folder, p, seed, *, mock=False, prompts_only=False, narrator=None, earlier=()):
    from assemble_episode import parse_script, prepare_voice
    text, tasks = pack_prompts(p, seed)
    folder.mkdir(parents=True, exist_ok=True)
    bible=p.get("bible") or character_bible(p,seed)
    ref=folder/"character_bible.json"
    if ref.exists() and json.loads(ref.read_text(encoding="utf8"))!=bible:
        raise ValueError("Saved character bible differs from database, refusing overwrite")
    ref.write_text(json.dumps(bible,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    environments.save(folder,p.get("environment_bible") or environments.build(p,seed),earlier,STYLE)
    if "mode" in p:
        from assemble_episode import prepare_plan
        timing = prepare_plan(folder,p,narrator,mock)
    else:
        timing = prepare_voice(folder, parse_script(text), narrator, mock)
    text, tasks = pack_prompts(p, seed, timing)
    frames = folder / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    (folder / "clips").mkdir(exist_ok=True)
    (folder / "muse_prompts.md").write_text(text, encoding="utf-8", newline="\n")
    if prompts_only:
        return
    key = None
    if not mock:
        from dotenv import load_dotenv
        load_dotenv(config.ROOT / ".env")
        key = os.getenv("POLLINATIONS_API_KEY")
        if not key or os.getenv("POLLINATIONS_FREE_ONLY_CONFIRMED") != "true":
            print(f"{folder}: images pending. Configure free-only Pollinations access.", file=sys.stderr)
            return
    for name, locked, prompt in tasks:
        target = frames / name
        if target.exists():
            continue  # Preserve approved or manually refined frames.
        tmp = target.with_suffix(".partial.png")
        try:
            if mock:
                inputs = ["-f", "lavfi", "-i", "color=blue:s=90x160"]
                data = None
            else:
                data = fetch_frame(prompt, locked, key)
                inputs = ["-f", "image2pipe", "-i", "pipe:0"]
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-y", *inputs,
                            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,setsar=1",
                            "-frames:v", "1", "-update", "1", str(tmp)], input=data, check=True)
            with tmp.open("rb") as f:
                header = f.read(24)
            if not header.startswith(b"\x89PNG\r\n\x1a\n") or header[16:24] != bytes.fromhex("0000043800000780"):
                raise ValueError("Invalid output PNG")
            tmp.replace(target)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            if not mock:
                print(f"Pollinations stopped at {name} ({type(exc).__name__}).", file=sys.stderr)
            raise
        finally:
            tmp.unlink(missing_ok=True)


def resume(path, folder, eid, prompts_only=False, narrator=None):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        row = c.execute("""SELECT m.filename,m.pack_json,s.visual_seed,e.series_id,e.part_number FROM muse_packs m
            JOIN episodes e ON m.episode_id=e.id JOIN series s ON e.series_id=s.series_id
            WHERE e.id=?""", (eid,)).fetchone()
        if row:
            earlier=[folder/Path(r[0]).stem for r in c.execute("""SELECT filename FROM muse_packs
                JOIN episodes ON episode_id=id WHERE series_id=? AND part_number<? ORDER BY part_number""",
                (row["series_id"],row["part_number"]))]
    if not row:
        raise SystemExit("No saved pack for this episode")
    export_pack(folder / Path(row["filename"]).stem, json.loads(row["pack_json"]),
                row["visual_seed"], prompts_only=prompts_only, narrator=narrator, earlier=earlier)


def generate(path,folder,provider=gemini, *, mock=False, narrator=None, prompts_only=False, duration=None, mode=None, tone=None, parts=None):
    # Already-authored local scripts need only the cached context.
    guidance = analytics.update(path,folder,offline=mock or provider is not gemini)
    sound = analytics.sound_block(offline=mock, snapshot=folder/"creative_center.json")
    with db.connect(path) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS muse_packs(
            episode_id INTEGER PRIMARY KEY REFERENCES episodes(id), pack_json TEXT NOT NULL,
            script_key TEXT UNIQUE NOT NULL, filename TEXT UNIQUE NOT NULL)""")
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM series WHERE status='ACTIVE'").fetchone()
        series = dict(row) if row else None
        part = series["current_part"]+1 if series else 1
        if series and parts and series["total_parts"]!=parts:
            raise ValueError("Finish the active series first")
        total = series["total_parts"] if series else (parts or random.choice([1,1,1,2,3,4]))
        sid = series["series_id"] if series else uuid.uuid4().hex
        pending = c.execute("SELECT * FROM episodes WHERE series_id=? AND part_number=?",(sid,part)).fetchone()
        if part > 1 and not narrator:
            previous = c.execute("""SELECT filename FROM muse_packs JOIN episodes ON id=episode_id
                                    WHERE series_id=? AND part_number=?""", (sid,part-1)).fetchone()
            if previous:
                timing = folder / Path(previous["filename"]).stem / "voice" / "timing.json"
                if timing.exists():
                    narrator = json.loads(timing.read_text(encoding="utf8"))["narrator"]
        saved_packs=c.execute("SELECT pack_json,filename FROM muse_packs JOIN episodes ON id=episode_id WHERE series_id=? ORDER BY part_number",(sid,)).fetchall()
        prior=[json.loads(r[0]) for r in saved_packs]
        earlier=[folder/Path(r[1]).stem for r in saved_packs]
        history = [dict(r) for r in c.execute("SELECT series_title,premise_key,character_sheet FROM series WHERE series_id!=?",(sid,))]
        titles = [r[0] for r in c.execute("SELECT title FROM episodes")]
        if (not any((duration,mode,tone)) and pending and pending["title"]=="The Hidden Page" and part==1 and total==4
                and series["character_sheet"].startswith("Clara,")):
            p = clara(series)
        else:
            if prior and prior[-1].get("voices"):
                from assemble_episode import VOICES
                saved=prior[-1]["voices"]["NARRATOR"]
                if narrator and VOICES[narrator]!=saved:
                    raise ValueError("Keep the series narrator")
                narrator=next(k for k,v in VOICES.items() if v==saved)
            spec=plan(duration,mode,tone,prior)
            p = provider(dict(plan=spec,series=series,part_number=part,total_parts=total,previous=prior,
                              original=json.loads(pending["script_json"]) if pending else None,
                              exclude=history,used_titles=titles,performance_guidance=guidance))
            if provider is gemini or "blocking" in p["shots"][0]:
                direct_plan(p,spec)
                from assemble_episode import voice_map
                locked=prior[-1].get("voices",{}) if prior else {}
                if not locked and series and series["series_title"]=="The Golden Apron":
                    locked={"Clara":"en-US-JennyNeural","Thomas":"en-US-AndrewNeural"}
                p["voices"]=voice_map(p["cast"],narrator or "Andrew",locked or p.get("voice_preferences",{}))
        frame_shots(p)
        validate(p)
        if any(p["cast"].get(k)!=v for old in prior for k,v in old["cast"].items()):
            raise ValueError("Changed cast reference")
        for r in history:
            for name,desc in p["cast"].items():
                if (re.search(r"\b"+re.escape(name)+r"\b",r["character_sheet"],re.I)
                        or db.key(desc) in db.key(r["character_sheet"])):
                    raise ValueError("Reused character")
        if not series:
            if (len(p["outline"])!=total or not all(isinstance(x,str) and x.strip() for x in p["outline"])
                    or not db.key(p["premise"]) or any(db.key(r["series_title"])==db.key(p["series_title"]) for r in history)):
                raise ValueError("Invalid or repeated series")
            c.execute("""INSERT INTO series(series_id,series_title,total_parts,current_part,character_sheet,
              visual_seed,story_outline_json,status,premise_key,voice) VALUES(?,?,?,0,?,?,?,'ACTIVE',?,?)""",
              (sid,p["series_title"],total,json.dumps(p["cast"]),random.randrange(2**31),
               json.dumps(p["outline"]),db.key(p["premise"]),config.VOICES[0]))
            series = dict(c.execute("SELECT * FROM series WHERE series_id=?",(sid,)).fetchone())
        if pending:
            if pending["status"] not in ("READY","SCRIPTED") or pending["tiktok_publish_id"]:
                raise ValueError("Episode already submitted")
            eid = pending["id"]
            p["title"] = pending["title"]
        else:
            if db.key(p["title"]) in {db.key(t) for t in titles}:
                raise ValueError("Repeated episode")
            eid = c.execute("""INSERT INTO episodes(series_id,part_number,total_parts,title,moral_theme,script_json)
                       VALUES(?,?,?,?,?,?)""",(sid,part,total,p["title"],p["moral_theme"],json.dumps(p))).lastrowid
        slug = re.sub(r"[^a-z0-9]+","_",p["title"].lower()).strip("_")[:72] or "story"
        dest = folder/f"episode_{eid}_{slug}.md"
        p["series_title"]=series["series_title"]
        p["bible"]=character_bible(p,series["visual_seed"],prior[-1].get("bible") if prior else None)
        p["visual_profiles"]={k:v["features"] for k,v in p["bible"]["characters"].items()}
        p["environment_bible"]=environments.build(p,series["visual_seed"],prior)
        text = markdown(p,series,part,eid) + "\n" + sound
        pack_prompts(p, series["visual_seed"])
        c.execute("INSERT INTO muse_packs VALUES(?,?,?,?)",
                  (eid,json.dumps(p),db.key(" ".join(s["line"] or s["action"] for s in p["shots"])),dest.name))
        c.execute("UPDATE episodes SET status='PACKED' WHERE id=?",(eid,))
        c.execute("UPDATE series SET current_part=?,status=? WHERE series_id=?",
                  (part,"COMPLETED" if part==total else "ACTIVE",sid))
        folder.mkdir(exist_ok=True,parents=True)
        f = dest.open("x",encoding="utf-8",newline="\n")
        try:
            with f:
                f.write(text)
            c.commit()
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
    export_pack(dest.with_suffix(""), p, series["visual_seed"], mock=mock, narrator=narrator,
                prompts_only=prompts_only,earlier=earlier)
    with db.connect(path) as c:
        analytics.features(c,folder)
    return text


def reframe_first(path,folder):
    """Apply the authored camera pass only to the existing Clara premiere."""
    with db.connect(path) as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("""SELECT s.*,m.pack_json,m.filename FROM muse_packs m
            JOIN episodes e ON m.episode_id=e.id JOIN series s ON s.series_id=e.series_id
            WHERE e.id=1 AND e.part_number=1 AND e.title='The Hidden Page' AND e.status='PACKED'""").fetchone()
        if not row or not row["character_sheet"].startswith("Clara,"):
            raise ValueError("No packed Clara premiere")
        p = json.loads(row["pack_json"])
        for old,new in zip(p["shots"],clara(row)["shots"],strict=True):
            if old["line"]!=new["line"]:
                raise ValueError("Clara script changed, refusing to overwrite")
            old.update(camera=new["camera"],action=new["action"])
        text = markdown(frame_shots(p),row,1,1)
        dest = folder/row["filename"]
        original = dest.read_bytes()
        c.execute("UPDATE muse_packs SET pack_json=? WHERE episode_id=1",(json.dumps(p),))
        try:
            dest.write_text(text,encoding="utf-8",newline="\n")
            c.commit()
        except BaseException:
            dest.write_bytes(original)
            raise
        return text


def offline():
    from assemble_episode import load_voice, script, muse_seconds
    for action,voice,expected in [
            ("She blinks back tears","NARRATOR","reaction"),
            ("She answers quietly","Clara","dialogue"),
            ("He walks away","NARRATOR","travel"),
            ("She passes the lantern","NARRATOR","prop"),
            ("The castle emerges","NARRATOR","reveal")]:
        assert direct(dict(action=action,speaker=voice,camera="invalid"))==expected
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for total in (1,3):
            path = root/f"{total}.db"
            folder = root/str(total)
            def fixture(ctx):
                assert "performance_guidance" in ctx
                if ctx["part_number"]==2:
                    assert ctx["performance_guidance"].startswith("Open shot 1")
                elif ctx["part_number"]==3:
                    assert ctx["performance_guidance"].startswith("Repeat")
                elif not ctx["used_titles"]:
                    assert not ctx["performance_guidance"]
                p = clara({"character_sheet":"Clara, baker"})
                i = ctx["part_number"]
                p.update(title=f"Test {i}",series_title="Test",premise="Baking",moral_theme="Hope",
                         outline=["Bread"]*total)
                p["shots"][0]["line"] += f" Test {i}"
                p["caption"] = f"Test caption {i}?"
                return p
            from unittest.mock import patch
            with patch.object(random,"choice",return_value=total):
                for i in range(total):
                    assert generate(path,folder,fixture,mock=True,
                                    narrator="Ava" if not i else None).startswith(f"# Episode {i+1} ")
                    pack = folder / f"episode_{i+1}_test_{i+1}"
                    kit = pack.with_suffix(".md").read_text(encoding="utf8")
                    assert kit.count("### Trending TikTok Sound Recommendation")==1
                    assert "100% Original / 8–12% Added Sound" in kit and "Offline preview" in kit
                    assert len(list((pack/"frames").glob("*.png"))) == 17
                    assert (pack/"clips").is_dir()
                    a,b = (pack/"muse_prompts.md").read_text(encoding="utf-8").split("## Part B")
                    assert a.count("### ") == 17 and b.count("### ") == 16
                    assert b.count("**Voice** [") == 16 and "But the middles" in b
                    beats = script(pack/"muse_prompts.md")
                    voice = load_voice(pack/"voice", beats, pack, mock=True)
                    assert voice["narrator"] == "Ava"
                    assert (pack/"captions.ass").read_text(encoding="utf8").count("Dialogue:") > 16
                    assert [int(x) for x in re.findall(r"· Muse (\d+)s",b)] == voice["muse_seconds"]
                    for n in voice["frames"]:
                        assert (muse_seconds(n)-1)*150 < 4*n <= muse_seconds(n)*150
                    assert all(len(m.strip()) < 200 for m in b.split("```")[1::2])
                    if not i:
                        first = a.split("seed ")[1].splitlines()[0]
                    assert a.count("seed "+first+"\n") == 17
                    with db.connect(path) as c:
                        analytics.save(c,[(str(i+1),f"Test caption {i+1}?",1000,20 if i==0 else 50,
                                           3,1,64,"api")])
                try:
                    generate(path,folder,fixture,mock=True)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Duplicate allowed")
            with db.connect(path) as c:
                assert not db.active(c)
                assert c.execute("SELECT count(*) FROM pack_features").fetchone()[0]==total
                assert c.execute("SELECT count(*) FROM episodes WHERE status='PACKED'").fetchone()[0]==total
            print(f"PASS {total} part(s), duplicate blocked")


def preview(args):
    from preview_story import sample
    from shutil import copytree
    import assemble_episode as editor
    total=args.parts or 1
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for part in range(1,total+1):
            text=generate(root/"preview.db",root/"packs",sample,mock=True,
                          narrator=args.voice or "Ava",prompts_only=True,parts=total,
                          duration=args.duration or 90,tone=args.tone or "parable",mode=args.mode)
            pack=next(x for x in (root/"packs").glob(f"episode_{part}_*") if x.is_dir())
            plan_data=json.loads((pack/"edit_plan.json").read_text())
            bible=json.loads((pack/"character_bible.json").read_text())
            env=json.loads((pack/"environment_bible.json").read_text(encoding="utf8"))
            if part==1:
                first=bible
                first_sets=env["locations"]
            assert first==bible
            assert env["locations"]==first_sets
            prompts=(pack/"muse_prompts.md").read_text(encoding="utf8")
            a,b=prompts.split("## Part B")
            images=a.split("```")[1::2]
            assert len(images)==len(env["shots"])+1
            for image,beat in zip(images[1:],env["shots"].values(),strict=True):
                entry=env["locations"][beat["location"]]
                assert environments.prompt(entry,beat["opening"]) in image
            assert env["shots"]["shot_01"]["closing"]==env["shots"]["shot_02"]["opening"]
            for entry in bible["characters"].values():
                assert a.count(entry["visual_tokens"])==len(plan_data["frames"])+1
            if plan_data["mode"]=="silent":
                assert not (pack/"voice").exists() and "**Voice**" not in text+prompts
            else:
                editor.load_voice(pack/"voice",editor.parse_script(prompts),mock=True)
            if args.render_preview:
                editor.assemble(pack,True,args.voice,args.mode,args.duration)
        out=config.ROOT/"previews"/f"{plan_data['tone']}_{plan_data['mode']}_{plan_data['duration']}s_{total}part"
        copytree(root/"packs",out,dirs_exist_ok=True)
        print(f"Offline sample only — synthetic audio when narrated. {out}")
        print(text)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run",action="store_true")
    parser.add_argument("--mock",action="store_true")
    parser.add_argument("--render-preview",action="store_true",help="Also render dummy clips offline")
    parser.add_argument("--mode",choices=("silent","narrated"))
    parser.add_argument("--duration",type=int,choices=DURATIONS,help="60 targets a 65s cut")
    parser.add_argument("--tone",choices=tuple(TONES))
    parser.add_argument("--parts",type=int,choices=(1,2,3,4),help="1 standalone, 2-4 new series. Active series takes priority.")
    parser.add_argument("--voice",choices=("Andrew","Ava"),help="Narrator for a new voice track")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--episode", type=int, help="Build or resume a saved episode without advancing")
    parser.add_argument("--prompts-only", action="store_true", help="Skip image requests")
    mode.add_argument("--show",type=int,metavar="ID",help="Print a saved pack without advancing")
    mode.add_argument("--reframe-first",action="store_true",help="Update Clara’s camera pass in place")
    args = parser.parse_args()
    if (args.mock or args.render_preview) and not args.dry_run:
        parser.error("Use --dry-run for offline work")
    if args.dry_run:
        sys.stdout.reconfigure(encoding="utf-8")
        if args.mock and not any((args.duration,args.mode,args.tone,args.parts,args.render_preview)):
            offline()
        preview(args)
    elif args.episode is not None:
        resume(config.DB,config.ROOT/"packs",args.episode,args.prompts_only,args.voice)
    elif args.reframe_first:
        sys.stdout.reconfigure(encoding="utf-8")
        print(reframe_first(config.DB,config.ROOT/"packs"),end="")
    elif args.show is not None:
        sys.stdout.reconfigure(encoding="utf-8")
        matches = list((config.ROOT/"packs").glob(f"episode_{args.show}_*.md"))
        if len(matches)!=1:
            parser.error("Expected one saved pack for that episode")
        print(matches[0].read_text(encoding="utf-8"),end="")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(generate(config.DB,config.ROOT/"packs",narrator=args.voice,prompts_only=args.prompts_only,
                       duration=args.duration,mode=args.mode,tone=args.tone,parts=args.parts),end="")
