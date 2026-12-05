"""Real Archipelago fill over budget-mode seeds.

Every other Python suite runs against apstub.py, which has no fill, so a rule
that leaves an item nowhere legal to go passes them all. This one runs the
real generator. It is the regression test for Sterlia's Bamboo Shoot report
(2026-11-30): with plant_power_logic and shuffle_zombies both on, about one
seed in five failed fill because the strong plants, kept out of early regions,
lost every late place to the rest of progression. rules.place_strong_plants is
the fix.

Needs an Archipelago install (the AppImage's extracted opt/Archipelago, with
its ArchipelagoGenerate). Set PVZ2_AP_DIR to it, or leave it at the default
below; with none found the suite is skipped with a warning, the way run.py
skips the JS suites without Node.

The world is packed straight from this checkout into a temporary data folder
(XDG_DATA_HOME), so neither build/ nor the installed apworld is touched.
"""
import glob, os, subprocess, sys, tempfile, zipfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SEEDS = range(1, 25)
JOBS = max(1, min(8, (os.cpu_count() or 2) - 2))

# Sterlia's options (PVZ2/Error/SterliaGARDEN.yaml), only what differs from a
# bare yaml spelled out. On the pre-fix world (v0.5, lawn-dps strong list) 11
# of seeds 1-60 failed with these; early_world_keys on failed 9 of 40.
BASE = {
    "goal_type": "world_key", "worlds_required": 7, "world_count": 13,
    "include_side_paths": "true", "include_levels_past_goal": "false",
    "plant_power_logic": "true", "power_loadouts_per_level": 2,
    "shopsanity": "true", "trap_percentage": 5, "skip_tutorial": "false",
    "shuffle_upgrades": "true", "starting_plants": 1,
    "randomize_conveyor_plants": "true", "shuffle_zombies": "true",
    "travelling_dinos": "true", "useful_plant_order": "tiered",
    "include_danger_rooms": "true", "early_world_keys": "false",
}
# Under world_key with levels past the goal trimmed there are only ~38 late
# places, under the 2x guard for the 23 strong plants, so the rule stands
# down there [user ruling 2026-12-04]; sterlia stays as a plain fill check.
# The zomboss and completion goals keep hundreds of late places, so the rule
# and place_strong_plants are live in those two.
CASES = {
    "sterlia": BASE,
    "zomboss_ewk": dict(BASE, goal_type="zomboss", early_world_keys="true"),
    "completion": dict(BASE, goal_type="completion",
                       include_levels_past_goal="true"),
}


def find_ap():
    for path in [os.environ.get("PVZ2_AP_DIR", "")] + sorted(
            glob.glob(os.path.expanduser("~/Applications/Archipelago-*/opt/Archipelago")),
            reverse=True):
        if path and os.path.isfile(os.path.join(path, "ArchipelagoGenerate")):
            return path
    return None


def pack(dest):
    src = os.path.join(ROOT, "pvz2gardendless")
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for dirpath, dirnames, files in os.walk(src):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
            for f in sorted(files):
                full = os.path.join(dirpath, f)
                z.write(full, os.path.relpath(full, ROOT))


def write_yaml(folder, options):
    lines = ["name: FillTest", "game: PvZ2 Gardendless", "PvZ2 Gardendless:"]
    lines += [f"  {k}: {v}" for k, v in options.items()]
    with open(os.path.join(folder, "p.yaml"), "w") as f:
        f.write("\n".join(lines) + "\n")


def generate(ap, data, players, out, seed):
    target = os.path.join(out, str(seed))
    env = dict(os.environ, XDG_DATA_HOME=data, HOME=os.path.dirname(data))
    result = subprocess.run(
        [os.path.join(ap, "ArchipelagoGenerate"), "--player_files_path", players,
         "--outputpath", target, "--seed", str(seed)],
        cwd=ap, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ok = bool(glob.glob(os.path.join(target, "*.zip")))
    why = next((l.strip() for l in result.stdout.splitlines()
                if "FillError" in l or "Error:" in l), "no output zip")
    return seed, ok, why


def main():
    ap = find_ap()
    if not ap:
        print("SKIP: no Archipelago install (set PVZ2_AP_DIR); real fill not exercised")
        return 0
    failures = 0
    with tempfile.TemporaryDirectory(prefix="pvz2fill-") as tmp:
        data = os.path.join(tmp, "home", ".local", "share")
        worlds = os.path.join(data, "Archipelago", "worlds")
        os.makedirs(worlds)
        pack(os.path.join(worlds, "pvz2gardendless.apworld"))
        for case, options in CASES.items():
            players = os.path.join(tmp, case)
            os.makedirs(players)
            write_yaml(players, options)
            out = os.path.join(tmp, "out-" + case)
            # The first run writes host.yaml into the fresh data folder;
            # parallel first runs race on it, so one goes alone.
            first, *rest = SEEDS
            results = [generate(ap, data, players, out, first)]
            with ThreadPoolExecutor(JOBS) as pool:
                results += pool.map(
                    lambda s: generate(ap, data, players, out, s), rest)
            bad = [(s, why) for s, ok, why in results if not ok]
            if bad:
                failures += 1
                print(f"FAIL {case}: {len(bad)}/{len(results)} seeds failed fill")
                for s, why in bad[:5]:
                    print(f"     seed {s}: {why[:160]}")
            else:
                print(f"ok   {case}: {len(results)}/{len(results)} seeds filled ({ap})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
