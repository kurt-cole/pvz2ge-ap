"""
PvZ2 Gardendless — access rules.

All logic is expressed through the worlds.generic.Rules rule-builder helpers
(set_rule / add_rule) rather than by assigning access_rule directly, so rules
compose predictably and stay consistent with the rest of Archipelago.
"""

from typing import TYPE_CHECKING, Dict, List

from worlds.generic.Rules import add_item_rule, add_rule, forbid_items_for_player, set_rule

from .constants import (
    slot_entry_groups, slot_stretch_groups,
    STRETCH_ENTRY_PLANTS, stretch_suffixes,
    CHEAP_ATTACKER_PLANTS, DANGER_ROOM_UNLOCK, EGYPT_STRETCH_PLANTS,
    KEYED_WORLDS, SHOP_REGION, SIDE_PATH_REGIONS, STRETCH_PLANTS, SUN_PRODUCER_PLANTS,
    WORLD_ENTRY_PLANTS, WORLD_REGIONS, gem_grant_regions, is_early_region,
    plants_clearing,
    progressive_item_name, progressive_need, stretch_suffixes,
)
from .plant_data import LEVEL_REQUIRED_DPS
from .items import GEM_GRANT
from . import budget_logic, power_logic
from .locations import SHOP_LOC_UNLOCK, goal_locations_for, level_predecessors

if TYPE_CHECKING:
    from . import PvZ2GardendlessWorld


def set_rules(world: "PvZ2GardendlessWorld") -> None:
    player = world.player
    multiworld = world.multiworld

    # "By Egypt level 6 you are expected to have a sun producing plant",
    # expressed as a rule -- and the reason a sun producer is guaranteed to be
    # findable at the start of a run rather than merely likely. egypt1-5 are
    # what sphere 1 is made of; every way out of it wants a sun producer, and
    # for Egypt itself that way out is egypt6.
    #
    # It applies to all three of Egypt's later stretches, not only the first:
    # a rule that stopped applying deeper in would let a player who lost their
    # sun producer walk into egypt26.
    #
    # Egypt has no key, so without this its stretches would be gated on the
    # progressive unlock alone. The other worlds' entrances carry the same
    # requirement (below); between them, nothing in any seed opens without a
    # sun producer.
    # A SUN PRODUCER, AND NOTHING ELSE. The attacker half was dropped on
    # 2026-08-25 because it was provably vacuous AND actively harmful.
    #
    # Vacuous: generate_early precollects a STARTER_PLANT, that list is a subset
    # of the cheap attackers, and the starter is forced into the slot's drawn
    # ten. So has_any(attackers) was true from sphere 0 in every seed ever
    # generated. It never gated anything for a player.
    #
    # Harmful: a precollected item is invisible to anything that models only
    # RECEIVED items, which is what a tracker does. Universal Tracker therefore
    # read the attacker half as unmet and went looking for another member of the
    # drawn ten -- and in 11 of 40 measured Egypt-only world_key seeds the pool
    # contains no cheap attacker at all, so it named an item the seed cannot
    # contain, showed egypt6-8 out of logic while the player held the plant that
    # opens them, and never entered GO mode. Kurt hit exactly that.
    #
    # STARTER_PLANTS keeps its own job unchanged: the client blocks every
    # AP-managed plant until it arrives, so the guarantee is what stops a run
    # beginning with nothing placeable. That is a gameplay guarantee, not a
    # logic requirement, and it should not be written as one.
    #
    # world.logic_attackers is still DRAWN in generate_early and is deliberately
    # left unread here rather than deleted -- removing the draw would consume a
    # different number of values from the slot RNG and shift every later draw,
    # changing the starter and the Jester counter for a given seed.

    def has_sun_and_attacker(state):
        return state.has_any(SUN_PRODUCER_PLANTS, player)

    for suffix in EGYPT_STRETCH_PLANTS:
        name = f"Enter Ancient Egypt{suffix}"
        try:
            entrance = multiworld.get_entrance(name, player)
        except KeyError:
            continue  # Egypt too small to cut, which no real seed produces
        # The sun rule and nothing else. Egypt's stretches used to add a plant
        # count (3, then 6) on top; those went with every other plant
        # requirement, so all three of its gated stretches now ask the same
        # thing, and what escalates through the world is the unlocks.
        set_rule(entrance, has_sun_and_attacker)

    # Keyed main worlds — accessible once the FIRST of that world's progressive
    # unlocks is held. That item replaced the world's Key on 2026-08-23; the
    # rule below is the same shape the key rule was, and the second and third
    # copies open the world's later stretches further down.
    #
    # Worlds this seed left out have no entrance to rule on (regions.py skips
    # them) and no unlocks in the pool, so they stay shut with nothing behind
    # them.
    for w in KEYED_WORLDS:
        if w not in world.enabled_worlds:
            continue
        set_rule(multiworld.get_entrance(f"Enter {w}", player),
                 lambda state, i=progressive_item_name(w),
                 n=progressive_need(w, ""): state.has(i, player, n))

    # EVERY WORLD BUT ANCIENT EGYPT ALSO WANTS A SUN PRODUCER, restored on
    # 2026-08-23. Ancient Egypt is excluded because it has no entrance to rule
    # on -- regions.py connects it to Tutorial unnamed, on purpose -- and it
    # asks for one at its egypt6 checkpoint instead.
    #
    # THIS IS WHAT MAKES A SUN PRODUCER STRUCTURALLY GUARANTEED, which the
    # apworld went without between 2026-08-23 and today. Sphere 1 is the
    # tutorial plus egypt1-5, and now every single way out of it runs through a
    # sun producer: Egypt's own checkpoint at egypt6, and every other world's
    # entrance. So fill cannot bury all five -- it has to place one in sphere 1
    # or the seed never opens at all. Without this a player could hold
    # Progressive Jurassic Marsh and 16 levels of dinosaurs with no sun.
    #
    # It also means a world unlock on its own now opens NOTHING. That is the
    # strongest statement sphere_test can make about what leaves sphere 1, and
    # it is the one it makes.
    #
    # Logic only, like the entry plants below: no plant requirement reaches
    # slot_data's world_gates, so the client still lets those levels start.
    #
    # Safe from being satisfied for free: starting_plants never grants a sun
    # producer, precisely so this rule cannot go vacuous, and the item-pool
    # floor always keeps one sun producer however small the seed.
    for w in KEYED_WORLDS:
        if w not in world.enabled_worlds:
            continue
        add_rule(multiworld.get_entrance(f"Enter {w}", player),
                 lambda state: state.has_any(SUN_PRODUCER_PLANTS, player))

    # Four worlds want a plant of their own on top of that unlock, restored on
    # 2026-08-23: Lily Pad for Big Wave Beach, Blover for Far Future,
    # Perfume-shroom for Jurassic Marsh, and something the Jester cannot turn
    # round for Dark Ages. So Big Wave Beach 1 is in logic on Lily Pad AND one
    # Progressive Big Wave Beach, not on the unlock alone.
    #
    # add_rule, not set_rule: this stacks onto the unlock requirement set just
    # above rather than replacing it, and stacks again per requirement list, so
    # a world can ask for more than one thing at once (none does today).
    #
    # It goes on the world's ENTRANCE and nothing else. regions.py chains the
    # stretches -- Enter <W> Mid hangs off <W>, not off Tutorial -- so a rule
    # here is inherited by every stretch of that world for free, and repeating
    # it per stretch would only evaluate the same has_any three times.
    #
    # LOGIC ONLY, deliberately. Unlike the unlocks these never reach slot_data's
    # world_gates and the client will happily start the level, exactly as with
    # Ancient Egypt's egypt6 checkpoint. What they change is where fill may hide
    # things and what a tracker calls reachable.
    #
    # STRETCH_PLANTS is still dormant beside WORLD_ENTRY_PLANTS in constants.py:
    # what came back is the per-world plant, not the per-stretch plant COUNT
    # that made a tracker show dino1-16 shut while the player held Progressive
    # Jurassic Marsh.
    # A stretch of a world can ask for a plant of its own, on top of whatever
    # its world entrance already wants. Ancient Egypt and Dark Ages want Grave
    # Buster for everything past their World Key level -- " Mid" is key ->
    # Zomboss and " Late" is Zomboss -> final level, which is where the
    # tombstones get thick.
    #
    # On the STRETCH entrance, not the world's: regions.py chains the stretches,
    # so a rule on "Enter <W> Mid" is inherited by " Late" for free and one on
    # the world entrance would gate the opening too.
    #
    # add_rule, so it stacks onto the unlock requirement rather than replacing
    # it. Scoped twice over: to worlds this seed enabled, and to stretches it
    # actually built -- under the world_key goal a world ends at its World Key
    # level, so " Mid" does not exist and there is nothing to hang this on.
    for w in STRETCH_ENTRY_PLANTS:
        if w not in world.enabled_worlds:
            continue
        for suffix in stretch_suffixes(w):
            for group in slot_stretch_groups(world, w, suffix):
                try:
                    entrance = multiworld.get_entrance(f"Enter {w}{suffix}", player)
                except KeyError:
                    # The stretch was not built -- too few locations to cut, or
                    # trimmed away by the goal. Nothing to gate.
                    continue
                add_rule(entrance,
                         lambda state, g=group: state.has_any(g, player))

    for w in WORLD_ENTRY_PLANTS:
        if w not in world.enabled_worlds:
            continue  # not in this seed: no entrance to rule on
        # Not WORLD_ENTRY_PLANTS[w] directly: the Jester group is 42 plants and
        # this slot named only the one it drew. items.py and the pool floor call
        # the same helper, so all three agree on that plant.
        requirements = slot_entry_groups(world, w)
        try:
            entrance = multiworld.get_entrance(f"Enter {w}", player)
        except KeyError:
            # Ancient Egypt is the only world with no entrance, and it is not in
            # the table. Anything else reaching here is a world that names entry
            # plants and has nowhere to hang them, which would read as gated and
            # be wide open -- so it raises rather than skipping quietly.
            raise ValueError(
                f"{w} names entry plants but has no entrance to rule on") from None
        for group in requirements:
            add_rule(entrance,
                     lambda state, g=group: state.has_any(g, player))

    # ...and every stretch, in every world, needs that world's progressive
    # unlock: one copy for the middle stretch, two for the last. This is the
    # gate the CLIENT enforces as well (see slot_data's world_gates and the
    # goToLevel hook) -- unlike the plant counts, which are logic only, a
    # player really cannot start Ancient Egypt 9 without the first of these.
    #
    # add_rule, so it stacks with the plant requirements rather than replacing
    # them: a stretch wants both.
    for w in sorted(world.enabled_worlds):
        item_name = progressive_item_name(w)
        for suffix in stretch_suffixes(w)[1:]:
            count = progressive_need(w, suffix)
            if not count:
                continue  # Ancient Egypt's " Early": a checkpoint, not a stretch
            try:
                entrance = multiworld.get_entrance(f"Enter {w}{suffix}", player)
            except KeyError:
                continue
            add_rule(entrance,
                     lambda state, i=item_name, n=count: state.has(i, player, n))

    # Danger Rooms — playable only once the level that unlocks the room has
    # been beaten. In the game a room's map node reads its own level progress,
    # which starts at locked and is raised by exactly one thing: finishing the
    # level whose FirstRewardParam names that room's trophy (see
    # DANGER_ROOM_UNLOCK for the derivation). "Beat that level" is "reach that
    # location" here, so the rule is the unlock location's own reachability.
    #
    # The rooms sit in whatever stretch of their world their position in
    # locations.py put them, which for most of them is already at or past the
    # unlock level and makes this a no-op. It bites on the five rooms that lead
    # their world's location list -- iceage/lostcity/kongfu/eighties/dino
    # _dangerroom -- which landed in their world's OPENING stretch while the
    # game does not unlock them until level 14-20. Those were reachable in
    # logic from the moment the world's key turned up, so fill could bury a
    # world key or a gated plant in a room the player cannot enter yet.
    #
    # Resolved to Location objects once, as with the Modern Day goals below:
    # this is evaluated on every sweep and Location.can_reach is what a
    # by-name lookup ends up calling anyway. No register_indirect_condition is
    # needed -- that is for entrances, and these are location rules, so nothing
    # about which REGIONS are reachable depends on them.
    danger_rooms = []
    for room_name, unlock_name in DANGER_ROOM_UNLOCK.items():
        try:
            room = multiworld.get_location(room_name, player)
        except KeyError:
            continue  # include_danger_rooms off, or this world is not in the seed
        # The unlock level is an ordinary level in the same world as its room,
        # so if the room was built this cannot miss. Left to raise if it ever
        # does: a silently ungated room looks exactly like a working one.
        unlock = multiworld.get_location(unlock_name, player)
        add_rule(room, lambda state, u=unlock: u.can_reach(state))
        danger_rooms.append(room)

    # Shop checks wait for the card to reach the shelf. The Shop region only
    # models the store BUTTON, which the game grows once egypt6 is cleared;
    # the shelf itself fills in over the whole run, because readCommodity
    # destroys a card whose UnlockLevel is not cleared yet:
    #
    #   getPlantProgressByID(id).progress > 0 ||
    #   (UnlockLevel && getLevelProgressByID(UnlockLevel).progress < 3)
    #
    # So 29 of the 39 checks were in logic from Egypt 6 while the game does not
    # put them on sale until Modern Day 14, Aerial Fortress 31, Kongfu 38 and so
    # on -- fill could bury a key behind a purchase that cannot be made for
    # another ten worlds. Same rule shape as the Danger Rooms above, and the
    # same reason no indirect condition is needed: it is a location rule, so no
    # region's reachability turns on it.
    #
    # The other ten cards carry no UnlockLevel and stay on the Shop region's
    # own gate. Cards whose world this seed left out are not built at all --
    # active_locations drops them, since nothing could ever clear their level.
    shop_gated = []
    for loc_name, unlock_name in SHOP_LOC_UNLOCK.items():
        try:
            shop_loc = multiworld.get_location(loc_name, player)
        except KeyError:
            continue  # shopsanity off, or this card's world is not in the seed
        # active_locations only keeps the card when its unlock level's world is
        # in the seed, so this cannot miss. Left to raise if it ever does: an
        # ungated card looks exactly like a working one.
        unlock = multiworld.get_location(unlock_name, player)
        add_rule(shop_loc, lambda state, u=unlock: u.can_reach(state))
        shop_gated.append(shop_loc)

    # The ungated cards (the five upgrades) still need egypt6 BEATEN, not just
    # its stretch entered. The Shop region only inherits " Early"'s entrance
    # rule, while egypt6 itself carries location rules on top (plant power, and
    # what it carries from egypt1-5), so the region gate alone put these in
    # logic before the store button can exist.
    store_unlock = multiworld.get_location("egypt6", player)
    for shop_loc in multiworld.get_region(SHOP_REGION, player).locations:
        if shop_loc.name not in SHOP_LOC_UNLOCK:
            add_rule(shop_loc, lambda state, u=store_unlock: u.can_reach(state))

    # PLANT POWER -- the lawn has to be able to kill what the level sends.
    #
    # One rule per level the player brings their own plants to: hold an attacker
    # whose lawn's worth of damage per second reaches what that level's waves
    # need. Both numbers come from the game's own tables, and the derivation is
    # in plant_data.py.
    #
    # This is the hole it closes. Every other requirement in this file is about
    # ACCESS -- an unlock, a key, a plant that answers a specific mechanic -- and
    # none of them says anything about whether the plants in logic can win. A
    # seed could therefore put Ancient Egypt 3 in logic while the only attacker
    # the player had was Electric Blueberry, one 150-sun plant that fires every
    # 45 seconds, and call that a solvable seed. Kurt hit exactly that.
    #
    # ON THE LOCATION, not the region or the entrance. The requirement is
    # per-LEVEL and it does not rise monotonically through a world -- Ancient
    # Egypt 13 needs less than Ancient Egypt 3 does -- so there is nothing for a
    # region rule to say. A location rule also needs no
    # register_indirect_condition, for the same reason the Danger Room and shop
    # rules above do not: no region's reachability turns on it.
    #
    # THE RULE NAMES EVERY PLANT THAT CLEARS THE LEVEL, 12 to 73 of them, and
    # every one is promoted to progression (budget_logic.power_rule_plants).
    # Promoting only the drawn ladder did not give the player and tracker every
    # option: AP never counts a useful item toward a rule, so logic ignored
    # every undrawn plant, the starter included. The ladder is still drawn, as
    # the pool floor.
    #
    # Keyed off the drawn ladder rather than off the option, so that Universal
    # Tracker follows the SEED: a seed generated with the option on sends its
    # ladder, and a tracker whose own YAML says otherwise still gates the same
    # levels. An empty ladder means the seed had the option off, and nothing
    # here applies.
    # Every per-level requirement, as ("group", names) for has_any over plant
    # names or ("loadout", packed triples) for the loadout simulation
    # (power_logic.py, POWER_SIM.md). Both kinds are carried down the level order
    # below.
    level_reqs: Dict[str, List[tuple]] = {}

    def need(name, kind, members):
        level_reqs.setdefault(name, []).append((kind, frozenset(members)))

    if world.logic_power_plants and power_logic.available():
        # The loadout simulation: some held (producer, attacker, utility) passes
        # the level at its rolled HP. A level the offline table does not cover
        # (side paths, preset and conveyor levels) has no power rule.
        for loc_data in world.active_locations():
            req = power_logic.level_requirement(world, loc_data.name)
            if req:
                need(loc_data.name, "loadout", req)
            for group in power_logic.nullifier_groups(world, loc_data.name):
                need(loc_data.name, "group", group)
    elif world.logic_power_plants:
        # The lawn-DPS model, for a checkout without the offline table.
        answers = {}
        for loc_data in world.active_locations():
            dps = budget_logic.power_need(world, loc_data.name)
            if dps is None:
                continue
            if dps not in answers:
                answers[dps] = budget_logic.plants_clearing_at(*dps)
            if answers[dps]:
                need(loc_data.name, "group", budget_logic.sky_live(loc_data.name, answers[dps]))

    # HAZARD COUNTERS, under the budget zombie roll. The level's own roll says
    # which hazards it fields, so the counter goes on that level's location,
    # the same footing as the power rule above. See budget_logic.py for what
    # each hazard asks. In every other mode only the Parasol Zombie rule, read
    # from the vanilla rosters.
    for loc_name, groups in budget_logic.slot_level_hazard_groups(world).items():
        for group in groups:
            need(loc_name, "group", group)

    # LEVEL ORDER [user]: each level depends on beating the one before it in its
    # world, so it carries every requirement its predecessors have. Without
    # this, egypt4 and egypt5 read as in logic while egypt2 and egypt3 did not.
    # Carried as data rather than as can_reach() on the previous location: a
    # chain of can_reach calls re-walks the whole world on every sweep. Within a
    # kind, a requirement whose members are a superset of another's is implied
    # by it and dropped. Region rules need no carrying: a stretch is only entered
    # from the stretch before it. See level_predecessors for "before".
    built = {loc.name for loc in world.active_locations()}
    preds = level_predecessors(built)
    carried: Dict[str, frozenset] = {}

    def carried_reqs(name: str) -> frozenset:
        chain = []
        while name and name not in carried:
            chain.append(name)
            name = preds.get(name)
        acc = carried.get(name, frozenset()) if name else frozenset()
        for n in reversed(chain):
            acc = acc | frozenset(level_reqs.get(n, ()))
            carried[n] = acc
        return acc

    shapes: Dict[frozenset, "power_logic.RuleShape"] = {}
    for name in sorted(built):
        reqs = carried_reqs(name)
        if not reqs:
            continue
        kept = []
        for kind in ("group", "loadout"):
            sets = sorted((m for k, m in reqs if k == kind), key=len)
            kept += [(kind, m) for i, m in enumerate(sets)
                     if not any(o <= m for o in sets[:i])]
        try:
            location = multiworld.get_location(name, player)
        except KeyError:
            continue  # not built in this seed
        for kind, members in kept:
            if kind == "group":
                add_rule(location,
                         lambda state, g=tuple(sorted(members)): state.has_any(g, player))
            else:
                if members not in shapes:
                    shapes[members] = power_logic.RuleShape(members)
                add_rule(location,
                         lambda state, r=shapes[members]: r.passes(state, player))

    # Keys out of the late stretches, when the option asks for it. This is an
    # item rule rather than an access rule: it does not change what any
    # location requires, only what fill is allowed to put there.
    #
    # Without it a key can sit behind another world's key AND that world's
    # mid-stretch plant count, so the chain to the last key runs long. Opening
    # a world costs only its key, so restricting keys to early regions makes
    # them chain through world openings and stay shallow.
    #
    # Every key name is forbidden, including this seed's disabled worlds and
    # Modern Day: neither is in the pool, so naming them costs nothing and the
    # set does not have to track which worlds the seed kept.
    # A side path is named neither " Mid" nor " Late", so is_early_region reads
    # every one of them as early. That was true when they all hung off their
    # world's opening; regions.py now hangs each one off the stretch holding the
    # level that reveals it, so Ice Bloom sits behind Big Wave Beach 40 while
    # still answering "early" by name. Resolve a side path to whatever it
    # actually hangs off and judge that instead, following the chain for Hot
    # Date, which hangs off another side path.
    side_paths = set(SIDE_PATH_REGIONS)

    def effective_region(name: str) -> str:
        seen = set()
        while name in side_paths and name not in seen:
            seen.add(name)
            try:
                name = multiworld.get_entrance(f"Enter {name}",
                                               player).parent_region.name
            except KeyError:
                break  # not built in this seed
        return name

    # STRONG PLANTS OUT OF EARLY REGIONS, under the budget zombie roll [user].
    # The plants budget_logic.strong_plants names (a hand-picked attacker list
    # and support list) can carry most of the game, so finding one in an
    # opening stretch flattens the run. An item rule, like
    # early_world_keys: it changes where fill may put these, not what any
    # location requires. The Danger Rooms and not-yet-stocked shop cards are
    # late checks whatever their region is called, so they stay allowed.
    #
    # Skipped when the seed has too few late places to hold them: an Egypt-only
    # world_key seed has no late region at all, and an item with nowhere legal
    # to go fails fill outright. Twice the plant count leaves the other item
    # rules room.
    #
    # The rule alone is not enough: place_strong_plants (pre_fill) also puts
    # the plants into those late places before the main fill runs. See there.
    strong = budget_logic.strong_plants(world)
    world.strong_late_locations = []
    if strong:
        late_ok = set(danger_rooms) | set(shop_gated)
        early_locs, late_locs = [], []
        for region in multiworld.get_regions(player):
            early = is_early_region(effective_region(region.name))
            for location in region.locations:
                if location.item is not None:
                    continue  # a locked goal McGuffin or the Victory event
                if early and location not in late_ok:
                    early_locs.append(location)
                else:
                    late_locs.append(location)
        if len(late_locs) >= 2 * len(strong):
            for location in early_locs:
                forbid_items_for_player(location, strong, player)
            world.strong_late_locations = late_locs

    if world.options.early_world_keys:
        # The unlocks are the keys now, and all three copies are held to the
        # same rule: the second and third are what open a world's later
        # stretches, so burying one behind another world's endgame is the same
        # problem the option was written for.
        key_names = {progressive_item_name(w) for w in WORLD_REGIONS}

        for region in multiworld.get_regions(player):
            if is_early_region(effective_region(region.name)):
                continue
            for location in region.locations:
                forbid_items_for_player(location, key_names, player)
        # A Danger Room in a world's opening stretch is in an "early" region by
        # name but is not an early CHECK any more: the rule above puts it behind
        # a level 14-20 unlock. Leaving those open would let a key hide there
        # and quietly undo what this option is for.
        for room in danger_rooms:
            forbid_items_for_player(room, key_names, player)
        # Same for a shop card that is not on sale yet: "Shop" is an early
        # region by name, but a card gated on modern31 or sky31 is one of the
        # last checks in the seed.
        for shop_loc in shop_gated:
            forbid_items_for_player(shop_loc, key_names, player)

    # The guaranteed gem grant lands before Ancient Egypt 9. Kurt asked for this
    # directly, and it is what makes the item a fix rather than a lottery: the
    # store opens at egypt6 and its five ungated upgrade cards cost 30 gems
    # apiece, so a grant found in Egypt's endgame arrives after every point it
    # was needed.
    #
    # An item RULE, the same mechanism early_world_keys uses -- it changes what
    # fill may put where, not what any location requires. A rule that instead
    # made shop cards REQUIRE gems would drag affordability into logic, which is
    # deliberately not modelled: currency accrues from play as well as items.
    #
    # Not early_items: that is only a request, and fill warns and places
    # normally when it cannot honour one. This has to hold.
    #
    # Sound because the allowed set is never empty -- Tutorial's four checks and
    # egypt1-5 exist in every seed, Ancient Egypt being always enabled -- and
    # never contested: at most two unlocks share the early regions with it under
    # early_world_keys, against nine locations before the store even opens.
    # Skipped entirely with shopsanity off, where items.py ships no grant to
    # place. Forbidding an item that is not in the pool is harmless but not
    # free: it walks every location in the seed to attach a rule nothing will
    # ever consult.
    if world.options.shopsanity:
        _gem_ok = gem_grant_regions()
        for region in multiworld.get_regions(player):
            if region.name in _gem_ok:
                continue
            for location in region.locations:
                forbid_items_for_player(location, {GEM_GRANT}, player)

    # The win condition — hold worlds_required goal McGuffins.
    #
    # Each goal level carries one (create_items locks it there), so holding N
    # of them means N worlds were completed in whatever sense goal_type picks:
    # that world's World Key level, its Zomboss, or its final level.
    #
    # It used to be a rule counting REACHABLE goal locations. An item does the
    # same job with none of the machinery: fill already knows how to reason
    # about "has N of this item", the multiworld can hint and track it, and the
    # player can see the count in game instead of inferring it. It also stopped
    # needing the local-item rule that used to sit on every goal location --
    # the location is not fillable at all now.
    goal_locs = world.goal_locations()
    goal_item = world.goal_item_name()

    # Clamp: the goal list shrinks with the seed. The zomboss goal has only 11
    # eligible locations to begin with (Kongfu Temple has no Zomboss level),
    # and world_count / enabled_worlds cut it down further, so the option's
    # nominal 1-12 range can ask for more McGuffins than the seed contains --
    # which would make it unwinnable.
    req = min(world.options.worlds_required.value, len(goal_locs))

    # Resolve the goal Locations once, here, rather than by name inside the
    # rule. This rule is re-evaluated constantly during fill and sweeping, and
    # state.can_reach(name, "Location", player) pays a type dispatch plus a
    # name lookup on every goal on every call before it reaches the actual
    # reachability test. Location.can_reach() is what that resolves to anyway.
    goal_locations = [multiworld.get_location(name, player)
                      for name in goal_locs]

    def goal_rule(state, n=req, it=goal_item, locs=goal_locations):
        # Holding them is the win.
        if state.has(it, player, n):
            return True

        # ...and so is being ABLE to hold them. Every McGuffin is locked onto a
        # goal level of this same slot, so a reachable goal level is a McGuffin
        # already earned -- the only step left is walking over and taking it.
        #
        # This half is not redundant, and removing it cost a real regression:
        # a state built from RECEIVED items alone -- which is what an external
        # tracker computes go mode from -- has to sweep the McGuffin off the
        # goal level before Victory reads as open, so Victory landed a whole
        # sphere after the level that grants it. Kurt's Egypt-only seed showed
        # it plainly: egypt8 in sphere 2, Victory in sphere 3, and the tracker
        # calling egypt8 in-logic while refusing to call the run go mode.
        # The old rule counted exactly this and did not lag.
        completed = 0
        left = len(locs)
        for loc in locs:
            # Stop as soon as the answer is settled: once n are reachable the
            # rest cannot change it, and once too few are left to total n the
            # answer is already no.
            if completed >= n:
                return True
            if completed + left < n:
                return False
            if loc.can_reach(state):
                completed += 1
            left -= 1
        return completed >= n

    # On the Victory event rather than on an entrance, so no region has to be
    # invented to hold the win. A location rule needs no
    # register_indirect_condition: the advancement sweep re-runs until it stops
    # collecting, so a rule that depends on other regions is picked up on a
    # later pass. An ENTRANCE rule is what needs the hint, which is why the
    # Modern Day version of this had a register_indirect_condition loop.
    set_rule(multiworld.get_location("Victory", player), goal_rule)

    multiworld.completion_condition[player] = lambda state: state.has("Victory", player)


def place_strong_plants(world: "PvZ2GardendlessWorld") -> None:
    """Put this slot's strong plants into the late places set_rules kept for them.

    pre_fill, so before the main fill. The item rule in set_rules only says
    where they may NOT go; on its own it fails fill on about one seed in five
    under budget mode [Sterlia's Bamboo Shoot report, 2026-11-30]. A world_key
    seed with levels past the goal trimmed has only ~38 late places for 12
    strong plants, and the main fill places items in random order: by the time
    the last strong plant comes up, other progression has taken every late
    place it could use. Placing them first, while those places are still
    free, removes the race; the item rule stays so nothing later (balancing,
    useful_plant_order) can move one into an early region.

    Progression ones go through fill_restrictive against everything else the
    multiworld holds, so each lands where it can be reached without itself.
    The rest are useful plants and only need a late place that takes items
    other than filler.
    """
    late = getattr(world, "strong_late_locations", None)
    if not late:
        return  # not budget mode, or the rule stood down for want of room
    from BaseClasses import LocationProgressType
    from Fill import fill_restrictive

    multiworld, player = world.multiworld, world.player
    strong = budget_logic.strong_plants(world)
    mine = [item for item in multiworld.itempool
            if item.player == player and item.name in strong]
    if not mine:
        return
    for item in mine:
        multiworld.itempool.remove(item)
    spots = [loc for loc in late if loc.item is None
             and loc.progress_type != LocationProgressType.EXCLUDED]
    world.random.shuffle(spots)

    progression = [item for item in mine if item.advancement]
    others = [item for item in mine if not item.advancement]
    if progression:
        # Built after removing them from the pool, so the state holds every
        # other item and none of these.
        state = multiworld.get_all_state(False)
        fill_restrictive(multiworld, state, spots, progression,
                         single_player_placement=True, lock=False,
                         name="PvZ2 strong plants")
    # fill_restrictive takes the places it used out of `spots`.
    spots = [loc for loc in spots if loc.item is None]
    if len(spots) < len(others):
        # Cannot happen while set_rules asks for twice the plant count, but
        # an item left out of the pool would shrink the seed silently.
        multiworld.itempool.extend(others[len(spots):])
        others = others[:len(spots)]
    for item, location in zip(others, spots):
        multiworld.push_item(location, item, collect=False)
