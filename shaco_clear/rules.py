"""Turns the data file into the flat numbers that the simulator reads."""
from __future__ import annotations

from itertools import permutations

from .data import CAMPS, SIDES, DataError, from_base, leg, value


class Kind:
    """One kind of monster, with its resistances already turned into factors."""

    def __init__(self, doc: dict, name: str):
        def get(item):
            return value(doc, name, item)

        items = doc["groups"][name]["items"]
        amp = value(doc, "companion", "damage_factor")
        power = value(doc, "build", "ability_power")
        self.title = doc["groups"][name]["title"]
        self.health = get("health")
        self.toughness = 1 + get("armor") / 100
        self.physical = amp * 100 / (100 + get("armor"))
        self.magic = amp * 100 / (100 + get("magic_resist"))
        self.attack = get("attack_damage")
        self.share = get("current_health_on_hit")
        self.magic_attack = get("damage_type") == "magic"
        self.period = 1 / get("attack_speed")
        self.windup = self.period * value(doc, "model", "monster_windup")
        self.experience = get("experience")
        self.large = get("large")
        self.radius = get("body_radius")
        self.splits = get("splits_into") if "splits_into" in items else 0
        self.crest = {"blue_sentinel": "blue", "red_brambleback": "red"}.get(name)
        factor = self.magic if value(doc, "model", "boxes_get_companion_bonus") else self.magic / amp
        many = value(doc, "box", "area_ap_ratio") * power
        one = value(doc, "box", "single_ap_ratio") * power
        bonus = value(doc, "box", "monster_bonus")
        self.shot_many = [(d + b + many) * factor for d, b in zip(value(doc, "box", "area_damage"), bonus)]
        self.shot_one = [(d + b + one) * factor for d, b in zip(value(doc, "box", "single_damage"), bonus)]


class Level:
    """Shaco's own numbers at one level."""

    def __init__(self, doc: dict, level: int):
        def shaco(item):
            return value(doc, "shaco", item)

        def companion(item):
            return value(doc, "companion", item)

        def build(shards, each):
            return value(doc, "build", shards) * value(doc, "build", each)

        def linear(group, first, last):
            start = value(doc, group, first)
            return start + (value(doc, group, last) - start) * steps / 17

        steps = level - 1
        growth = steps * (value(doc, "growth", "first") + value(doc, "growth", "second") * steps)
        extra_health = build("health_shards", "health_shard")
        extra_attack = build("adaptive_shards", "adaptive_ad")
        extra_speed = build("attack_speed_shards", "attack_speed_shard")
        power = value(doc, "build", "ability_power")

        self.max_health = shaco("health") + shaco("health_per_level") * growth + extra_health
        self.max_mana = shaco("mana") + shaco("mana_per_level") * growth
        self.health_regen = shaco("health_regen") + shaco("health_regen_per_level") * growth
        self.mana_regen = shaco("mana_regen") + shaco("mana_regen_per_level") * growth
        taken = companion("taken_factor")
        self.armor = taken * 100 / (100 + shaco("armor") + shaco("armor_per_level") * growth)
        self.resist = taken * 100 / (100 + shaco("magic_resist") + shaco("magic_resist_per_level") * growth)

        self.attack = shaco("attack_damage") + shaco("attack_damage_per_level") * growth + extra_attack
        faster = 1 + (shaco("attack_speed_per_level") * growth + extra_speed) / 100
        self.period = 1 / (shaco("attack_speed") * faster)
        self.windup = self.period * shaco("attack_windup")
        self.backstab = linear("backstab", "level_1", "level_18") + value(doc, "backstab", "bonus_ad_ratio") * extra_attack
        self.deceive = value(doc, "deceive", "bonus_ad_ratio") * extra_attack
        self.shiv = value(doc, "shiv", "bonus_ad_ratio") * extra_attack + value(doc, "shiv", "ap_ratio") * power
        self.shiv_behind = (
            linear("shiv", "behind_level_1", "behind_level_18")
            + value(doc, "shiv", "behind_bonus_ad_ratio") * extra_attack
            + value(doc, "shiv", "behind_ap_ratio") * power
        )

        self.companion_hit = (
            linear("companion", "hit_level_1", "hit_level_18")
            + companion("hit_bonus_ad_ratio") * extra_attack
            + companion("hit_ap_ratio") * power
            + companion("hit_bonus_health_ratio") * extra_health
        )
        grown = max(0, level - companion("heal_growth_from_level") + 1)
        self.companion_heal = companion("heal_per_second") + companion("heal_growth") * grown
        share = companion("mana_regen_base") + companion("mana_regen_per_level") * level
        self.mana_share = share / 100 / value(doc, "model", "mana_regen_seconds")
        self.kill_heal = companion("kill_heal_base") + companion("kill_heal_per_level") * level
        self.kill_mana = companion("kill_mana_base") + companion("kill_mana_per_level") * level
        self.blue_mana = value(doc, "crests", "blue_mana_flat") + value(doc, "crests", "blue_mana_share") * self.max_mana
        self.red_heal = value(doc, "crests", "red_regen_share")[level - 1] * self.max_health


class Rules:
    """Everything the simulator needs to know, read once from the data file."""

    def __init__(self, doc: dict):
        def get(group, item):
            return value(doc, group, item)

        self.doc = doc
        camps = doc["camps"]["items"]
        self.spawn = {camp: camps[camp]["spawn"] for camp in CAMPS}
        names = {name for camp in CAMPS for name, _ in camps[camp]["monsters"]} | {"mini_krug"}
        self.kinds = {name: Kind(doc, name) for name in sorted(names)}
        self.monsters = {
            camp: [self.kinds[name] for name, count in camps[camp]["monsters"] for _ in range(count)] for camp in CAMPS
        }
        self.mini = self.kinds["mini_krug"]
        self.for_level = get("experience", "for_level")
        self.levels = [Level(doc, number) for number in range(1, len(self.for_level) + 2)]

        # Walking. The large monster of a camp decides how close Shaco has to come.
        scale = get("model", "walk_scale")
        shards = 1 + get("build", "speed_shards") * get("build", "speed_shard") / 100
        self.speed = _capped(doc, get("shaco", "move_speed") * shards)
        self.start_speed = _capped(doc, get("shaco", "move_speed") * (shards + get("movement", "homestart_bonus")))
        self.start_speed_time = get("movement", "homestart_time")
        melee = get("shaco", "attack_range") + get("shaco", "body_radius")
        self.reach = {camp: melee + self.monsters[camp][0].radius for camp in CAMPS}
        self.stand = get("model", "stand_towards_next")
        self.base = {(side, camp): from_base(doc, side, camp)["walk"] * scale for side in SIDES for camp in CAMPS}
        self.legs = {}
        for side in SIDES:
            for start, end in permutations(CAMPS, 2):
                way = leg(doc, side, start, end)
                self.legs[side, start, end] = (way["walk"] * scale, way["hop"][0] * scale, way["hop"][1] * scale)

        # Jack in the Box
        self.box_mana = get("box", "mana")
        self.box_cooldown = get("box", "cooldown")
        self.box_cast = get("box", "cast_time")
        self.box_range = get("box", "cast_range")
        self.box_arm = get("box", "arm_time")
        self.box_life = get("box", "lifetime") + get("box", "lifetime_per_ap") * get("build", "ability_power")
        self.fear = get("box", "fear")
        self.shots = get("model", "shots")
        self.first_shot = get("model", "first_shot_delay")
        self.shot_interval = get("box", "shot_interval")

        # Two-Shiv Poison
        self.shiv_damage = get("shiv", "damage")
        self.shiv_mana = get("shiv", "mana")
        self.shiv_cooldown = get("shiv", "cooldown")
        self.shiv_cast = get("shiv", "cast_time")
        self.shiv_speed = get("shiv", "missile_speed")
        self.execute_below = get("shiv", "execute_below")
        self.execute_factor = get("shiv", "execute_factor")

        # Deceive
        self.hop_mana = get("deceive", "mana")
        self.hop_cooldown = get("deceive", "cooldown")
        self.hop_delay = get("deceive", "blink_delay")
        self.stealth = get("deceive", "stealth")
        self.grace = get("deceive", "grace")
        self.deceive_damage = get("deceive", "damage")
        self.behind_factor = get("deceive", "behind_factor")

        # Smite
        self.smite_damage = get("smite", "damage")
        self.smite_start = get("smite", "start_charges")
        self.smite_max = get("smite", "max_charges")
        self.smite_cooldown = get("smite", "cooldown")
        self.smite_recharge = get("smite", "recharge")
        self.smite_clock = get("smite", "recharge_starts")

        # Companion, crests, haste and potion
        self.companion_every = get("companion", "hit_interval")
        self.companion_first = get("model", "companion_first_hit")
        self.companion_feared = get("model", "companion_hits_feared")
        self.companion_last = get("companion", "last_hits")
        self.treat = get("companion", "experience")
        self.first_treat = get("companion", "first_experience")
        everything = [kind for monsters in self.monsters.values() for kind in monsters]
        most = sum(kind.experience + kind.splits * self.mini.experience + kind.large * self.treat for kind in everything)
        if most + self.first_treat >= self.for_level[-1]:
            raise DataError(
                f"The camps give {most + self.first_treat:,g} experience, which is enough for level {len(self.levels)}. "
                "The data file has the abilities only up to rank 2."
            )
        self.kill_scaling = get("companion", "kill_scaling")
        self.kill_delay = get("companion", "kill_delay")
        self.crest_time = get("crests", "duration")
        self.haste = get("build", "haste_shards") * get("build", "haste_shard")
        self.blue_haste = get("crests", "blue_haste")
        self.burn = get("crests", "red_burn")
        self.burn_ticks = get("crests", "red_burn_instances") - 1
        self.potion_time = get("build", "potion_time")
        self.potion_rate = get("build", "potion_heal") / self.potion_time
        self.potion_below = get("model", "potion_below")

        # Monsters and hands
        self.mini_delay = get("model", "mini_spawn_delay")
        self.patience = get("model", "patience")
        self.reset_heal = get("monsters_common", "reset_heal")
        self.reset_time = get("monsters_common", "reset_time")
        self.pull = get("model", "raptors_walk_to_red")
        self.pull_speed = get("crimson_raptor", "move_speed")
        self.reaction = get("model", "reaction")
        self.give_up = get("model", "give_up_after")

        # A guide has the first box at the raptors at 0:25. No source gives the moment at which the
        # base opens, so it is worked back from there, for the mean of the two map sides.
        way = (self.base["blue", "Raptors"] + self.base["red", "Raptors"]) / 2 - self.box_range
        self.leave_base = get("opening", "first_box_at") - self.box_cast - way / self.start_speed


def _capped(doc: dict, speed: float) -> float:
    """Movement speed after the game's two soft caps."""
    low, keep_low = value(doc, "movement", "soft_cap_1"), value(doc, "movement", "soft_cap_1_keep")
    high, keep_high = value(doc, "movement", "soft_cap_2"), value(doc, "movement", "soft_cap_2_keep")
    middle = max(0.0, min(speed, high) - low)
    return min(speed, low) + keep_low * middle + keep_high * max(0.0, speed - high)
