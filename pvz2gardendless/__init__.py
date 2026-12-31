"""
PvZ2 Gardendless — Archipelago World

Each world (except Ancient Egypt) is unlocked by finding its unique Key item,
Modern Day included.
Victory = complete worlds_required worlds, where completing one means beating
its Zomboss, clearing its final level, or clearing its World Key level --
whichever the goal_type option picks.
"""

import logging
from typing import Dict, List, Any, Set

from worlds.AutoWorld import World, WebWorld
from BaseClasses import Item, ItemClassification, Tutorial
import settings

from .constants import (
    ALWAYS_ENABLED_WORLDS, CHEAP_ATTACKER_PLANTS, EGYPT_SUN_CUT, GAME_NAME,
    JESTER_COUNTER_PLANTS, JESTER_DRAW_COUNT, UNREACHABLE_LOCATIONS, stretches_kept,
    LOGIC_ATTACKER_COUNT, LOGIC_PLANTS, OPTIONAL_WORLDS,
    SELECTABLE_WORLDS, STARTER_PLANTS, SUN_PRODUCER_PLANTS, WORLD_REGIONS,
    WORLD_STRETCHES,
    draw_power_plants,
    progressive_item_name, progressive_need, stretch_suffixes,
)
from .plant_data import LEVEL_REQUIRED_DPS
from .options import PvZ2Options, OPTION_GROUPS
from .items import (
    FILLER_POOL, ITEM_NAME_GROUPS, ITEM_NAME_TO_ID, ITEM_NAME_TO_ITEM,
    GOAL_ITEM_PLURALS, PLANT_ITEMS, PLANT_NAMES, UPGRADE_ITEM_TO_CNS,
    PvZ2Item, create_item_pool, goal_item_name,
    slot_progression_plants,
)
from .locations import (
    LOC_NAME_GROUPS, LOC_NAME_TO_ID, MODERN_DAY_VICTORY_LOCS, PvZ2LocationData,
    ALL_LOCATIONS,
    VICTORY_LOC_NAMES, active_locations as compute_active_locations, goal_locations_for,
    world_stretches,
)
from .regions import create_regions as build_regions
from .rules import set_rules as apply_rules, place_strong_plants
from .zombie_data import ZOMBIE_TIERS, ZOMBIE_HP
from . import belt_guard, budget_logic, plant_order, power_logic

# ── Launcher ──────────────────────────────────────────────────────────────────

def _run_builder_gui(*args) -> None:
    """Locate build_pvzge_ap.py and run its Tk installer.

    The installer lives next to this module in a source checkout, and inside
    the archive when the world is installed as an .apworld.
    """
    import importlib.util
    import os
    import tempfile
    import zipfile

    def show_error(message: str) -> None:
        # Imported per call rather than at module scope: this is the only code
        # path that needs Tk, and importing it during world load would pull a
        # GUI toolkit into headless generation.
        import tkinter.messagebox as mb
        mb.showerror("Error", message)

    def run_installer(installer_path: str) -> None:
        spec = importlib.util.spec_from_file_location("build_pvzge_ap", installer_path)
        # spec_from_file_location returns None for a path it cannot handle, and
        # a spec with no loader for some importer types. Reporting that beats
        # the AttributeError the unchecked version raised into the log.
        if spec is None or spec.loader is None:
            show_error(f"Could not load the installer from {installer_path}.")
            return
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.main()

    # Walk up from this module looking for the enclosing .apworld archive.
    apworld_zip = None
    path = __file__
    while True:
        parent = os.path.dirname(path)
        if parent == path:
            break
        if path.endswith(".apworld") and os.path.isfile(path):
            apworld_zip = path
            break
        path = parent

    if apworld_zip is None:
        sibling = os.path.join(os.path.dirname(__file__), "build_pvzge_ap.py")
        if not os.path.isfile(sibling):
            show_error("Could not locate pvz2gardendless.apworld.")
            return
        run_installer(sibling)
        return

    # Extract to a temp directory that is removed once the installer exits.
    # The previous mkdtemp() was never cleaned up, so every launch left one
    # behind. main() blocks until the GUI closes, so tearing the directory
    # down after it returns is safe.
    with tempfile.TemporaryDirectory(prefix="pvz2ge_ap_") as tmp_dir:
        extracted = os.path.join(tmp_dir, "build_pvzge_ap.py")
        try:
            with zipfile.ZipFile(apworld_zip, "r") as zf:
                entry = next((n for n in zf.namelist()
                              if n.endswith("build_pvzge_ap.py")), None)
                if entry is None:
                    show_error("build_pvzge_ap.py not found inside the apworld.")
                    return
                with zf.open(entry) as src_f, open(extracted, "wb") as dst_f:
                    dst_f.write(src_f.read())
        except Exception as e:
            # Deliberately broad: this is a GUI entry point whose job is to
            # turn any extraction failure into a dialog the user can read,
            # rather than a traceback in a log they will never open.
            show_error(f"Failed to extract installer: {e}")
            return
        run_installer(extracted)

def _launch_installer(*args) -> None:
    from worlds.LauncherComponents import launch
    launch(_run_builder_gui, name="PvZ2GE AP Installer")

# Registering the Launcher entry must never take the whole world down with it
# -- a world that fails to import cannot generate at all, and the installer is
# a convenience, not a generation dependency. Only ImportError is swallowed
# (older AP builds, or LauncherComponents moving), and even that is logged:
# the previous bare `except Exception: pass` meant any breakage here showed up
# as the installer silently vanishing from the Launcher with no explanation.
try:
    from worlds.LauncherComponents import components, Component, Type
except ImportError:  # pragma: no cover - depends on the host AP version
    logging.warning(
        "PvZ2 Gardendless: worlds.LauncherComponents unavailable, so the "
        "installer will not appear in the Archipelago Launcher. Generation "
        "is unaffected.", exc_info=True)
else:
    # "ap:<module>/<file>" is AP's form for an icon shipped inside an apworld;
    # __name__ is worlds.pvz2gardendless once installed, whatever the zip is called.
    # Imported separately so an AP build without icon_paths still gets the entry.
    try:
        from worlds.LauncherComponents import icon_paths
        icon_paths["pvz2ge_icon"] = f"ap:{__name__}/icon.png"
        _icon = "pvz2ge_icon"
    except ImportError:  # pragma: no cover - depends on the host AP version
        _icon = "icon"
    components.append(Component("PvZ2 Gardendless Installer", func=_launch_installer,
        component_type=Type.CLIENT, icon=_icon,
        description="Build and install the PvZ2 Gardendless Archipelago mod."))


# ── Settings (persisted to host.yaml) ────────────────────────────────────────

class PvZ2Settings(settings.Group):
    build_directory: str = ""
    """Directory where the PvZ2 Gardendless Archipelago mod will be built."""


# ── World class ───────────────────────────────────────────────────────────────

class PvZ2Web(WebWorld):
    theme = "grass"
    # WebHost reads the groups off the WebWorld, not off the options module --
    # defining OPTION_GROUPS alone leaves every option in the default group.
    # Anything not named here still shows, under AP's own fallback group.
    option_groups = OPTION_GROUPS
    # file_name must match a real file in docs/ -- WebHost reads it straight
    # off disk, and a name that does not resolve 404s the guide.
    tutorials = [Tutorial(
        "Mod Setup Guide", "How to set up the PvZ2 Gardendless Archipelago mod",
        "English", "setup_en.md", "setup/en", ["Trikehard"]
    )]

    # Starting points on the options page. Each preset only names the options
    # it actually means to pin; everything else falls back to its default.
    options_presets = {
        "Short": {
            # Four worlds in total, Ancient Egypt among them, so
            # worlds_required's 3 is comfortably inside what the seed offers.
            "world_count":        4,
            "goal_type":          "world_key",
            "worlds_required":    3,
            "skip_tutorial":      True,
            "shopsanity":         False,
        },
        "Standard": {
            "world_count":        13,
            "goal_type":          "world_key",
            "worlds_required":    7,
            "skip_tutorial":      True,
            "shopsanity":         False,
        },
        "Completionist": {
            "world_count":        13,
            "goal_type":          "completion",
            "worlds_required":    12,
            "skip_tutorial":      False,
            "shopsanity":         True,
        },
    }


class PvZ2GardendlessWorld(World):
    """
    PvZ2 Gardendless — A web-based reimagining of Plants vs. Zombies 2.
    Each world requires its unique Key item to access, Modern Day included.
    Victory = complete a configurable number of worlds, where completing one
    means its Zomboss, its final level or its World Key level.
    """
    game         = GAME_NAME
    settings_key = "pvz2gardendless"
    web          = PvZ2Web()
    settings: PvZ2Settings
    topology_present = True

    item_name_to_id     = ITEM_NAME_TO_ID
    location_name_to_id = LOC_NAME_TO_ID

    options_dataclass = PvZ2Options
    options: PvZ2Options

    item_name_groups     = ITEM_NAME_GROUPS
    location_name_groups = LOC_NAME_GROUPS

    # Which main worlds this seed uses, and the regions they cover. Resolved
    # in generate_early() because create_items(), create_regions(),
    # set_rules() and fill_slot_data() all have to agree on one answer -- a
    # second roll would give them different seeds.
    enabled_worlds:  Set[str]
    # Empty before generate_early, like enabled_worlds below: create_item reads
    # active_locations() through the power promotion.
    enabled_regions: Set[str] = frozenset()

    # WHICH WORLDS THIS SLOT BUILT, filled in by generate_early. Declared with a
    # default for the same reason as the draws below, and this one bit for real:
    # create_item -> slot_progression_plants -> enabled_worlds, so calling
    # create_item on a world that has not been through generate_early raised
    # AttributeError rather than returning an item.
    #
    # That is not a generation path -- generate_early always runs first there --
    # but it IS what a TRACKER does. Universal Tracker resolves items against a
    # world it rebuilds itself, and an exception in create_item leaves it with
    # no item to reason about, which shows up as "I am holding the plant and
    # nothing opened".
    #
    # Empty means "no world named a plant", so classification falls back to the
    # static table. Wrong if it ever happened during real generation, but it
    # cannot: create_regions and create_items both run after generate_early.
    enabled_worlds: Set[str] = frozenset()

    # This slot's cheap-attacker draw, filled in by generate_early. Declared
    # here so create_item has something to read if it is ever called before
    # generate_early: an empty set would silently leave every attacker useful,
    # which reads as a working seed right up until the Egypt 6 gate cannot be
    # satisfied by anything in the pool.
    logic_attackers: frozenset = frozenset()

    # This slot's Jester counter, one of the 42 that can damage him. Same
    # reasoning, same hazard: slot_entry_groups reads it through
    # slot_progression_plants.
    logic_jesters: frozenset = frozenset()

    # This slot's drawn plant-power ladder: one tuple of plant names per rung of
    # plant_data.DRAW_RUNGS that some level in this seed needs. These are the
    # plants create_item promotes to progression for the power rules, and the
    # ones the pool floor protects. The RULES name every plant that clears a
    # level, not just these -- see POWER_DRAW_COUNT in constants.py for why the
    # two differ.
    logic_power_plants: tuple = ()
    # power_logic.select(): the plants loadout rules may name. None = no selection.
    power_selection = None

    # slot_progression_plants(self), kept by generate_early once everything it
    # reads is settled (the tracker's passthrough included). create_item asks
    # per plant, and deriving it each time was most of create_items. None
    # before then, and create_item derives it fresh.
    _progression_plants = None

    # What generate_early handed the player. Declared here for the same reason:
    # create_item_pool reads it to keep those plants out of the pool, and an
    # empty default means "nothing granted" rather than an AttributeError.
    starting_plants: list = []

    # Drawn first thing in generate_early. 0 only on a world that never ran it.
    zombie_seed: int = 0

    # The budget zombie roll's results (budget_logic.compute). Empty and False
    # in every other mode, which every reader treats as "no budget rules".
    budget_mode: bool = False
    budget_plans: dict = {}
    budget_hazards: dict = {}
    ship_attempts: dict = {}
    logic_jester_power: tuple = ()
    logic_budget_power: tuple = ()

    # ── Universal Tracker ─────────────────────────────────────────────────

    # UT generates every YAML at launch, before it is connected to anything,
    # and this world then generates again from the real seed's slot data. This
    # tells UT to skip the first one. The price is that UT no longer reads the
    # player's YAML for this game: EVERY OPTION AN ACCESS RULE OR THE LOCATION
    # SET DEPENDS ON MUST COME BACK THROUGH _apply_passthrough.
    ut_can_gen_without_yaml = True

    @property
    def tracker_passthrough(self):
        """The real seed's slot data, when Universal Tracker is re-generating.

        UT does not read the multiworld off the server; it RE-RUNS this world's
        generation locally and reasons about the result. Several of our answers
        are ROLLED rather than derived -- which worlds the seed uses when
        world_count trims the whitelist (or waives it entirely), which plants
        the run was handed, and this slot's cheap-attacker and Jester draws --
        so a local re-roll disagrees with the server about which regions even
        exist: every location in a world the roll dropped is shown out of logic,
        and worlds the server never built are shown in it.

        UT is also commonly run WITHOUT the player's YAML, in which case its
        options are the defaults, so the options that decide which locations get
        built have to come back through here too.

        interpret_slot_data is the other half: it hands UT the seed's real slot
        data, UT stashes it on multiworld.re_gen_passthrough keyed by game name,
        and generate_early reads it back here.
        """
        return getattr(self.multiworld, "re_gen_passthrough", {}).get(GAME_NAME)

    @staticmethod
    def interpret_slot_data(slot_data: Dict[str, Any]) -> Dict[str, Any]:
        """Universal Tracker's hook. Returning a value asks UT to generate.

        Static so UT can call it on the class: with an instance method it has
        to generate a world first just to have something to call it on.

        Everything UT needs is already in slot data, because the injected client
        needed most of it too -- and what it did not need (the rolled draws and
        the location-shaping options) was added for this.
        """
        return slot_data

    def _apply_passthrough(self, passthrough: Dict[str, Any]) -> None:
        """Force this slot's options to the ones the seed was generated with.

        Only ever called under Universal Tracker. Options are overwritten in
        place so that every downstream reader -- kept_stretches,
        active_locations, goal_locations, rules.py -- agrees without any of them
        having to know the tracker exists.

        Every key is optional: a seed generated before it was sent leaves the
        option at whatever the YAML (or the default) said, which is exactly the
        behaviour those seeds already had.
        """
        def set_value(option_name: str, key: str) -> None:
            if key in passthrough:
                getattr(self.options, option_name).value = int(passthrough[key])

        # The worlds the seed actually built. world_count is pinned to match so
        # _choose_worlds neither tops the list up nor trims it -- the list IS
        # the answer, and re-rolling it either way is the bug this exists for.
        worlds = passthrough.get("enabled_worlds")
        if worlds:
            self.options.enabled_worlds.value = frozenset(
                w for w in worlds if w in SELECTABLE_WORLDS)
            self.options.world_count.value = len(set(worlds)
                                                 | set(ALWAYS_ENABLED_WORLDS))

        # Sent as the option's key ("world_key"), not its number. A key this
        # build does not know leaves the local option alone, which is a better
        # answer than a crash inside the tracker.
        goal_value = getattr(type(self.options.goal_type),
                             f"option_{passthrough.get('goal_type')}", None)
        if goal_value is not None:
            self.options.goal_type.value = goal_value

        # worlds_required arrives already clamped to the goal count. rules.py
        # clamps it again against the same number, so this is a fixed point.
        set_value("worlds_required", "worlds_required")
        set_value("shopsanity", "shopsanity")
        set_value("skip_tutorial", "skip_tutorial")
        set_value("include_side_paths", "include_side_paths")
        set_value("include_danger_rooms", "include_danger_rooms")
        set_value("include_levels_past_goal", "include_levels_past_goal")
        # The zombie options decide every budget-roll rule, so a tracker run
        # without the YAML must build them from the seed's values.
        set_value("shuffle_zombies", "shuffle_zombies")
        set_value("travelling_dinos", "travelling_dinos")
        # Whether levels ask for plant power at all. A seed from before the key
        # was sent still says so through its draws: no selection (or, before
        # selections, no ladder) means the option was off. A seed older than
        # both leaves the local option alone.
        if "plant_power_logic" in passthrough:
            set_value("plant_power_logic", "plant_power_logic")
        elif "logic_power_selection" in passthrough:
            self.options.plant_power_logic.value = int(
                passthrough["logic_power_selection"] is not None)
        elif "logic_power_plants" in passthrough:
            self.options.plant_power_logic.value = int(
                bool(passthrough["logic_power_plants"]))

    def generate_early(self) -> None:
        self._progression_plants = None
        passthrough = self.tracker_passthrough
        if passthrough:
            self._apply_passthrough(passthrough)

        # Drawn before every other roll: the budget zombie roll reproduces the
        # client's roll at generation time, so the seed must exist before any
        # rule is built from it. Always drawn, so the rest of self.random's
        # stream is the same on the server and under UT, and under UT the
        # seed's real value then replaces it.
        self.zombie_seed = self.random.getrandbits(32)
        if passthrough and isinstance(passthrough.get("zombie_seed"), int):
            self.zombie_seed = passthrough["zombie_seed"]

        self.enabled_worlds  = self._choose_worlds()
        self.enabled_regions = {region for world in self.enabled_worlds
                                for region in WORLD_REGIONS[world]}

        # The base game normally grants Peashooter/Sunflower/etc. via its own
        # BASEUNLOCKLIST, but the AP client's plantProps guard blocks any
        # AP-managed plant until it's actually been received as an item --
        # so without a guaranteed starting plant, a player can be left with
        # zero usable plants until the multiworld happens to send one.
        # STARTER_PLANTS rather than CHEAP_ATTACKER_PLANTS: the guarantee is
        # only worth something if the plant can hold a lane, and the wider
        # list includes single-use plants (Potato Mine, Chili Bean) and
        # non-damaging support. Those still count for the Egypt logic gate.
        #
        # The budget zombie roll (experimental) runs first: it rolls every built
        # level from zombie_seed, as the client will, and records what each asks
        # for. The starter draw reads it (a budget-mode starter may not clear
        # every level), and so does the starting-plant draw below. It needs
        # active_locations, so the worlds above must be settled, and it
        # consumes no RNG, so nothing after it shifts.
        budget_logic.compute(self)
        starter = self.random.choice(budget_logic.starter_candidates(self))

        # This slot's cheap attackers: the LOGIC_ATTACKER_COUNT of the 46 that
        # rules.py's Egypt 6 gate will name, and therefore the only ones
        # promoted to progression. The other 36 are ordinary useful plants.
        #
        # Naming all 46 cost 36 progression slots for nothing. In a small seed
        # the progression block is what squeezes out every useful plant, every
        # filler and every trap -- an Egypt-only seed had room for not one coin
        # or gem -- and the rule only ever needed ONE of them to be findable.
        #
        # THE STARTER IS DRAWN FIRST AND FORCED INTO THE SET. Two reasons, and
        # both matter:
        #   - it keeps the gate's meaning EXACTLY as it was. The starter is
        #     precollected, so it already satisfied has_any over all 46 in every
        #     seed; drawing the 10 independently would leave the starter outside
        #     them about 78% of the time and quietly turn a dead requirement
        #     into a live one, per seed, which is not a change anyone asked for.
        #   - the draw has to contain at least one plant that can hold a lane.
        #     STARTER_PLANTS is CHEAP_ATTACKER_PLANTS minus the single-use and
        #     non-damaging ones, and a blind draw of 10 can be all Cherry Bomb
        #     and Potato Mine.
        # Set before create_item is called for the starter, since that reads it.
        _rest = [p for p in CHEAP_ATTACKER_PLANTS if p != starter]
        self.logic_attackers = frozenset(
            [starter] + self.random.sample(_rest, LOGIC_ATTACKER_COUNT - 1))

        # This slot's Jester counter, on the same principle: 42 plants can hurt
        # him, the Dark Ages entrance names JESTER_DRAW_COUNT of them, and only
        # those are progression. Naming all 42 would promote all 42 and squeeze
        # a small seed exactly as naming all 46 attackers did.
        #
        # Drawn for EVERY slot, not just seeds with Dark Ages: create_item and
        # the pool floor both consult it, and a world-conditional draw would
        # take a different number of values off world.random and shift every
        # later draw in the seed. Cheap, and it keeps the RNG stream stable.
        #
        # Never the starter. Several starters (Iceweed among them) can hurt the
        # Jester, and a drawn counter that is also the precollected starter
        # makes the Dark Ages gate decorative, which is exactly what the
        # starting-plant exclusion below exists to prevent. Found by the
        # 40-seed sweep in gen_test.py once the zombie_seed draw moved.
        # jester_draw_pool is JESTER_COUNTER_PLANTS outside the budget zombie
        # roll; under it, only counters the cheapest Jester level can afford.
        self.logic_jesters = frozenset(self.random.sample(
            [p for p in budget_logic.jester_draw_pool(self) if p != starter],
            JESTER_DRAW_COUNT))

        # The budget roll's Jester class-power draw. Before the starting-plant
        # draw, which may not grant a plant a rule names. No RNG outside budget
        # mode.
        self.logic_jester_power = budget_logic.draw_jester_power(self, {starter})

        # Extra starting plants, when the option asks for them. The cheap
        # attacker above is always the first, so the guarantee it exists for
        # holds at every setting.
        #
        # NO PLANT ANY RULE NAMES IS EVER DRAWN. Anything handed over at
        # generation time satisfies every rule that asks for it before the rule
        # is ever checked, so granting one makes that gate decorative.
        #
        # LOGIC_PLANTS is exactly the sun producers plus every world entry
        # plant, which is the whole static set of rule-named plants -- so this
        # filter maintains itself if a requirement is ever added.
        #
        #   Sun producers: Egypt's egypt6 checkpoint wants one plus a cheap
        #   attacker, and the attacker half is already free from the starter. A
        #   free sun producer takes sphere 1 from 9 to 12, or to 17 with
        #   shopsanity, by opening egypt6-8 plus the store and the Squash quest.
        #
        #   Entry plants: a free Lily Pad does not move sphere 1 -- that world
        #   sits behind an unlock regardless -- but it does mean the world opens
        #   on its unlock alone. At 10 starting plants that was landing in 70%
        #   of seeds, so the requirements added the same day were decorative
        #   more often than not. Kurt asked for them excluded, 2026-08-23.
        #
        # Excluded whether or not their world is in this seed. An entry plant
        # for a world the seed left out gates nothing, but it is also a plant
        # that cannot be used -- an Egypt-only seed has no water, so a free Lily
        # Pad is a dead card in the opening hand. Nothing is lost by dropping it
        # from the draw.
        #
        # The slot's own drawn cheap attackers are NOT excluded: the starter
        # already satisfies that gate, so granting another changes nothing.
        #
        # The Jester group is NOT excluded wholesale: 42 plants can hurt him and
        # only the one this slot drew is named by any rule, so excluding all of
        # them would take a quarter of the roster out of the draw to protect a
        # gate that asks for one plant. The drawn one is excluded, like any
        # other rule-named plant.
        _no_grant = ((LOGIC_PLANTS - set(JESTER_COUNTER_PLANTS)) | self.logic_jesters
                     | budget_logic.slot_hazard_plants(self))
        extras = []
        want = self.options.starting_plants.value - 1
        if want:
            pool = [p.name for p in PLANT_ITEMS
                    if p.name != starter
                    and p.name not in _no_grant
                    and not budget_logic.clears_every_level(self, p.name)]
            extras = self.random.sample(pool, min(want, len(pool)))

        # Read by create_item_pool, which drops these from the pool. Sorted so
        # the pool is built in a fixed order regardless of how the draw fell.
        self.starting_plants = sorted([starter] + extras)

        # This slot's plant-power ladder. Drawn from the requirements of the
        # levels this seed actually BUILDS, so an Egypt-only seed does not
        # reserve pool space for the rungs only Modern Day reaches, and a seed
        # with the option off draws nothing at all.
        #
        # Drawn here rather than in set_rules because create_item needs it: a
        # plant a rule names has to be progression, and create_item runs before
        # set_rules does. It reads active_locations(), which needs
        # enabled_regions -- set at the top of this method.
        if self.options.plant_power_logic:
            built = [budget_logic.level_required_dps(self, loc.name)
                     for loc in self.active_locations()
                     if loc.name in LEVEL_REQUIRED_DPS]
            self.logic_power_plants = draw_power_plants(self, built)
        # ...and, under the budget zombie roll, one draw per lower sun budget
        # the slot builds, since the ladder is priced at the default budget.
        self.logic_budget_power = budget_logic.draw_budget_power(self)
        # ...and the plants the loadout simulation's rules may name, drawn in
        # play order (power_logic.select). None when the option is off.
        self.power_selection = (power_logic.select(self)
                                if self.options.plant_power_logic else None)

        # THE SEED'S OWN ROLLS, under Universal Tracker. All three are drawn
        # from self.random above, and a tracker's local draw is a different
        # draw: the granted plants decide what is precollected (and so what is
        # missing from the pool), and the two logic draws decide which plants
        # rules.py names and which create_item promotes to progression.
        # Overwritten here rather than skipped above so the RNG stream is
        # consumed identically either way.
        if passthrough:
            if passthrough.get("granted_plants"):
                self.starting_plants = sorted(passthrough["granted_plants"])
            if passthrough.get("logic_attackers"):
                self.logic_attackers = frozenset(passthrough["logic_attackers"])
            if passthrough.get("logic_jesters"):
                self.logic_jesters = frozenset(passthrough["logic_jesters"])
            # PRESENCE, not truthiness: an empty list is the seed saying it had
            # plant_power_logic off, and the local draw has to be thrown away
            # rather than kept. A seed from before the key existed omits it, and
            # keeping the local draw is the right answer there.
            if "logic_power_plants" in passthrough:
                # Tuples, and order matters: it pairs each group with its rung,
                # and the pool floor takes the last group.
                self.logic_power_plants = tuple(
                    tuple(group) for group in passthrough["logic_power_plants"])
            if "logic_jester_power" in passthrough:
                self.logic_jester_power = tuple(passthrough["logic_jester_power"])
            # Absent from a seed generated before selection existed: None,
            # which every rule reads as "every passing loadout", as it was.
            if "logic_power_selection" in passthrough:
                sel = passthrough["logic_power_selection"]
                self.power_selection = None if sel is None else frozenset(sel)
            elif "logic_power_plants" in passthrough:
                self.power_selection = None
            if "logic_budget_power" in passthrough:
                self.logic_budget_power = tuple(
                    (int(budget), tuple(group))
                    for budget, group in passthrough["logic_budget_power"])

        # Nothing below changes what decides a plant's classification.
        self._progression_plants = frozenset(slot_progression_plants(self))

        for name in self.starting_plants:
            self.multiworld.push_precollected(self.create_item(name))

        # No sun producer is requested or granted here, and none needs to be.
        # It used to be nudged into sphere 1 with multiworld.early_items, which
        # was only ever a request -- fill warns and places normally when it
        # cannot honour one.
        #
        # It is now structural. Sphere 1 is egypt1-5, the tutorial, the shop and
        # (only when include_side_paths is on) the standalone side paths, and
        # every exit from it runs through a sun producer: Egypt's own gate
        # starts at egypt6, and rules.py requires one
        # to enter every other world on top of its key. So fill has to place a
        # sun producer in sphere 1 or the seed does not open at all. sphere_test
        # proves this by brute force over the whole pool rather than by
        # assertion -- see "no item other than a sun producer opens anything".

    def _choose_worlds(self) -> Set[str]:
        """Resolve world_count and enabled_worlds into one set of worlds.

        enabled_worlds is a WHITELIST and it wins. A world appears in the seed
        if and only if it is named there -- nothing outside the list is ever
        added, whatever world_count says. Ancient Egypt sits outside the
        whitelist entirely and is always enabled, because it is the only world
        playable with no items, so a seed without it opens on nothing.

        world_count is a cap on top of that, never a target: it can only bring
        the whitelist DOWN. Name three worlds with a count of ten and you get
        three, not three plus seven at random -- that top-up is what this used
        to do, and it meant a yaml that named the worlds it wanted still got
        worlds it had not asked for. Name ten with a count of three and the
        count still wins, trimming seven at random.

        An EMPTY enabled_worlds is not a whitelist of nothing; it means no
        whitelist at all, so world_count picks that many worlds at random from
        the full roster. That is what it has always meant and what the option
        text promises, and Egypt-only is already reachable through
        `world_count: 1`.

        Ancient Egypt survives the trim whatever happens.
        """
        # An empty (or wholly unrecognised) list waives the whitelist rather
        # than emptying the seed.
        listed = set(self.options.enabled_worlds.value) & set(SELECTABLE_WORLDS)

        chosen = set(listed)
        chosen.update(ALWAYS_ENABLED_WORLDS)

        # Every world counts toward world_count, Ancient Egypt and Modern Day
        # alike: the number is the worlds you get. Modern Day used to be
        # subtracted here because it was forced into every seed on top of the
        # count, which made `world_count: 1` produce two worlds.
        short = self.options.world_count.value - len(chosen)
        if short > 0 and not listed:
            # No whitelist: top up at random from the worlds not yet chosen.
            # With a whitelist there is nothing to top up FROM -- a world it
            # did not name must not appear -- so the seed is simply smaller
            # than world_count asked for.
            candidates = [w for w in OPTIONAL_WORLDS if w not in chosen]
            chosen.update(self.random.sample(candidates,
                                             min(short, len(candidates))))
        elif short < 0:
            # Trim from the optional worlds only. Iterating OPTIONAL_WORLDS
            # rather than `chosen` keeps the candidate order list-derived
            # instead of set-derived, which would vary between runs and make
            # the same slot seed produce different worlds.
            droppable = [w for w in OPTIONAL_WORLDS if w in chosen]
            chosen.difference_update(
                self.random.sample(droppable, min(-short, len(droppable))))
        return chosen

    def create_item(self, name: str) -> Item:
        data = ITEM_NAME_TO_ITEM.get(name)
        if data:
            cls = data.classification
            # A PLANT's classification is a per-slot question: which plants are
            # progression depends on this slot's cheap-attacker draw and on
            # which worlds it enabled. Decided here rather than in items.py
            # because PLANT_ITEMS is a module-level list shared by every slot in
            # the multiworld -- stamping a per-slot classification onto it would
            # leak between players.
            #
            # Both directions matter. Promoting is what keeps a named plant
            # satisfiable at all; demoting is what stops an Egypt-only seed
            # carrying 13 entry plants and 36 attackers as progression for rules
            # it never built, which is what left it no room for filler.
            #
            # Only plants are touched. Everything else keeps the static
            # classification it was defined with.
            if name in PLANT_NAMES:
                progression = self._progression_plants
                if progression is None:
                    progression = slot_progression_plants(self)
                cls = (ItemClassification.progression
                       if name in progression
                       else ItemClassification.useful)
            return PvZ2Item(name, cls, data.code, self.player)
        return PvZ2Item(name, ItemClassification.filler, None, self.player)

    def get_filler_item_name(self) -> str:
        # Backfills pool slots emptied by mechanisms outside create_items()
        # (e.g. start_inventory_from_pool) -- without this, AP has nothing to
        # call to replace a removed item, leaving that pool slot permanently
        # short and causing "more locations than items" fill failures.
        return self.random.choice(FILLER_POOL).name

    def kept_stretches(self, world_name: str):
        """The stretch suffixes this slot builds for `world_name`.

        One place, because regions.py, world_gates and the unlock count must
        agree: a region built for a stretch the pool ships no unlock for is a
        region nothing can open.
        """
        return stretches_kept(world_name, self.options.goal_type.value,
                              bool(self.options.include_levels_past_goal))

    def active_locations(self) -> List[PvZ2LocationData]:
        """Locations actually built for this slot's options."""
        return compute_active_locations(bool(self.options.shopsanity),
                                        self.enabled_regions,
                                        bool(self.options.include_side_paths),
                                        bool(self.options.include_danger_rooms),
                                        self.options.goal_type.value,
                                        bool(self.options.include_levels_past_goal))

    def goal_locations(self) -> List[str]:
        """This slot's goal levels, one per world it built.

        Every caller has to agree: the McGuffins are placed here, the clamp on
        worlds_required counts these, and the pool is sized around them.
        """
        return goal_locations_for(self.options.goal_type.value,
                                  self.enabled_regions)

    def goal_item_name(self) -> str:
        """The McGuffin this seed's goal type ships."""
        return goal_item_name(self.options.goal_type.value)

    def create_items(self) -> None:
        # One McGuffin locked onto each goal level, placed before the pool is
        # built because those locations are no longer fillable -- the pool has
        # to be that much smaller or fill has more items than places to put
        # them.
        goal_locs = self.goal_locations()
        goal_item = self.goal_item_name()
        for loc_name in goal_locs:
            self.multiworld.get_location(loc_name, self.player)                 .place_locked_item(self.create_item(goal_item))
        pool = create_item_pool(
            self, len(self.active_locations()) - len(goal_locs))
        self.multiworld.itempool += pool

    def create_regions(self) -> None:
        build_regions(self)

    def set_rules(self) -> None:
        apply_rules(self)

    def pre_fill(self) -> None:
        place_strong_plants(self)

    def world_gates(self) -> Dict[str, Any]:
        """The stretch each world's levels are behind, for the client.

        The client enforces these: a level cannot be STARTED until enough
        copies of that world's progressive unlock have arrived. For most
        worlds that is one for the opening (the unlock that replaced the World
        Key), two for the middle stretch and three for the last; Ancient Egypt
        opens with none and so wants one and two.

        Only stretches that need an unlock are sent. Ancient Egypt's opening
        and its egypt6 checkpoint need none -- that checkpoint is a logic
        requirement, a sun producer, and the client must not refuse to start
        those levels over it.

        Location names rather than game level ids, because the client already
        holds that map (LOC_LEVELS) and duplicating it here is exactly the kind
        of second copy that drifts. regions.py cuts the same worlds with the
        same call, so the gate a player meets and the gate fill reasoned about
        cannot disagree.
        """
        active = self.active_locations()
        gates: Dict[str, Any] = {}
        for world_name in sorted(self.enabled_worlds):
            names = [l.name for l in active
                     if l.region in WORLD_REGIONS[world_name]]
            if len(names) < len(WORLD_STRETCHES) * 2:
                continue  # too small to cut, same test regions.py makes
            # Cut from the world's FULL level list and keep only this slot's
            # stretches -- exactly what regions.py does, and for the same
            # reason. Cutting from the trimmed `names` instead re-derives the
            # milestones from whatever survived, which for the two worlds with
            # no milestone to cut on (Aerial Fortress has neither marker,
            # Kongfu Temple has no Zomboss) lands the fallback cuts somewhere
            # else entirely: 7 to 10 of their levels end up in a different
            # stretch here than regions.py put them in.
            #
            # THAT DISAGREEMENT IS AN UNWINNABLE SEED, not a cosmetic one. This
            # table is what the client refuses level starts on; regions.py is
            # what fill reasons about. If they differ, fill places progression
            # in a level the player cannot start. gen_test cross-checks the two
            # on a TRIMMED seed for precisely this.
            parts = world_stretches(
                [l.name for l in ALL_LOCATIONS
                 if l.region in WORLD_REGIONS[world_name]
                 and l.name not in UNREACHABLE_LOCATIONS],
                EGYPT_SUN_CUT if world_name == "Ancient Egypt" else None)
            suffixes = self.kept_stretches(world_name)
            built = {l.name for l in active}
            # Keyed by how many unlocks the stretch needs, so a stretch that
            # needs none is simply absent. Ancient Egypt's " Early" (egypt6-8)
            # is the case that matters: it is gated on a sun producer, which is
            # logic only, and the client must not refuse to start those levels.
            locked = {}
            for idx, part in enumerate(parts):
                if idx >= len(suffixes):
                    break  # past this slot's goal cut; not built, so not gated
                need = progressive_need(world_name, suffixes[idx])
                if need:
                    locked.setdefault(need, []).extend(
                        [n for n in part if n in built])
            if not locked:
                continue
            gates[world_name] = {
                "item": progressive_item_name(world_name),
                "stretches": [locked.get(n, []) for n in
                              range(1, max(locked) + 1)],
            }
        return gates

    @classmethod
    def _order_useful_plants(cls, multiworld) -> None:
        """Weak useful plants into early spheres, strong ones late, across the
        whole multiworld. See plant_order.py for why this cannot change logic."""
        worlds = [w for w in multiworld.worlds.values()
                  if isinstance(w, cls) and w.options.useful_plant_order.value]
        if not worlds or not plant_order.strength_scores():
            return
        sphere_of = plant_order.sphere_index(multiworld)
        filled = list(multiworld.get_filled_locations())
        for w in worlds:
            mode = w.options.useful_plant_order.current_key
            moved = plant_order.order_player(w.player, sphere_of, filled, mode,
                                             w.random, multiworld.state)
            logging.debug("PvZ2 player %s: useful plant order moved %d items", w.player, moved)

    # After progression balancing where the host has that stage, since
    # balancing swaps non-progression items later; older hosts only have
    # post_fill, which runs before balancing.
    if hasattr(World, "finalize_multiworld"):
        stage_finalize_multiworld = _order_useful_plants
    else:
        stage_post_fill = _order_useful_plants

    def fill_slot_data(self) -> Dict[str, Any]:
        goal_locs = self.goal_locations()
        # Must match the clamp in rules.py's goal_rule, or the client holds
        # the run to a stricter (unreachable) threshold than the
        # generation-time rule actually requires.
        req = min(self.options.worlds_required.value, len(goal_locs))
        slot = {
            "death_link":      bool(self.options.death_link),
            "game_version":    "0.8.x",
            "goal_type":       self.options.goal_type.current_key,
            "worlds_required": req,
            # One per world in this seed. Checking worlds_required of them is
            # the win, and the client sends the StatusUpdate off this list.
            "goal_locations":  goal_locs,
            # The McGuffin sitting on each of those levels, and what the win
            # actually counts. A client too old to know the field falls back to
            # counting goal LOCATIONS, which is what those seeds did.
            "goal_item":       self.goal_item_name(),
            "goal_item_plural": GOAL_ITEM_PLURALS.get(self.goal_item_name(),
                                                      self.goal_item_name()),
            "victory_locations": VICTORY_LOC_NAMES,
            # Modern Day is gated on its key again, and the run no longer ends
            # on one Modern Day level. A client built before 2026-08-23 does
            # not know that: it would hold Modern Day shut behind the goal
            # count and wait for the level below to end the run. So the flag is
            # what a NEW client reads, and modern_day_victory stays in
            # slot_data so an OLD client still has something to finish on.
            "modern_day_keyed":   True,
            # Which levels are behind a progressive world unlock, and how many
            # copies each needs. The client refuses to start one it does not
            # have the unlocks for; seeds generated before 2026-08-23 send no
            # such key and the client leaves every level playable, which is how
            # they always were.
            "world_gates":        self.world_gates(),
            "modern_day_victory": MODERN_DAY_VICTORY_LOCS[
                self.options.modern_day_victory.value],
            "skip_tutorial":     bool(self.options.skip_tutorial),
            # The client needs this because location_name_to_id is static and
            # always contains the shop entries, so their presence there says
            # nothing about whether this slot actually has them.
            "shopsanity":        bool(self.options.shopsanity),
            # With this on the client withholds every permanent upgrade until
            # its item arrives. Seeds generated before the option existed have
            # no key here at all, and the client reads a missing key as off --
            # which is what keeps their upgrades working as they always did.
            "shuffle_upgrades":  bool(self.options.shuffle_upgrades),
            # Item name -> the codenames it grants, in order. The client
            # grants the first N after receiving N copies, which is what makes
            # the progressive items work. Sent rather than duplicated in the
            # client so the two cannot drift.
            "upgrade_items":     UPGRADE_ITEM_TO_CNS,
            "randomize_conveyor": bool(self.options.randomize_conveyor_plants),
            # Per-slot seed for the client's conveyor roll. Generated here so
            # the belt is reproducible for this slot and differs between
            # slots, rather than every player on one seed seeing the same
            # plants. The client folds the level's own plant list into it, so
            # each level rolls differently and a retry is not a reroll.
            "conveyor_seed":     self.random.getrandbits(32),
            # [user, 2026-11-01] Torchwood out of the attacker swap group, and a
            # belt slot that deals damage only trades for one that does. The
            # client reads a missing key as off, so older seeds keep their belts.
            "conveyor_damage_rule": 1,
            "shuffle_zombies":   bool(self.options.shuffle_zombies),
            # The swap tiers, sent rather than duplicated in the client so the
            # two cannot drift. Each tier is a set of zombies the game itself
            # prices the same (see zombie_data for the derivation); the client
            # trades a zombie only for another in its own list, which is what
            # keeps a level's difficulty and every world's threat footprint
            # intact. ~6KB, and only sent when the option is on.
            "zombie_tiers":      (ZOMBIE_TIERS
                                  if self.options.shuffle_zombies else {}),
            # Effective HP per tiered zombie, for the client's per-level
            # budget guard: it weighs a level's whole roster before and after
            # a shuffle and re-rolls if the total moved too far. Sent rather
            # than duplicated in the client for the same reason the tiers are.
            # ~4KB, and only sent when the option is on.
            #
            # A client that does not find this key skips the guard and takes
            # its first roll, which is what every client before the guard
            # existed did.
            "zombie_hp":         (ZOMBIE_HP
                                  if self.options.shuffle_zombies else {}),
            # Per-slot seed for the client's zombie roll, for the same reason
            # conveyor_seed exists: the belt and the waves should differ
            # between slots on one seed, and the client folds the level's own
            # zombie list into it so each level rolls differently and a retry
            # is not a reroll. Drawn in generate_early, where generation can
            # use it too.
            "zombie_seed":       self.zombie_seed,
            # The budget zombie roll (experimental). A client that does not
            # find these runs the tier shuffle, which is what every seed before
            # them used. Also read back by Universal Tracker.
            "zombie_budget_roll": bool(self.budget_mode),
            "travelling_dinos":  bool(self.budget_mode and self.options.travelling_dinos),
            # The tables the client rebuilds the roll from (~20KB), only in
            # budget mode. See budget_logic.client_tables.
            "zombie_budget":     (budget_logic.client_tables(self)
                                  if self.budget_mode else {}),
            # Informational for now -- worlds left out simply never receive a
            # key, which is what keeps them locked. Sorted so the value is
            # stable for a given seed rather than varying with set order.
            #
            # ALSO what Universal Tracker rebuilds this seed's regions from:
            # with world_count trimming a whitelist (or waiving it), which
            # worlds a slot got is a ROLL, and a tracker that re-rolls it shows
            # the wrong worlds in logic. See interpret_slot_data.
            "enabled_worlds":    sorted(self.enabled_worlds),
            # ── For Universal Tracker ────────────────────────────────────────
            # The rest of what generation ROLLED, so UT reproduces THIS slot
            # rather than a fresh one. The injected client ignores all of it,
            # and a seed predating these keys leaves UT on its own local roll,
            # which is what it always had.
            #
            # The plants the run was handed. Precollected, so they are also the
            # plants the pool does not contain.
            "granted_plants":    list(self.starting_plants),
            # This slot's cheap-attacker and Jester draws. The attacker half of
            # the Egypt 6 gate was dropped on 2026-08-25 so no rule names those
            # today, but both draws decide which plants create_item promotes to
            # progression -- and an item a tracker believes is merely `useful`
            # is invisible to its logic entirely.
            "logic_attackers":   sorted(self.logic_attackers),
            "logic_jesters":     sorted(self.logic_jesters),
            # ...and this slot's plant-power ladder, for the same reason: these
            # are the plants the power rules promote to progression. A list of
            # lists rather than a flat list because the order pairs each group
            # with its rung. Empty when plant_power_logic is off, and absent
            # altogether from a seed generated before it existed -- a tracker
            # reading either draws nothing and sees no power requirement, which
            # is what those seeds have.
            "logic_power_plants": [list(group) for group in self.logic_power_plants],
            # The budget roll's Jester class-power draw, same reason. Empty
            # outside budget mode.
            "logic_jester_power": list(self.logic_jester_power),
            # ...and its per-sun-budget power draws, as [budget, [plants]].
            "logic_budget_power": [[budget, list(group)]
                                   for budget, group in self.logic_budget_power],
            # The plants the loadout rules may name (power_logic.select), so a
            # tracker builds the same rules. null when plant_power_logic is off;
            # absent from older seeds, which name every passing loadout.
            "logic_power_selection": (sorted(self.power_selection)
                                      if self.power_selection is not None else None),
            # Whether power rules exist at all, for a tracker with no YAML.
            # Absent from older seeds, where the tracker infers it from the two
            # draws above. The client ignores it.
            "plant_power_logic": bool(self.options.plant_power_logic),
            # The options that decide which locations exist. goal_type,
            # shopsanity, worlds_required and skip_tutorial are above already;
            # these three were client-irrelevant and so were never sent. UT is
            # routinely run WITHOUT the player's YAML, in which case its options
            # are the defaults and it builds a different location set.
            "include_side_paths":       bool(self.options.include_side_paths),
            "include_danger_rooms":     bool(self.options.include_danger_rooms),
            "include_levels_past_goal": bool(self.options.include_levels_past_goal),
        }
        # The belt guard's pick per conveyor level: which reroll of the belt
        # (belt_roll) the client deals, -1 for the belt as shipped. Computed
        # after conveyor_seed is drawn above and consumes no RNG. A client
        # without this key, or a level without an entry, rolls attempt 0, the
        # client's own roll, which is what every seed before the guard did.
        if slot["randomize_conveyor"]:
            slot["belt_attempts"] = belt_guard.attempts(self, slot["conveyor_seed"])
        return slot
