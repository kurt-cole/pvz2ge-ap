"""Universal Tracker support: does a re-generation reproduce the same seed?

UT does not read the multiworld off the server. It RE-RUNS this world's
generation locally, from the player's YAML (or, very often, from no YAML at
all), and shows logic against whatever that produces. Everything this world
ROLLS is therefore a place the tracker and the server can disagree:

  * which worlds the seed contains -- world_count trims the whitelist at
    random, and an empty whitelist is waived entirely, so a re-roll builds
    different REGIONS. Every check in a world the re-roll dropped is shown out
    of logic, and worlds the server never built are shown in it. This is the
    bug the whole feature exists for.
  * which plants the run was handed (precollected, so also absent from the pool)
  * this slot's cheap-attacker and Jester draws, which decide which plants
    create_item promotes to progression -- and a `useful` item is invisible to
    a tracker's logic entirely.

The fix is interpret_slot_data + re_gen_passthrough: the seed's real answers go
out in slot data and come back in generate_early. These tests generate a seed,
hand its slot data to a SECOND world built with different options and a
different RNG, and demand the two agree on everything logic is computed from.

Deliberately paired with a control in each case: the second world's own roll
must actually differ, or the test proves nothing.
"""
import os, random, sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))
import apstub
from apstub import CollectionState, MultiWorld

import pvz2gardendless as W
from pvz2gardendless import budget_logic as B
from pvz2gardendless import constants as C
from pvz2gardendless.constants import GAME_NAME, SELECTABLE_WORLDS
from pvz2gardendless.items import (ITEM_NAME_GROUPS, PLANT_NAMES,
                                   slot_progression_plants)
from opts import Opts

FAILURES = []


def check(label, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'}  {label}")
    if not cond:
        FAILURES.append(f"{label}{': ' + detail if detail else ''}")


def build(seed=None, passthrough=None, **kw):
    """Generate one slot. `passthrough` puts it in the tracker's position."""
    mw = MultiWorld()
    if passthrough is not None:
        # Exactly where UT stashes it: keyed by game name on the multiworld.
        mw.re_gen_passthrough = {GAME_NAME: passthrough}
    w = W.PvZ2GardendlessWorld(mw, 1)
    w.options = Opts(**kw)
    if seed is not None:
        # The tracker's local RNG is not the server's. Nothing about a slot's
        # roll is reproducible from the YAML alone, which is the premise here.
        w.random = random.Random(seed)
    w.generate_early()
    w.create_regions()
    w.set_rules()
    w.create_items()
    return w


def summary(w):
    """Everything a tracker's logic view is computed from."""
    return {
        "worlds":       sorted(w.enabled_worlds),
        "regions":      sorted(r.name for r in w.multiworld.regions),
        "locations":    sorted(l.name for l in w.active_locations()),
        "goal":         sorted(w.goal_locations()),
        "precollected": sorted(i.name for i in w.multiworld.precollected),
        "progression":  sorted(slot_progression_plants(w)),
    }


print("\n=== the hook exists ===")
check("interpret_slot_data returns the slot data it is given",
      W.PvZ2GardendlessWorld.interpret_slot_data({"a": 1}) == {"a": 1})
# Both halves are needed to skip UT's launch generation: the flag, and a hook UT
# can call on the class (it checks for exactly this with getattr_static).
check("UT is told it can generate without the YAML",
      W.PvZ2GardendlessWorld.ut_can_gen_without_yaml is True)
check("interpret_slot_data is callable without a generated world",
      isinstance(W.PvZ2GardendlessWorld.__dict__["interpret_slot_data"], staticmethod))

# ── A randomly-rolled seed, reproduced ───────────────────────────────────────
# No whitelist at all, so world_count picks five worlds AT RANDOM. This is the
# exact configuration Universal Tracker could not follow.
print("\n=== a random five-world seed ===")
_RANDOM_SEED = dict(world_count=5, enabled_worlds=[], shopsanity=True,
                    include_side_paths=True, goal_type=1, worlds_required=3)
server = build(seed=1, **_RANDOM_SEED)
sd = server.fill_slot_data()
print(f"  server worlds: {sorted(server.enabled_worlds)}")

# The tracker, running WITHOUT the player's YAML: every option at its default,
# and an RNG that is not the server's.
naive = build(seed=2)
print(f"  naive  worlds: {sorted(naive.enabled_worlds)}")
check("a tracker with no slot data really does build a different seed",
      summary(naive) != summary(server),
      "the control failed, so the test below proves nothing")

tracked = build(seed=2, passthrough=sd)
print(f"  tracked worlds: {sorted(tracked.enabled_worlds)}")
for key, want in summary(server).items():
    got = summary(tracked)[key]
    check(f"passthrough reproduces {key} ({len(want)})", got == want,
          f"server={want[:6]} tracker={got[:6]}")

# ── The rolled draws specifically ────────────────────────────────────────────
print("\n=== the per-slot draws ===")
check("granted plants come from the seed",
      sorted(tracked.starting_plants) == sorted(server.starting_plants),
      f"{tracked.starting_plants} != {server.starting_plants}")
check("the cheap-attacker draw comes from the seed",
      tracked.logic_attackers == server.logic_attackers)
check("the Jester draw comes from the seed",
      tracked.logic_jesters == server.logic_jesters)

# ── Options the tracker would otherwise default ──────────────────────────────
# UT is routinely run with no YAML. These three shape the location set and were
# never in slot data before, because the injected client has no use for them.
print("\n=== the location-shaping options ===")
_TRIMMED = dict(world_count=13, enabled_worlds=list(SELECTABLE_WORLDS),
                include_side_paths=True, include_danger_rooms=True,
                include_levels_past_goal=True, shopsanity=True,
                goal_type=2, worlds_required=5)
big = build(seed=3, **_TRIMMED)
big_sd = big.fill_slot_data()
big_tracked = build(seed=4, passthrough=big_sd)
check("a defaults-only tracker builds a smaller seed than this one",
      len(build(seed=4).active_locations()) != len(big.active_locations()),
      "the control failed")
check("passthrough reproduces the full location set",
      len(big_tracked.active_locations()) == len(big.active_locations()),
      f"{len(big_tracked.active_locations())} != {len(big.active_locations())}")
check("passthrough reproduces the goal levels",
      sorted(big_tracked.goal_locations()) == sorted(big.goal_locations()))

# ── No YAML at all: the rules too, not only the locations ───────────────────
# UT skips the YAML for this world (ut_can_gen_without_yaml), so a defaults-only
# rebuild has to reproduce the LOGIC. Compared by what is reachable with random
# handfuls of the server's items, over option sets far from the defaults.
print("\n=== a tracker with no YAML reproduces the rules ===")


def reach_with(w, names):
    state = CollectionState(w.multiworld, ITEM_NAME_GROUPS)
    for name in names:
        state.collect(name)
    state.sweep()
    return {l.name for l in state.reachable_locations()}


def reach_mismatch(a, b, trials=12):
    pool = sorted(i.name for i in a.multiworld.itempool)
    held = [i.name for i in a.multiworld.precollected]
    rng = random.Random(77)
    hands = [held + rng.sample(pool, len(pool) * (t + 1) // trials)
             for t in range(trials)]
    # ...and hands with every unlock but few plants, where only the plant rules
    # stand between the player and a level.
    plants = [n for n in pool if n in PLANT_NAMES]
    rest = [n for n in pool if n not in PLANT_NAMES]
    hands += [held + rest + rng.sample(plants, len(plants) * t // trials)
              for t in range(trials)]
    return [t for t, hand in enumerate(hands)
            if reach_with(a, hand) != reach_with(b, hand)]


_ALL = dict(world_count=13, enabled_worlds=list(SELECTABLE_WORLDS))
_YAMLLESS = {
    "power logic off": dict(plant_power_logic=0, **_ALL),
    "four loadouts, no upgrades, early keys": dict(
        power_loadouts_per_level=4, shuffle_upgrades=0, early_world_keys=1,
        starting_plants=5, shopsanity=True, skip_tutorial=1, goal_type=1, **_ALL),
    "budget zombies": dict(shuffle_zombies=1, travelling_dinos=1,
                           include_levels_past_goal=1, worlds_required=3, **_ALL),
}
for _label, _kw in _YAMLLESS.items():
    _srv = build(seed=41, **_kw)
    _sd = _srv.fill_slot_data()
    _trk = build(seed=42, passthrough=_sd)
    check(f"{_label}: same seed", summary(_trk) == summary(_srv))
    _bad = reach_mismatch(_srv, _trk)
    check(f"{_label}: same locations in logic", not _bad, f"hands {_bad}")
    if _label == "power logic off":
        _on = build(seed=42, passthrough={**_sd, "plant_power_logic": True})
        # The empty ladder already keeps the rules off; what the option alone
        # decides is which plants are progression.
        check("the option left on would promote the wrong plants (control)",
              summary(_on)["progression"] != summary(_srv)["progression"])
        _older = {k: v for k, v in _sd.items() if k != "plant_power_logic"}
        check("a seed from before the key: off is inferred from its selection",
              not build(seed=42, passthrough=_older).options.plant_power_logic.value)
        del _older["logic_power_selection"]
        check("...and from its ladder, before selections",
              not build(seed=42, passthrough=_older).options.plant_power_logic.value)
    elif _label == "budget zombies":
        _older = {k: v for k, v in _sd.items() if k != "plant_power_logic"}
        check("a seed from before the key: on is inferred too",
              bool(build(seed=42, passthrough=_older).options.plant_power_logic.value))

# ── Every key read back is a key that is actually sent ───────────────────────
# A passthrough read whose key was never put into slot data does not fail: it
# silently falls back to a fresh local roll, which is the failure mode with
# nothing to show for it.
print("\n=== every passthrough key is really in slot data ===")
import re
_SRC = open(os.path.join(os.path.dirname(_HERE), "pvz2gardendless",
                         "__init__.py"), encoding="utf-8").read()
_read = set(re.findall(r'passthrough(?:\.get\(|\[)\s*[\'"]([a-z_]+)[\'"]', _SRC))
_read |= set(re.findall(r'set_value\(\s*"[a-z_]+"\s*,\s*"([a-z_]+)"', _SRC))
_read |= set(re.findall(r'passthrough\.get\(.f.option_\{passthrough\.get\(.([a-z_]+)',
                        _SRC))
_sent = set(sd)
print(f"  read back: {sorted(_read)}")
check("nothing is read out of passthrough that fill_slot_data never sends",
      _read <= _sent, f"missing from slot_data: {sorted(_read - _sent)}")
check("the three rolled draws are all covered by name",
      {"granted_plants", "logic_attackers", "logic_jesters"} <= _read)
check("the worlds themselves are covered", "enabled_worlds" in _read)

# ── A seed predating the feature still works ─────────────────────────────────
# slot_data is versioned by TOLERATING MISSING KEYS. An old seed sends none of
# the new ones, and UT must fall back to its local roll rather than raise.
print("\n=== an old seed, with none of the new keys ===")
_old = {k: v for k, v in sd.items()
        if k not in {"granted_plants", "logic_attackers", "logic_jesters",
                     "include_side_paths", "include_danger_rooms",
                     "include_levels_past_goal"}}
old_tracked = build(seed=5, passthrough=_old)
check("an old seed still reproduces the worlds it did send",
      sorted(old_tracked.enabled_worlds) == sorted(server.enabled_worlds))
check("an empty passthrough generates without raising",
      build(seed=6, passthrough={}) is not None)

# ── The zombie seed comes back too ───────────────────────────────────────────
# The budget zombie roll rebuilds each level's requirements from zombie_seed at
# generation time, so UT must use the seed's real value, not its own draw.
print("\n=== zombie_seed ===")
zs_server = build(seed=21)
zs_sd = zs_server.fill_slot_data()
zs_tracked = build(seed=22, passthrough=zs_sd)
zs_local = build(seed=22)
check("the tracker's own draw differs (control)",
      zs_local.zombie_seed != zs_server.zombie_seed)
check("the tracker adopts the seed's zombie_seed",
      zs_tracked.zombie_seed == zs_server.zombie_seed)
check("slot data sends the value generate_early drew",
      zs_sd["zombie_seed"] == zs_server.zombie_seed)


# ── ...and so do the rules the roll builds ───────────────────────────────────
# The seed alone is not the promise: what the player sees is whether a level
# shows in logic. A tracker that rolled the same seed but built different rules
# would still show a level as reachable without the counter its zombies need.
print("\n=== budget-mode requirements ===")
BUDGET = dict(shuffle_zombies=1, travelling_dinos=1,
              world_count=13, enabled_worlds=list(C.SELECTABLE_WORLDS),
              include_levels_past_goal=1)
bz_server = build(seed=31, **BUDGET)
bz_sd = bz_server.fill_slot_data()
bz_tracked = build(seed=32, passthrough=bz_sd, **BUDGET)
check("the tracker is in budget mode too", bz_tracked.budget_mode)
check("the tracker keeps the seed's power selection",
      bz_tracked.power_selection == bz_server.power_selection
      and bool(bz_server.power_selection))
check("every level's hazards come back identical",
      bz_server.budget_hazards == bz_tracked.budget_hazards)
srv = {n: [sorted(g) for g, _ in B.level_hazard_groups(bz_server, n)]
       for n in bz_server.budget_hazards}
trk = {n: [sorted(g) for g, _ in B.level_hazard_groups(bz_tracked, n)]
       for n in bz_tracked.budget_hazards}
check("and so does every counter rule built from them", srv == trk,
      detail=str([n for n in srv if srv[n] != trk.get(n)][:3]))
# The reported symptom, as a case: a level the roll gave dinosaurs is not in
# logic until Perfume-shroom is, on the tracker's side as much as the server's.
dino_levels = sorted(n for n, groups in trk.items() if ["Perfume-shroom"] in groups)
check("some level asks for Perfume-shroom (control)", bool(dino_levels))
if dino_levels:
    state = CollectionState(bz_tracked.multiworld, ITEM_NAME_GROUPS)
    for item in bz_tracked.multiworld.itempool:
        if item.name != "Perfume-shroom":
            state.collect(item.name)
    state.sweep()
    reach = {l.name for l in state.reachable_locations()}
    check("a level with dinosaurs is out of logic without Perfume-shroom",
          not (reach & set(dino_levels)),
          detail=str(sorted(reach & set(dino_levels))[:3]))

print()
if FAILURES:
    print(f"FAILED ({len(FAILURES)}):")
    for f in FAILURES:
        print(f"  - {f}")
    sys.exit(1)
print("tracker: all checks passed")
