"""Series location locks, per-shot state and optional local reference plates."""
import hashlib
import json
import shutil
from pathlib import Path

FIELDS = ("architecture", "dimensions", "geography", "entrances", "windows",
          "furniture", "materials", "palette", "background", "camera_axis",
          "light_direction", "time_of_day", "weather", "props")
VARIABLE = ("time_of_day", "weather", "light_direction", "props")


def clean(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty environment detail")
    return " ".join(value.split())


def build(pack, seed, prior=()):
    locations, state, legacy = {}, {}, {}
    for old in prior:
        legacy.update(old["sets"])
        saved = old.get("environment_bible")
        if saved:
            if saved["series_seed"] != seed:
                raise ValueError("Environment belongs to another series")
            locations.update(saved["locations"])
            state.update({k: dict(v) for k,v in saved["closing_state"].items()})
    profiles = pack.get("environment_profiles", {})
    for name, desc in pack["sets"].items():
        if name not in locations:
            key = clean(name).casefold()
            if any(clean(other).casefold()==key for other in locations):
                raise ValueError(f"Reuse the exact location name: {name}")
            digest = hashlib.sha256(f"{seed}:set:{key}".encode()).hexdigest()
            profile = profiles.get(name)
            if profile is None and "target" not in pack:
                details = {}  # Older saved packs only contain a prose set description.
            else:
                if not isinstance(profile,dict) or set(FIELDS)-profile.keys():
                    raise ValueError(f"Incomplete environment profile for {name}")
                details = {k:clean(profile[k]) for k in FIELDS}
            description = clean(legacy.get(name,desc))
            tokens = description + "".join(
                f" {k.replace('_',' ')}: {v}." for k,v in details.items() if k not in VARIABLE)
            locations[name] = dict(description=description, features=details, visual_tokens=tokens,
                                   seed=int(digest[:8],16)%2147483647,
                                   reference=f"environments/set_{digest[:16]}.png")
            state[name] = {k:details[k] for k in VARIABLE if k in details}
        # The model cannot silently replace an established set on a sequel.
        pack["sets"][name] = locations[name]["description"]
    shots = {}
    for i,shot in enumerate(pack["shots"],1):
        name = shot["location"]
        for field in ("scene_changes","end_changes"):
            changes = shot.get(field,{})
            if not isinstance(changes,dict) or changes.keys()-set(VARIABLE):
                raise ValueError(f"Invalid {field} on shot {i}")
            state[name].update({k:clean(v) for k,v in changes.items()})
            if field == "scene_changes":
                opening = state[name].copy()
        shots[f"shot_{i:02}"] = dict(location=name,opening=opening,closing=state[name].copy())
    pack["environment_profiles"] = {k:locations[k]["features"] for k in pack["sets"]}
    return dict(version=1,series_seed=seed,locations=locations,shots=shots,closing_state=state)


def prompt(entry, state):
    return entry["visual_tokens"] + "".join(
        f" {k.replace('_',' ')}: {state[k]}." for k in VARIABLE if k in state)


def save(folder, bible, earlier, style):
    path = folder/"environment_bible.json"
    if path.exists() and json.loads(path.read_text(encoding="utf8")) != bible:
        raise ValueError("Saved environment bible differs from database, refusing overwrite")
    path.write_text(json.dumps(bible,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    (folder/"environments").mkdir(exist_ok=True)
    lines = ["# Location reference plates", "", "Save approved empty-set PNGs at the paths below.", ""]
    for name,entry in bible["locations"].items():
        ref = Path(entry["reference"])
        if ref.parent != Path("environments") or ref.suffix != ".png":
            raise ValueError("Invalid reference path")
        for previous in reversed(earlier):
            if (folder/ref).exists():
                break
            if (previous/ref).is_file():
                shutil.copyfile(previous/ref,folder/ref)
        lines.extend([f"## {name} · seed {entry['seed']} · {ref.as_posix()}", "",
                      f"{style} Empty set, no people. {prompt(entry,entry['features'])}", ""])
    (folder/"environment_prompts.md").write_text("\n".join(lines),encoding="utf8")
