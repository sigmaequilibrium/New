"""Small cases with round numbers, so that every step can be checked in the head.

In this world Shaco has 1000 health and 1000 mana. He attacks once per second for 100, or for 150 from
behind, and a hit lands 0.2 s after he starts it. Every monster has 1000 health and does nothing.
All else is switched off. Each test switches on what it is about. Only the places on the map are real,
so a new patch of the game changes nothing here.
"""
import copy
import unittest

from shaco_clear.data import CAMPS, with_changes
from shaco_clear.rules import Rules
from shaco_clear.simulator import Setup, simulate

from .support import DOC, RULES, one_camp, random_setups, rules, times

MONSTERS = sorted({kind for camp in DOC["camps"]["items"].values() for kind, _ in camp["monsters"]} | {"mini_krug"})
OFF = {
    "shaco": (
        "health_regen mana_regen armor magic_resist health_per_level health_regen_per_level mana_per_level "
        "mana_regen_per_level attack_damage_per_level attack_speed_per_level armor_per_level magic_resist_per_level"
    ),
    "build": "ability_power adaptive_shards health_shards haste_shards attack_speed_shards speed_shards",
    "companion": (
        "hit_level_1 hit_level_18 heal_per_second heal_growth mana_regen_per_level "
        "kill_heal_base kill_heal_per_level kill_mana_base kill_mana_per_level"
    ),
    "crests": "blue_haste blue_mana_flat blue_mana_share red_burn",
    "model": "reaction potion_below",
} | dict.fromkeys(MONSTERS, "armor magic_resist attack_damage current_health_on_hit")
ROUND = {f"{group}.{item}": 0 for group, items in OFF.items() for item in items.split()}
ROUND |= {f"{kind}.health": 1000 for kind in MONSTERS}
ROUND |= {
    "shaco.health": 1000, "shaco.mana": 1000, "shaco.move_speed": 400,
    "shaco.attack_damage": 100, "shaco.attack_speed": 1.0, "shaco.attack_windup": 0.2,
    "backstab.level_1": 50, "backstab.level_18": 50, "crests.red_regen_share": [0] * 5,
    "companion.damage_factor": 1, "companion.taken_factor": 1, "companion.mana_regen_base": 0.005,
    "companion.hit_interval": 1.0, "model.companion_first_hit": 1.0, "model.companion_hits_feared": True,
    "companion.last_hits": 2, "model.boxes_get_companion_bonus": True,
    "box.single_damage": [30, 30], "box.area_damage": [10, 10], "box.monster_bonus": [20, 20], "box.fear": 2,
    "box.cast_time": 0.25, "box.arm_time": 2.0, "box.shot_interval": 0.5, "model.shots": 10, "model.first_shot_delay": 0.5,
    "deceive.blink_delay": 0.125, "smite.damage": 200, "smite.start_charges": 1, "movement.soft_cap_1": 415,
    "model.monster_windup": 0.3, "model.patience": 3.0, "model.raptors_walk_to_red": True,
    "model.stand_towards_next": 1.0, "model.walk_scale": 1.0,
}  # fmt: skip
RED, GROMP = 55.0, 67.0  # the moments at which these two appear. Krugs come with Gromp, all others with Red Buff.
WORLD = copy.deepcopy(DOC)
for camp, body in WORLD["camps"]["items"].items():
    body["spawn"] = GROMP if camp in ("Gromp", "Krugs") else RED


def world(changes: dict) -> Rules:
    return Rules(with_changes(WORLD, ROUND | changes))


MAP = world({})  # for the ways and the reach at each camp


def play(setup: Setup, changes: dict):
    return simulate(setup, world(changes), record=True)


def two_camps(first: str, second: str, early=(0, 0), later=0, skills="WQE", smite=()) -> Setup:
    """A plan that ends after two camps, with `later` boxes at the second one."""
    return Setup("blue", (first, second), early, tuple(later * (camp == second) for camp in CAMPS), skills, smite)


def walk(start: str, end: str) -> float:
    """The way from melee reach at one camp to melee reach at the next one, on foot."""
    return MAP.legs["blue", start, end][0] - MAP.reach[start] - MAP.reach[end]


def at(result, kind: str, camp: str = None):
    """The first event of this kind."""
    return next(event for event in result.events if event.kind == kind and camp in (None, event.camp))


class Fights(unittest.TestCase):
    def test_attacks_and_companion(self):
        # The first hit lands after 0.2 s from behind and does 150. From then on, each second brings 100 from
        # Shaco and 10 from the companion. 150 + 7 x 110 = 920 after 7.2 s, so the hit after 8.2 s is the last one.
        result = play(one_camp("Red Buff"), {"companion.hit_level_1": 10})
        self.assertAlmostEqual(result.time - RED, 8.2)
        self.assertAlmostEqual(sum(result.damage.values()), 1000)
        self.assertAlmostEqual(result.damage["companion"], 70 + 10)

    def test_two_early_boxes_and_smite(self):
        # 0.0  Smite 200, both boxes spring and frighten Red Buff for 2 s
        # 0.2  150 from behind       = 350
        # 0.5  2 shots of 50         = 450
        # 1.0  2 shots, companion 10 = 560
        # 1.2  150 from behind       = 710
        # 1.5  2 shots               = 810
        # 2.0  2 shots, companion 10 = 920
        # 2.2  100 from the front    = 1020, so Red Buff is dead
        result = play(one_camp("Red Buff", early=2, smite=True), {"companion.hit_level_1": 10})
        self.assertAlmostEqual(result.time - RED, 2.2)
        self.assertEqual(times(result, "springs"), [RED] * 2)
        self.assertEqual(result.damage["Smite"], 200)
        self.assertAlmostEqual(result.damage["boxes"], 4 * 100)
        self.assertAlmostEqual(result.damage["companion"], 20)
        self.assertAlmostEqual(result.damage["attacks"], 150 + 150 + 80)  # only 80 were left to take

    def test_smite_starts_the_fight(self):
        # Smite takes 200 at once and wakes Red Buff, so the attacks do 100 from the front, after 0.2 s, 1.2 s and so on. The
        # companion does 10 after 1 s, 2 s and so on. 200 + 7 x 100 + 6 x 10 = 960 after 6.2 s, so the next attack is the last.
        result = play(one_camp("Red Buff", smite=True), {"companion.hit_level_1": 10})
        self.assertAlmostEqual(result.time - RED, 7.2)
        self.assertAlmostEqual(result.damage["companion"], 70)

    def test_smite_can_be_the_reason_to_leave(self):
        # The two boxes will do 1000. That is enough as soon as Smite has taken 200 of 1150, so he does not even attack.
        plan = two_camps("Red Buff", "Blue Buff", early=(2, 0), skills="WEE", smite=("Red Buff",))
        self.assertAlmostEqual(at(play(plan, {"red_brambleback.health": 1150}), "leave").time - RED, 0)

    def test_a_box_that_springs_starts_the_fight(self):
        # So the companion hits after 1.0 s and not 1 s after the first attack, which has left 10 of 160.
        weak = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0], "red_brambleback.health": 160}
        plan, weak = one_camp("Red Buff", early=1), weak | {"companion.hit_level_1": 10}
        result = play(plan, weak)
        self.assertAlmostEqual(result.time - RED, 1.0)
        # This one is armed 0.1 s after Red Buff has appeared, in the middle of his first attack.
        late = play(plan, weak | {"box.arm_time": RED + 0.1 - at(result, "box").time})
        self.assertAlmostEqual(late.time - RED, 1.1)

    def test_an_attack_on_a_dead_monster_is_called_off(self):
        # The large wolf has 26 health but ten times the armor of the others, so he needs the most attacks. The first one takes
        # 15. The second one starts after 1.0 s, but the companion kills the wolf 0.1 s later. So he turns to a small wolf at
        # once: they die after 1.3 and 2.3 s.
        wolves = {"greater_murk_wolf.health": 26, "greater_murk_wolf.armor": 900, "murk_wolf.health": 100}
        result = play(one_camp("Wolves"), wolves | {"companion.hit_level_1": 12, "model.companion_first_hit": 0.9})
        self.assertAlmostEqual(result.time - RED, 2.3)

    def test_a_camp_that_is_awake_fights_as_soon_as_he_comes(self):
        # The box at Gromp has woken it and is empty. The companion hits 1 s after he comes, not 1 s after his first attack. So
        # one attack of 100 and one hit of 10 are enough.
        harmless = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0], "model.patience": 99}
        weak = {"red_brambleback.health": 100, "gromp.health": 110, "companion.hit_level_1": 10, "companion.hit_level_18": 10}
        result = play(two_camps("Red Buff", "Gromp", early=(0, 1), skills="WEE"), harmless | weak | {"shiv.mana": 1000.5})
        self.assertAlmostEqual(result.time - at(result, "arrive", "Gromp").time, 1.0)

    def test_armor_and_the_bonus_of_the_companion(self):
        # An armor of 100 halves each hit: 75 after 0.2 and 1.2 s, then 50 each second. A magic resistance of 100
        # halves the ten shots of the box to 25. That is 250 + 150 + 4 x 50 = 600 after 5.2 s and 1000 after 13.2 s.
        armor = {"red_brambleback.armor": 100, "red_brambleback.magic_resist": 100}
        self.assertAlmostEqual(play(one_camp("Red Buff", early=1), armor).time - RED, 13.2)
        # With twice the damage and twice the health, nothing changes.
        double = armor | {"companion.damage_factor": 2, "red_brambleback.health": 2000}
        self.assertAlmostEqual(play(one_camp("Red Buff", early=1), double).time - RED, 13.2)

    def test_a_box_shoots_harder_at_a_single_monster(self):
        # Each shot takes 30 from all three wolves. The fourth one kills the two small wolves, which have 100 health.
        # The other six shots take 50 each from the large wolf. Shaco is still far away.
        result = play(two_camps("Red Buff", "Wolves", early=(0, 1)), {"murk_wolf.health": 100, "model.patience": 99})
        self.assertAlmostEqual(result.damage["boxes"], 2 * 100 + 4 * 30 + 6 * 50)

    def test_shaco_attacks_the_monster_that_needs_the_most_hits(self):
        # The same box with Shaco there. The small wolves lose all their health to the box, so he never hit them.
        result = play(one_camp("Wolves", early=1), {"murk_wolf.health": 100, "greater_murk_wolf.health": 3000})
        self.assertAlmostEqual(result.damage["boxes"], 2 * 100 + 4 * 30 + 6 * 50)

    def test_slow_hands(self):
        # With 0.1 s lost before every attack, the hits land after 0.3, 1.4, 2.5 s and so on. The tenth one kills.
        self.assertAlmostEqual(play(one_camp("Red Buff"), {}).time - RED, 9.2)
        self.assertAlmostEqual(play(one_camp("Red Buff"), {"model.reaction": 0.1}).time - RED, 0.3 + 9 * 1.1)

    def test_shaco_leaves_the_rest_to_the_companion(self):
        # His hit after 0.2 s does 150. After 1.2 s the companion does 40 and he does 100. The last 80 are two more hits.
        plan = two_camps("Red Buff", "Blue Buff", skills="WEE")
        few = {"red_brambleback.health": 370, "companion.hit_level_1": 40}
        result = play(plan, few)
        self.assertAlmostEqual(at(result, "leave").time - RED, 1.2)
        self.assertEqual(at(result, "leave").detail, (0, 2))  # no box is firing, and two hits are to come
        self.assertAlmostEqual(at(result, "cleared", "Red Buff").time - RED, 3.2)
        # One point more and he has to hit once more. The same is true if the companion hits only once after him.
        for more in ({"red_brambleback.health": 371}, {"companion.last_hits": 1}):
            result = play(plan, few | more)
            self.assertAlmostEqual(at(result, "cleared", "Red Buff").time - RED, 2.2)
            self.assertEqual(times(result, "leave"), [])

    def test_the_last_hits_of_the_companion_count_from_his_last_one(self):
        # Here the companion hits after 1.7, 2.7 s and so on. After his hits of 0.2 and 1.2 s, 120 of 370 are left. After 1.7 s
        # only 80 are left. But that was the first of its two hits, so he stays and hits again after 2.2 s.
        late = {"red_brambleback.health": 370, "companion.hit_level_1": 40, "model.companion_first_hit": 1.5}
        result = play(two_camps("Red Buff", "Blue Buff", skills="WEE"), late)
        self.assertEqual(times(result, "leave"), [])
        self.assertAlmostEqual(at(result, "cleared", "Red Buff").time - RED, 2.2)

    def test_shaco_leaves_as_soon_as_a_throw_is_enough(self):
        # Gromp has 330 health. His first hit does 150. The throw lands before his next one and does 100, so 80 are left.
        plan = Setup("blue", ("Red Buff", "Gromp", "Blue Buff"), (0, 0), (0,) * 6, "WEE", ())
        shiv = {"shiv.damage": [100, 100], "shiv.bonus_ad_ratio": 0, "shiv.behind_level_1": 0, "shiv.behind_level_18": 0}
        few = {"red_brambleback.health": 100, "gromp.health": 330, "companion.hit_level_1": 40, "companion.hit_level_18": 40}
        result = play(plan, shiv | few)
        lands = at(result, "arrive", "Gromp").time + 0.2 + MAP.shiv_cast + MAP.reach["Gromp"] / MAP.shiv_speed
        self.assertAlmostEqual(at(result, "leave").time, lands)

    def test_a_throw_and_smite_count_as_his_last_hit_too(self):
        # At Gromp his hit does 150 and the companion's first hit does 40. Then comes the throw for 100, or Smite for 200.
        # From then on the companion hits two more times, and not one. The last 80 are these two hits, so he leaves at once.
        order, few = ("Red Buff", "Gromp", "Blue Buff"), {"red_brambleback.health": 100, "smite.start_charges": 2}
        few |= {"companion.hit_level_1": 40, "companion.hit_level_18": 40, "model.companion_first_hit": 0.01}
        shiv = {"shiv.damage": [100, 100], "shiv.bonus_ad_ratio": 0, "shiv.behind_level_1": 0, "shiv.behind_level_18": 0}
        throw = play(Setup("blue", order, (0, 0), (0,) * 6, "WEE", ()), few | shiv | {"gromp.health": 370})
        lands = 0.2 + MAP.shiv_cast + MAP.reach["Gromp"] / MAP.shiv_speed
        there = walk("Red Buff", "Gromp") / 400  # the first Smite kills Red Buff at once, so the second is ready 0.5 s after that
        second = few | {"smite.cooldown": there + 0.5, "shiv.mana": 1000.5, "gromp.health": 470}
        smite = play(Setup("blue", order, (0, 0), (0,) * 6, "WEE", ("Red Buff", "Gromp")), second)
        for result, moment in ((throw, lands), (smite, 0.5)):
            leave = at(result, "leave")
            self.assertAlmostEqual(leave.time - at(result, "arrive", "Gromp").time, moment)
            self.assertEqual(leave.detail, (0, 2))

    def test_shaco_does_not_leave_a_camp_that_he_has_not_touched(self):
        # The companion hits only every 30 s, so its two last hits at Red Buff are still to come. They do nothing for Gromp.
        plan = Setup("blue", ("Red Buff", "Gromp", "Blue Buff"), (0, 0), (0,) * 6, "WEE", ())
        rare = {"companion.hit_interval": 30, "model.companion_first_hit": 30, "red_brambleback.health": 100, "gromp.health": 80}
        result = play(plan, rare | {"companion.hit_level_1": 40, "companion.hit_level_18": 40, "blue_sentinel.health": 100})
        self.assertEqual(times(result, "leave"), [])
        self.assertAlmostEqual(at(result, "cleared", "Gromp").time - at(result, "arrive", "Gromp").time, 0.2)

    def test_shaco_leaves_and_the_companion_hits_twice_more(self):
        # 0.2  150 from behind       = 150
        # 0.5  one shot of 50        = 200
        # 1.0  companion 40, a shot  = 290
        # 1.2  150 from behind       = 440
        # 1.5  a shot                = 490
        # 2.0  companion, a shot     = 580
        # 2.2  100 from the front    = 680, so 370 are left. Six shots do 300 and two more hits 80: Shaco leaves.
        # The shots from 2.5 to 4.5 s and the hits after 3 and 4 s make 1010. The last shot kills after 5 s.
        plan = two_camps("Red Buff", "Blue Buff", early=(1, 0), skills="WEE")
        tough = {"red_brambleback.health": 1050, "blue_sentinel.health": 100, "companion.hit_level_1": 40}
        result = play(plan, tough)
        self.assertAlmostEqual(at(result, "leave").time - RED, 2.2)
        self.assertEqual(at(result, "leave").detail, (1, 2))
        self.assertAlmostEqual(at(result, "cleared", "Red Buff").time - RED, 5.0)
        self.assertAlmostEqual(result.damage["companion"], 4 * 40)  # one attack kills Blue Buff before it can hit there
        # Without these two hits, Shaco needs one more attack first.
        self.assertAlmostEqual(at(play(plan, tough | {"companion.last_hits": 0}), "leave").time - RED, 3.2)

    def test_the_last_camp_to_die_can_be_one_he_has_left(self):
        # Smite leaves 950 of 1150 for two boxes, so he goes at once. Here they shoot only once a second, for 100 together:
        # after 0.5, 1.5 and so on. The tenth time comes after 9.5 s. By then he has killed six weak raptors.
        plan = two_camps("Red Buff", "Raptors", early=(2, 0), skills="WEE", smite=("Red Buff",))
        weak = {"red_brambleback.health": 1150, "box.shot_interval": 1.0, "crimson_raptor.health": 1, "raptor.health": 1}
        result = play(plan, weak | {"shiv.mana": 1000.5})
        self.assertAlmostEqual(at(result, "leave").time - RED, 0)
        self.assertAlmostEqual(at(result, "cleared", "Raptors").time - RED, walk("Red Buff", "Raptors") / 400 + 5.2)
        self.assertTrue(result.ok)
        self.assertAlmostEqual(result.time - RED, 9.5)

    def test_shaco_can_leave_as_soon_as_a_box_springs(self):
        # The hits after 0.2, 1.2 and 2.2 s have taken 350 of 800. The box goes down after 0.45 s and springs 2 s later. Its ten
        # shots will do 500, so he goes at once and does not wait for his next attack after 3 s.
        plan = Setup("blue", ("Red Buff", "Blue Buff"), (0, 0), tuple(int(camp == "Red Buff") for camp in CAMPS), "WEE", ())
        result = play(plan, {"red_brambleback.health": 800})
        self.assertAlmostEqual(at(result, "springs").time - RED, 2.45)
        self.assertAlmostEqual(at(result, "leave").time - RED, 2.45)

    def test_an_old_box_is_gone(self):
        # The box goes down after 0.45 s. His first two hits kill both krugs before it is armed. So it springs when the first
        # Mini Krugs come, after 5.2 s. With a life of 3 s it is gone by then.
        plan, weak = one_camp("Krugs", later=1), {"ancient_krug.health": 100, "krug.health": 100, "model.mini_spawn_delay": 5}
        (springs,) = times(play(plan, weak), "springs")
        self.assertAlmostEqual(springs - GROMP, 5.2)
        self.assertEqual(times(play(plan, weak | {"box.lifetime": 3}), "springs"), [])


class Health(unittest.TestCase):
    # Red Buff attacks every 2 s, and its hit lands 0.6 s after it starts. Shaco needs 9.2 s without help.
    HITS = {"red_brambleback.attack_speed": 0.5, "red_brambleback.attack_damage": 100}

    def test_monsters_hit_back(self):
        # Red Buff turns on Shaco when his first hit lands. So it hits after 0.8, 2.8, 4.8, 6.8 and 8.8 s. Each hit does
        # 100 and a tenth of the health that is left. Half is lost to armor, and half of the rest to the companion.
        harder = {"red_brambleback.current_health_on_hit": 0.1, "shaco.armor": 100, "companion.taken_factor": 0.5}
        health = 1000
        for _ in range(5):
            health -= (100 + health / 10) / 4
        result = play(one_camp("Red Buff"), self.HITS | harder)
        self.assertAlmostEqual(result.time - RED, 9.2)
        self.assertAlmostEqual(result.health, health)

    def test_mini_krugs_hit_back_too(self):
        # The first attack kills the Ancient Krug after 0.2 s, and one Mini Krug appears 0.5 s later. It hits every 2 s, for
        # the first time 0.6 s after it has appeared: after 1.3, 3.3, 5.3, 7.3 and 9.3 s. Shaco needs ten attacks for it and
        # one for the Krug, so it is over after 11.2 s.
        small = {"ancient_krug.health": 100, "ancient_krug.splits_into": 1, "krug.health": 100, "krug.splits_into": 0}
        small |= {"mini_krug.attack_speed": 0.5, "mini_krug.attack_damage": 100, "model.mini_spawn_delay": 0.5}
        result = play(one_camp("Krugs"), small)
        self.assertAlmostEqual(result.time - GROMP, 11.2)
        self.assertAlmostEqual(result.health, 1000 - 5 * 100)
        # A weak one that comes 2.5 s later finds him waiting, because the Krug is dead after 1.2 s. He hits it at once.
        weak = play(one_camp("Krugs"), small | {"mini_krug.health": 100, "model.mini_spawn_delay": 2.5})
        self.assertAlmostEqual(weak.time - GROMP, 0.2 + 2.5 + 0.2)
        # A box that is armed after 2.45 s finds nobody. It waits, and springs when the Mini Krug comes.
        boxed = play(one_camp("Krugs", later=1), small | {"model.mini_spawn_delay": 2.5})
        self.assertAlmostEqual(times(boxed, "springs")[0] - GROMP, 0.2 + 2.5)

    def test_magic_resistance_works_against_magic_hits(self):
        magic = {"red_brambleback.damage_type": "magic", "shaco.armor": 900, "shaco.magic_resist": 100}
        self.assertAlmostEqual(play(one_camp("Red Buff"), self.HITS | magic).health, 1000 - 5 * 50)

    def test_a_frightened_monster_does_not_hit(self):
        # The box does no damage, so only its fear counts. It lasts 2 s, so the first hit comes after 2.6 s, then after
        # 4.6 and 6.6 s. Fear also shows the back: the first two hits do 150, and Red Buff is dead after 8.2 s.
        harmless = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0]}
        result = play(one_camp("Red Buff", early=1), self.HITS | harmless)
        self.assertAlmostEqual(result.time - RED, 8.2)
        self.assertAlmostEqual(result.health, 1000 - 3 * 100)

    def test_fear_breaks_an_attack_off(self):
        # The box goes down between the first two attacks, after 0.2 + 0.25 s. It springs 2 s later, after 2.45 s, and
        # frightens until 4.45 s. So the hits come after 0.8, 5.05 and 7.05 s and not after 2.8 and 4.8 s.
        harmless = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0]}
        result = play(one_camp("Red Buff", later=1), self.HITS | harmless)
        self.assertAlmostEqual(at(result, "springs").time - RED, 2.45)
        self.assertAlmostEqual(result.time - RED, 8.2)
        self.assertAlmostEqual(result.health, 1000 - 3 * 100)

    def test_the_potion(self):
        # One hit of 600 after 3.2 s leaves 400, which is below half. Until the end, 6 s later, the potion brings 6 x 8.
        once = {"red_brambleback.attack_speed": 0.1, "red_brambleback.attack_damage": 600}
        potion = {"build.potion_heal": 120, "build.potion_time": 15, "model.potion_below": 0.5}
        result = play(one_camp("Red Buff"), once | potion)
        self.assertAlmostEqual(at(result, "potion").time - RED, 3.2)
        self.assertAlmostEqual(result.health, 400 + 48)
        # A potion that lasts 3 s is empty by then and has brought all of its 120.
        short = potion | {"build.potion_time": 3}
        self.assertAlmostEqual(play(one_camp("Red Buff"), once | short).health, 400 + 120)
        # He has only one, also if two more hits come later. The five hits of 200 come after 0.8, 2.8, 4.8, 6.8 and 8.8 s.
        result = play(one_camp("Red Buff"), self.HITS | {"red_brambleback.attack_damage": 200} | short)
        self.assertEqual([round(time - RED, 6) for time in times(result, "potion")], [4.8])
        self.assertAlmostEqual(result.health, 1000 - 5 * 200 + 120)

    def test_healing_during_a_fight(self):
        # One hit of 400 after 3.2 s, then 6 s in which the companion gives 10 per second and Shaco's body 1.
        once = {"red_brambleback.attack_speed": 0.1, "red_brambleback.attack_damage": 400}
        result = play(one_camp("Red Buff"), once | {"companion.heal_per_second": 10, "shaco.health_regen": 1})
        self.assertAlmostEqual(result.health, 600 + 66)
        # The same at Gromp. On the way to the next camp the companion does not heal.
        gromp = {"gromp.attack_speed": 0.1, "gromp.attack_damage": 400, "companion.heal_per_second": 10}
        result = play(two_camps("Gromp", "Blue Buff", skills="WEE"), gromp)
        self.assertAlmostEqual(at(result, "cleared", "Gromp").health, 600 + 60)
        self.assertAlmostEqual(at(result, "arrive", "Blue Buff").health, 600 + 60)

    def test_a_large_kill_heals(self):
        # Red Buff has cost 400 of 1000 health and the box 400 of 1000 mana. The companion gives 100 health times 1.25 x 0.4,
        # and 100 mana times 1 + 1.25 x 0.4.
        costs = {"red_brambleback.attack_speed": 0.1, "red_brambleback.attack_damage": 400, "box.mana": [400, 400]}
        gifts = {"companion.kill_heal_base": 100, "companion.kill_mana_base": 100, "companion.kill_scaling": 1.25}
        harmless = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0], "box.fear": 0}
        result = play(two_camps("Red Buff", "Krugs", early=(1, 0), skills="WEE"), costs | gifts | harmless)
        self.assertAlmostEqual(at(result, "arrive", "Krugs").health, 600 + 50)
        self.assertAlmostEqual(at(result, "arrive", "Krugs").mana, 600 + 150, delta=0.2)
        # The gift comes 0.3 s after the kill and counts what is missing then. His body heals 10 per second, so after 6 s of
        # the fight and these 0.3 s he has 663. Of the 337 that are missing, 1.25 x 100 / 1000 come back at once.
        body = {"shaco.health_regen": 10, "companion.kill_delay": 0.3}
        result = play(two_camps("Red Buff", "Krugs", skills="WEE"), costs | gifts | body)
        killed, there = at(result, "cleared", "Red Buff"), at(result, "arrive", "Krugs")
        self.assertAlmostEqual(killed.health, 660)
        self.assertAlmostEqual(there.health, 660 + 337 / 8 + 10 * (there.time - killed.time))
        then = [health for time, health, *_ in result.samples if abs(time - killed.time - 0.3) < 1e-6]
        self.assertAlmostEqual(then[0], 663)
        self.assertAlmostEqual(then[-1], 663 + 337 / 8)  # both are there, so the chart shows a step

    def test_a_level_brings_health_and_mana(self):
        # The first step of the game's growth curve is 0.7025 + 0.0175 = 0.72 of the full step.
        growth = {"growth.first": 0.7025, "growth.second": 0.0175, "shaco.health_per_level": 100, "shaco.mana_per_level": 50}
        result = play(one_camp("Red Buff"), self.HITS | growth | {"experience.for_level": [100, 9000, 9001, 9002]})
        self.assertEqual(result.level, 2)
        self.assertAlmostEqual(result.health, 1000 - 5 * 100 + 72)
        self.assertAlmostEqual(result.mana, 1000 + 36)
        # A box brings the level while he is on his way. From then on he heals 7.2 per second.
        plan = two_camps("Red Buff", "Krugs", early=(2, 0), skills="WEE")
        faster = {"red_brambleback.health": 1150, "red_brambleback.attack_speed": 1, "red_brambleback.attack_damage": 400}
        better = growth | {"shaco.health_per_level": 0, "shaco.health_regen_per_level": 10, "box.fear": 0}
        result = play(plan, faster | better | {"experience.for_level": [100, 9000, 9001, 9002]})
        left, level, there = at(result, "leave"), at(result, "level"), at(result, "arrive", "Krugs")
        self.assertLess(left.time, level.time)
        self.assertLess(level.health, 1000)
        self.assertAlmostEqual(there.health, level.health + 7.2 * (there.time - level.time))

    def test_a_camp_that_is_left_alone_heals(self):
        # The box at Blue Buff takes 500 and is empty after 5 s. After 3 more seconds Blue Buff gives up. It then heals
        # 10 per second until Shaco comes, or fully after 6 s.
        plan, quick = two_camps("Red Buff", "Blue Buff", early=(0, 1), skills="WEE"), {"red_brambleback.health": 100}
        slow = play(plan, quick | {"monsters_common.reset_heal": 0.01, "monsters_common.reset_time": 99})
        self.assertAlmostEqual(at(slow, "resets").time - RED, 8.0)
        alone = at(slow, "arrive", "Blue Buff").time - at(slow, "resets").time
        self.assertGreater(alone, 6)
        self.assertAlmostEqual(sum(slow.damage.values()), 100 + 1000 + 10 * alone)
        full = play(plan, quick | {"monsters_common.reset_heal": 0.01, "monsters_common.reset_time": 6})
        self.assertAlmostEqual(sum(full.damage.values()), 100 + 1000 + 500)
        # It is calm again, so his first attack comes from behind: 150 + 9 x 100 = 1050 after 9.2 s.
        calm = play(plan, quick | {"blue_sentinel.health": 1050, "monsters_common.reset_time": 6, "shiv.mana": 1000.5})
        self.assertAlmostEqual(calm.time - at(calm, "arrive", "Blue Buff").time, 9.2)


class Skills(unittest.TestCase):
    QUICK = {"red_brambleback.health": 100, "experience.for_level": [1, 9000, 9001, 9002]}  # one hit brings level 2

    def test_mana_falls_only_when_a_spell_is_paid(self):
        for setup in random_setups(60, seed=11):
            result = simulate(setup, RULES, record=True)
            cost = {"box": RULES.box_mana[0], "hop": RULES.hop_mana, "shiv": RULES.shiv_mana}
            paid = []
            for event in result.events:
                if event.kind == "level" and event.detail[1] == "W":
                    cost["box"] = RULES.box_mana[1]
                elif event.kind in cost:
                    paid.append((event.time, cost[event.kind]))
            mana = [(time, mana) for time, _, _, mana, _ in result.samples]
            falls = [(time, before - after) for (_, before), (time, after) in zip(mana, mana[1:]) if before - after > 1e-6]
            self.assertEqual([time for time, _ in falls], [time for time, _ in paid])
            for (_, fall), (_, price) in zip(falls, paid):
                self.assertAlmostEqual(fall, price)

    def test_a_long_cooldown_allows_one_cast(self):
        for kind, item, value in (("box", "box.cooldown", 999), ("hop", "deceive.cooldown", [999, 999]), ("shiv", "shiv.cooldown", 999)):
            for setup in random_setups(20, seed=12):
                self.assertLessEqual(len(times(simulate(setup, rules({item: value}), record=True), kind)), 1)

    def test_mana_comes_back_as_small_steps_say(self):
        # The closed formula of the simulator against ten thousand small steps: 2 per second and a part of what is missing,
        # 10% within 5 s.
        rates = {"shaco.mana_regen": 2, "companion.mana_regen_base": 10, "model.mana_regen_seconds": 5, "box.mana": [600, 600]}
        result = play(one_camp("Red Buff", early=1), rates)
        box = at(result, "box")
        self.assertAlmostEqual(box.mana, 400)
        mana, step = box.mana, (result.time - box.time) / 10_000
        for _ in range(10_000):
            mana = min(1000, mana + step * (2 + 0.1 / 5 * (1000 - mana)))
        self.assertAlmostEqual(result.mana, mana, delta=0.1)

    def test_two_shiv_poison(self):
        shiv = {"shiv.damage": [100, 100], "shiv.bonus_ad_ratio": 0, "shiv.cooldown": 999, "shiv.execute_below": 0.3}
        shiv |= {"shiv.behind_level_1": 40, "shiv.behind_level_18": 40, "shiv.execute_factor": 1.5}

        def damage(early=(0, 0), changes=()):
            result = play(two_camps("Red Buff", "Gromp", early, skills="WEQ"), self.QUICK | shiv | dict(changes))
            return result.damage["Two-Shiv Poison"]

        self.assertAlmostEqual(damage(), 100)  # Gromp faces him, because the first attack has woken it
        self.assertAlmostEqual(damage((0, 1), {"box.fear": 999}), 140)  # Gromp still runs from the box
        # Ten shots of 70 leave 300 and Shaco's first attack 200, which is weak. Magic resistance halves the bottle.
        weak = {"box.single_damage": [50, 50], "model.patience": 99}
        self.assertAlmostEqual(damage((0, 1), weak), 150)
        self.assertAlmostEqual(damage(changes={"gromp.magic_resist": 100}), 50)

    def test_the_bottle_needs_time(self):
        # Cast after the first attack: 0.2 s, then 0.25 s for the throw, then the flight at 1500 units per second.
        kill = {"shiv.damage": [850, 850], "shiv.bonus_ad_ratio": 0, "shiv.missile_speed": 1500, "shiv.cast_time": 0.25}
        result = play(two_camps("Red Buff", "Gromp", skills="WEQ"), self.QUICK | kill)
        flight = MAP.reach["Gromp"] / 1500
        self.assertAlmostEqual(result.time - at(result, "arrive", "Gromp").time, 0.2 + 0.25 + flight)

    def test_only_the_death_of_the_target_stops_a_throw(self):
        # He throws from 0.2 to 0.45 s after the Krugs appear. Smite is back after 0.3 s, which changes nothing.
        smite = {"shiv.cast_time": 0.25, "smite.recharge_starts": GROMP - 59.7, "smite.recharge": 60}
        result = play(two_camps("Red Buff", "Krugs", skills="WEQ"), self.QUICK | smite)
        self.assertAlmostEqual(times(result, "shiv", "Krugs")[0] - GROMP, 0.45)
        # Here the companion kills Gromp 0.1 s after the first attack. So the bottle stays in his hand until Blue Buff.
        plan = Setup("blue", ("Red Buff", "Gromp", "Blue Buff"), (0, 0), (0,) * 6, "WEQ", ())
        gromp = {"shiv.cast_time": 0.25, "gromp.health": 200, "companion.hit_level_1": 100, "model.companion_first_hit": 0.1}
        result = play(plan, self.QUICK | gromp)
        self.assertAlmostEqual(at(result, "cleared", "Gromp").time - at(result, "arrive", "Gromp").time, 0.3)
        self.assertEqual(at(result, "shiv").camp, "Blue Buff")

    def test_deceive(self):
        # The way over the wall takes its two parts and 0.125 s. The box has woken Gromp, so only the stealth makes the
        # next attack one from behind: (100 + 50 + 30) x 2 = 360, exactly what Gromp has.
        hop = {"deceive.damage": [30, 30], "deceive.bonus_ad_ratio": 0, "deceive.behind_factor": 2, "deceive.stealth": [99, 99]}
        harmless = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0], "model.patience": 99, "gromp.health": 360}
        result = play(two_camps("Red Buff", "Gromp", early=(0, 1)), self.QUICK | hop | harmless)
        _, before, after = MAP.legs["blue", "Red Buff", "Gromp"]
        way = before + after - MAP.reach["Red Buff"] - MAP.reach["Gromp"]
        self.assertAlmostEqual(at(result, "arrive", "Gromp").time - at(result, "cleared", "Red Buff").time, way / 400 + 0.125)
        self.assertAlmostEqual(result.time - at(result, "arrive", "Gromp").time, 0.2)
        # Only the first attack counts. With 470 health, Gromp needs two more of 100.
        result = play(two_camps("Red Buff", "Gromp", early=(0, 1)), self.QUICK | hop | harmless | {"gromp.health": 470})
        self.assertAlmostEqual(result.time - at(result, "arrive", "Gromp").time, 2.2)

    def test_a_throw_ends_the_stealth(self):
        # He needs 4 s for a hit and 20 s from one to the next. Blue Buff dies after 4 s, and he jumps to Gromp. There he has to
        # wait for his next attack, so he throws first. Then Gromp sees him: it takes two hits of 100 and not one of 150.
        slow = {"shaco.attack_speed": 0.05, "blue_sentinel.health": 100, "gromp.health": 150, "experience.for_level": [1, 2, 9001, 9002]}
        deceive = {"deceive.stealth": [99, 99], "deceive.damage": [0, 0], "deceive.bonus_ad_ratio": 0, "deceive.behind_factor": 1}
        harmless = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0], "box.fear": 0, "model.patience": 99}
        shiv = {"shiv.damage": [0, 0], "shiv.bonus_ad_ratio": 0, "shiv.behind_level_1": 0, "shiv.behind_level_18": 0}
        result = play(two_camps("Blue Buff", "Gromp", early=(0, 1)), slow | deceive | harmless | shiv)
        self.assertEqual(len(times(result, "hop")), 1)
        self.assertLess(at(result, "shiv").time, RED + 20)
        self.assertAlmostEqual(result.time - RED, 2 * 20 + 4)

    def test_deceive_counts_a_moment_longer_than_the_stealth(self):
        # He is seen again 0.1 s before he attacks. The extra damage lasts 0.25 s longer, but it is no longer doubled: 100 + 30.
        hop = {"deceive.damage": [30, 30], "deceive.bonus_ad_ratio": 0, "deceive.behind_factor": 2}
        harmless = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0], "model.patience": 99}
        unseen = 0.125 + (MAP.legs["blue", "Red Buff", "Gromp"][2] - MAP.reach["Gromp"]) / 400 - 0.1
        for grace, health, seconds in ((0.25, 130, 0.2), (0.25, 131, 1.2), (0.05, 130, 1.2)):
            short = {"deceive.stealth": [unseen] * 2, "deceive.grace": grace, "gromp.health": health}
            result = play(two_camps("Red Buff", "Gromp", early=(0, 1)), self.QUICK | hop | harmless | short)
            self.assertAlmostEqual(result.time - at(result, "arrive", "Gromp").time, seconds)

    def test_shaco_waits_for_deceive_if_that_is_faster(self):
        # Both ways lead over a wall. The first Deceive is so late that the second one is not ready in time.
        plan = Setup("blue", ("Red Buff", "Blue Buff", "Raptors"), (0, 0), (0,) * 6, "WQE", ())
        quick = self.QUICK | {"blue_sentinel.health": 100, "deceive.mana": 1, "shiv.mana": 1000.5}
        walked = play(plan, quick | {"deceive.cooldown": [999, 999]})
        (first,), killed = times(walked, "hop"), at(walked, "cleared", "Blue Buff").time
        way, before, after = (part / 400 for part in MAP.legs["blue", "Blue Buff", "Raptors"])
        reach = MAP.reach["Blue Buff"] / 400
        soonest, latest = max(0, before - reach), way - reach - after - 0.125  # after the kill, in seconds
        self.assertGreater(latest, soonest + 1)
        for ready, hops in ((soonest - 1, 2), (latest - 0.5, 2), (latest + 0.5, 1)):
            result = play(plan, quick | {"deceive.cooldown": [killed + ready - first] * 2})
            self.assertEqual(len(times(result, "hop")), hops)
            saved = latest - max(ready, soonest) if hops == 2 else 0
            self.assertAlmostEqual(times(walked, "arrive", "Raptors")[0] - times(result, "arrive", "Raptors")[0], saved)

    # Below, the first attack takes 150 of the 250 health of Red Buff. The companion does the rest some seconds later.
    LATER = {"red_brambleback.health": 250, "companion.hit_level_1": 100, "companion.hit_level_18": 100, "companion.last_hits": 1}

    def test_deceive_can_come_on_the_way(self):
        # Red Buff dies while he walks to the Krugs, and only then he learns Deceive. After 3 s it is still worth the wait at the
        # wall. Just before he would arrive on foot, it is too late.
        way, before, after = (part / 400 for part in MAP.legs["blue", "Red Buff", "Krugs"])
        reach, landing = MAP.reach["Red Buff"] / 400, 0.125 + max(0, after - MAP.reach["Krugs"] / 400)
        wall, on_foot = before - reach, walk("Red Buff", "Krugs") / 400
        self.assertTrue(1 < wall < 3 < on_foot - landing)
        for dies, hops, arrives in ((1, [wall], wall + landing), (3, [3], 3 + landing), (on_foot - landing / 2, [], on_foot)):
            result = play(two_camps("Red Buff", "Krugs"), self.QUICK | self.LATER | {"model.companion_first_hit": dies})
            left = at(result, "leave").time
            self.assertAlmostEqual(left - RED, 0.2)
            self.assertAlmostEqual(at(result, "level").time - left, dies)
            self.assertEqual([round(time - left, 6) for time in times(result, "hop")], [round(time, 6) for time in hops])
            self.assertAlmostEqual(at(result, "arrive", "Krugs").time - left, arrives)

    def test_mana_can_come_on_the_way(self):
        # The first Deceive takes 600 of 1000 mana. Each buff brings 150 or nothing when it dies. For the second Deceive
        # he needs both, and Red Buff dies 3 s after he has left it.
        plan = Setup("blue", ("Blue Buff", "Red Buff", "Krugs"), (0, 0), (0,) * 6, "WQE", ())
        costs = {"deceive.mana": 600, "deceive.cooldown": [1, 1], "shiv.mana": 1000.5, "blue_sentinel.health": 100}
        for mana, hops in ((150, [3 + MAP.kill_delay]), (0, [])):
            brings = {"companion.kill_mana_base": mana, "companion.kill_scaling": 0, "model.companion_first_hit": 3}
            result = play(plan, self.QUICK | self.LATER | costs | brings)
            left = at(result, "leave", "Red Buff").time
            self.assertEqual([round(time - left, 6) for time in times(result, "hop", "Krugs")], [round(time, 6) for time in hops])

    def test_mana_is_kept_for_the_next_box(self):
        # The first box leaves 600 mana. A bottle for 300 at Krugs would leave too little for the box at Raptors, which
        # costs 400. So the bottle is only thrown if no more box is planned.
        costs = self.QUICK | {"box.mana": [400, 400], "shiv.mana": 300, "shiv.cooldown": 999}
        for later, thrown in ((0, ["Krugs"]), (1, [])):
            boxes = tuple(later * (camp == "Raptors") for camp in CAMPS)
            plan = Setup("blue", ("Red Buff", "Krugs", "Raptors"), (1, 0), boxes, "WEE", ())
            result = play(plan, costs)
            self.assertEqual([event.camp for event in result.events if event.kind == "shiv"], thrown)
            self.assertEqual(len(times(result, "box")), 1 + later)

    def test_a_box_goes_down_between_two_attacks(self):
        # He comes to Gromp and attacks after 0, 1 and 2 s, for 0.2 s each. The box takes 0.25 s. If it is ready before he
        # comes or during the first attack, he places it right after that one. If it is ready after 1.9 s, he starts then.
        plan = two_camps("Red Buff", "Gromp", early=(1, 0), later=1, skills="WEE")
        quick = self.QUICK | {"shiv.mana": 1000.5}
        without = play(plan, quick | {"box.cooldown": 999})
        first, there = at(without, "box").time, at(without, "arrive", "Gromp").time
        for ready, starts in ((-9, 0.2), (0.1, 0.2), (0.5, 0.5), (1.1, 1.2), (1.9, 1.9)):
            result = play(plan, quick | {"box.cooldown": there + ready - first})
            self.assertAlmostEqual(times(result, "box", "Gromp")[0] - 0.25, there + starts)
            self.assertAlmostEqual(at(result, "arrive", "Gromp").time, there)

    def test_a_box_goes_down_while_he_waits_for_mini_krugs(self):
        # His first two hits kill both krugs. The first Mini Krugs come after 5.2 s, and the box is ready after 3 s.
        weak = {"ancient_krug.health": 100, "krug.health": 100, "model.mini_spawn_delay": 5}
        weak |= {"box.single_damage": [0, 0], "box.area_damage": [0, 0], "box.monster_bonus": [0, 0]}
        plan = one_camp("Krugs", early=1, later=1)
        first = at(play(plan, weak | {"box.cooldown": 999}), "box").time
        result = play(plan, weak | {"box.cooldown": GROMP + 3 - first})
        self.assertAlmostEqual(times(result, "box")[1] - GROMP, 3.25)

    def test_a_box_and_a_throw_come_as_soon_as_their_mana_is_there(self):
        # The early box leaves 400 of 1000 mana. The next spell costs 600, too, and that is there 0.6 s after the fight has
        # started. His attacks start after 0 and 1 s, so he uses it in between: with 0.25 s of casting, it is done after 0.85 s.
        costs = {"box.mana": [600, 600], "shiv.mana": 600, "shiv.cast_time": 0.25, "companion.mana_regen_base": 1e-6}
        for plan, changes, spell, camp in (
            (one_camp("Red Buff", early=1, later=1), costs, "box", "Red Buff"),
            (two_camps("Red Buff", "Blue Buff", early=(1, 0), skills="WEE"), costs | self.QUICK, "shiv", "Blue Buff"),
        ):
            before = play(plan, changes)
            start = max(RED, at(before, "arrive", camp).time)
            regeneration = 200 / (start + 0.6 - at(before, "box").time)
            result = play(plan, changes | {"shaco.mana_regen": regeneration})
            self.assertAlmostEqual(times(result, spell)[-1] - start, 0.85, places=4)

    def test_smite_comes_back(self):
        # Smite starts with one charge. The clock of the second one starts at 0:40 and needs 60 s, so it is there at 1:40.
        plan = two_camps("Red Buff", "Blue Buff", skills="WEE", smite=("Red Buff", "Blue Buff"))
        tough = self.QUICK | {"blue_sentinel.health": 9000, "smite.recharge_starts": 40, "smite.recharge": 60}
        first, second = times(play(plan, tough), "smite")
        self.assertEqual(first, RED)
        self.assertTrue(100 <= second <= 100.2, second)  # a hit that has begun lands first
        # With two charges at the start, only the cooldown between two uses counts.
        first, second = times(play(plan, tough | {"smite.start_charges": 2, "smite.cooldown": 30}), "smite")
        self.assertTrue(RED + 30 <= second <= RED + 30.2, second)
        # The clock goes on after each charge. With 20 s from 0:40, the third one is there at 1:20.
        plan = Setup("blue", ("Red Buff", "Blue Buff", "Gromp"), (0, 0), (0,) * 6, "WEE", ("Red Buff", "Blue Buff", "Gromp"))
        fast = self.QUICK | {"blue_sentinel.health": 300, "gromp.health": 9000, "smite.recharge_starts": 40, "smite.recharge": 20}
        third = times(play(plan, fast | {"smite.cooldown": 0}), "smite")[2]
        self.assertTrue(80 <= third <= 80.2, third)

    def test_smite_is_only_for_large_monsters(self):
        # The companion kills the large wolf at its first hit. When the second charge is there, only small wolves are left.
        plan = two_camps("Red Buff", "Wolves", skills="WEE", smite=("Red Buff", "Wolves"))
        wolves = self.QUICK | {"murk_wolf.health": 5000, "companion.hit_level_1": 1, "companion.hit_level_18": 1}
        for health, camps in ((1, ["Red Buff"]), (5000, ["Red Buff", "Wolves"])):
            again = {"greater_murk_wolf.health": health, "smite.recharge_starts": 40, "smite.recharge": 60}
            result = play(plan, wolves | again)
            self.assertEqual([event.camp for event in result.events if event.kind == "smite"], camps)
            self.assertGreater(result.time, 100)


class Buffs(unittest.TestCase):
    def test_red_buff_burns_and_heals(self):
        # One hit kills Red Buff, which has cost no health. Gromp then hits once for 500. An attack comes every 1.25 s, and
        # each one burns for 5 at once and for 5 more after 1 s. So Gromp loses 150 + 10, then 110 per attack: 930 after
        # eight attacks, and the ninth is the last. That is 9 burns of 10 less the last one.
        slower = {"shaco.attack_speed": 0.8, "red_brambleback.health": 100, "crests.red_burn": 5, "crests.red_burn_instances": 3}
        result = play(two_camps("Red Buff", "Gromp", skills="WEE"), slower | {"shiv.mana": 1000.5})
        self.assertAlmostEqual(result.damage["red burn"], 8 * 10)
        self.assertAlmostEqual(result.damage["attacks"], 100 + 150 + 7 * 100 + 70)
        # With 5 s between two attacks each burn runs out: 5 at once and 5 after each of the next two seconds. Gromp loses
        # 150 + 15 and then 115 per attack, so 30 are left for the ninth hit, and the eight before it have burned for 15.
        result = play(two_camps("Red Buff", "Gromp", skills="WEE"), slower | {"shaco.attack_speed": 0.2, "shiv.mana": 1000.5})
        self.assertAlmostEqual(result.damage["red burn"], 8 * 15)
        self.assertAlmostEqual(result.damage["attacks"], 100 + 150 + 7 * 100 + 30)

        # One hit of 500 by Gromp, then 1% of the full health comes back per second.
        heals = {"crests.red_regen_share": [0.01] * 5, "gromp.attack_speed": 0.1, "gromp.attack_damage": 500, "model.potion_below": 0}
        result = play(two_camps("Red Buff", "Gromp", skills="WEE"), slower | heals | {"shiv.mana": 1000.5})
        hit = at(result, "arrive", "Gromp").time + 0.25 + 3  # it turns on Shaco when his first hit lands
        self.assertAlmostEqual(result.health, 500 + 10 * (result.time - hit))
        # Red Buff hits him once for 500 and dies after 1.2 s. The buff ends 5 s later and has brought 50.
        ends = {"red_brambleback.health": 250, "red_brambleback.attack_damage": 500, "crests.duration": 5, "model.potion_below": 0}
        result = play(two_camps("Red Buff", "Gromp", skills="WEE"), ends | {"crests.red_regen_share": [0.01] * 5})
        self.assertAlmostEqual(result.health, 500 + 50)

    def test_blue_buff_brings_mana_and_shorter_cooldowns(self):
        # 5 mana per second and 1% of 1000, so 15. A haste of 100 halves the cooldown of the box.
        blue = {"blue_sentinel.health": 100, "crests.blue_mana_flat": 5, "crests.blue_mana_share": 0.01, "crests.blue_haste": 100}
        costs = {"box.mana": [300, 300], "box.cooldown": 15, "shiv.mana": 1000.5}
        for levels in ({}, {"experience.for_level": [9000, 9001, 9002, 9003]}):  # with and without a new level for the kill
            result = play(two_camps("Blue Buff", "Wolves", early=(1, 0), later=2, skills="WEE"), blue | costs | levels)
            _, first, second = (event for event in result.events if event.kind == "box")
            killed = at(result, "cleared", "Blue Buff")
            self.assertAlmostEqual(killed.mana, 1000 - 300, delta=0.5)  # the companion gives a little while he waits
            self.assertAlmostEqual(first.mana, killed.mana + 15 * (first.time - killed.time) - 300, delta=0.02)
            self.assertTrue(7.74 < second.time - first.time < 9, second.time - first.time)  # the cast takes 0.25 s

    def test_haste_shortens_the_other_cooldowns_too(self):
        # The same haste. A throw takes 0.25 s and has 8 s, so there are 4.25 s from one to the next. Deceive has 28 s: 14 s
        # after the first one it is back, about 1 s after he has left Red Buff.
        blue = {"blue_sentinel.health": 100, "crests.blue_haste": 100, "experience.for_level": [1, 9000, 9001, 9002]}
        shiv = {"shiv.cooldown": 8, "shiv.cast_time": 0.25, "shiv.damage": [0, 0], "shiv.behind_level_1": 0}
        first, second = times(play(two_camps("Blue Buff", "Gromp", skills="WEQ"), blue | shiv), "shiv")[:2]
        self.assertAlmostEqual(second - first, 4.25)
        plan = Setup("blue", ("Blue Buff", "Red Buff", "Raptors"), (0, 0), (0,) * 6, "WQE", ())
        first, second = times(play(plan, blue | {"red_brambleback.health": 100, "deceive.cooldown": [28, 28]}), "hop")
        self.assertAlmostEqual(second - first, 14)

    def test_a_second_rank_counts(self):
        # Red Buff brings two levels, and both go into one skill. With its first rank alone, nothing below would happen.
        levels = {"red_brambleback.health": 100, "experience.for_level": [1, 2, 9001, 9002]}
        # A box without damage has woken Gromp, so only the stealth brings Shaco behind it: 100 + 50 + 100.
        deceive = {"deceive.damage": [0, 100], "deceive.stealth": [0, 99], "deceive.cooldown": [999, 0.5]}
        deceive |= {"deceive.bonus_ad_ratio": 0, "deceive.behind_factor": 1, "gromp.health": 250}
        awake = {"box.single_damage": [0, 0], "box.monster_bonus": [0, 0], "box.fear": 0, "model.patience": 99}
        result = play(two_camps("Red Buff", "Gromp", early=(0, 1), skills="WQQ"), levels | deceive | awake)
        self.assertAlmostEqual(result.time - at(result, "arrive", "Gromp").time, 0.2)
        plan = Setup("blue", ("Red Buff", "Blue Buff", "Gromp"), (0, 0), (0,) * 6, "WQQ", ())
        self.assertEqual(len(times(play(plan, levels | deceive | {"blue_sentinel.health": 100}), "hop")), 2)
        shiv = {"shiv.damage": [0, 300], "shiv.bonus_ad_ratio": 0, "shiv.behind_level_1": 0, "shiv.behind_level_18": 0, "shiv.cooldown": 999}
        result = play(two_camps("Red Buff", "Gromp", skills="WEE"), levels | shiv)
        self.assertAlmostEqual(result.damage["Two-Shiv Poison"], 300)
        # The early box leaves 600 of 1000 mana for the next one.
        for cost, boxes in ((600, 2), (601, 1)):
            result = play(
                two_camps("Red Buff", "Gromp", early=(1, 0), later=1, skills="WEW"), levels | {"box.mana": [400, cost], "shiv.mana": 1000.5}
            )
            self.assertEqual(len(times(result, "box")), boxes)
        # A throw at Blue Buff takes 50 of 900 mana. The rest has to be enough for the box at Gromp.
        plan = Setup("blue", ("Red Buff", "Blue Buff", "Gromp"), (1, 0), (0, 1, 0, 0, 0, 0), "WEW", ())
        for cost, thrown in ((850, 1), (851, 0)):
            result = play(plan, levels | {"box.mana": [100, cost], "shiv.mana": 50, "shiv.cooldown": 999})
            self.assertEqual(len(times(result, "shiv", "Blue Buff")), thrown)

    def test_a_monster_dies_only_once(self):
        # A billionth of its health is left, which counts as dead. Then the red buff must not burn it, too.
        plan = Setup("blue", ("Red Buff", "Gromp", "Blue Buff"), (0, 0), (0,) * 6, "WEE", ())
        almost = {"red_brambleback.health": 100, "gromp.health": 150 + 5e-10, "crests.red_burn": 5, "shiv.mana": 1000.5}
        result = play(plan, almost)
        self.assertAlmostEqual(at(result, "cleared", "Gromp").time - at(result, "arrive", "Gromp").time, 0.2)
        self.assertEqual(times(result, "cleared"), sorted(set(times(result, "cleared"))))


class Ways(unittest.TestCase):
    # On its fast start Shaco runs at 400 + 400 units per second. The soft caps leave 415 + 0.8 x 75 + 0.5 x 310 = 630.
    START = {
        "movement.homestart_bonus": 1.0, "movement.homestart_time": 5,
        "movement.soft_cap_1": 415, "movement.soft_cap_1_keep": 0.8, "movement.soft_cap_2": 490, "movement.soft_cap_2_keep": 0.5,
    }  # fmt: skip

    def test_the_way_from_the_base(self):
        result = play(one_camp("Red Buff"), self.START)
        way = MAP.base["blue", "Red Buff"] - MAP.reach["Red Buff"]
        gone = at(result, "arrive").time - at(result, "leave base").time
        self.assertAlmostEqual(gone, 5 + (way - 5 * 630) / 400)

    def test_an_early_box_at_the_second_camp_is_a_detour(self):
        result = play(two_camps("Red Buff", "Raptors", early=(0, 1)), self.START | {"box.lifetime": 99, "box.cast_range": 500})
        placed, arrived = at(result, "box").time, at(result, "arrive", "Red Buff").time
        way = MAP.base["blue", "Raptors"] - 500
        self.assertAlmostEqual(placed - at(result, "leave base").time, 5 + (way - 5 * 630) / 400 + 0.25)
        way = MAP.legs["blue", "Raptors", "Red Buff"][0] - MAP.reach["Red Buff"]
        self.assertAlmostEqual(arrived - placed, way / 400)

    def test_from_camp_to_camp(self):
        result = play(two_camps("Red Buff", "Krugs", skills="WEQ"), {})
        gone = at(result, "arrive", "Krugs").time - at(result, "cleared", "Red Buff").time
        self.assertAlmostEqual(gone, walk("Red Buff", "Krugs") / 400)

    def test_raptors_walk_to_red_buff(self):
        # The box at Raptors is empty after 5 s. Then they walk 450 units per second, and stay for 3 s.
        tough = {"red_brambleback.health": 3000, "crimson_raptor.move_speed": 450, "raptor.health": 100}
        result = play(two_camps("Red Buff", "Raptors", early=(0, 1)), tough)
        self.assertAlmostEqual(at(result, "pulled").time - RED, 5.0)
        way = MAP.legs["blue", "Raptors", "Red Buff"][0]
        self.assertAlmostEqual(at(result, "joined").time - at(result, "pulled").time, way / 450)
        self.assertAlmostEqual(at(result, "resets").time - at(result, "joined").time, 3.0)
        calm = play(two_camps("Red Buff", "Raptors", early=(0, 1)), tough | {"model.raptors_walk_to_red": False})
        self.assertEqual(times(calm, "pulled"), [])

    # The large raptor comes to Red Buff 5 s after the camps appear, plus the way. The box has taken 420 of its health. The small
    # ones are dead by then, because they have 100.
    RAPTORS = {"crimson_raptor.move_speed": 450, "raptor.health": 100, "shiv.mana": 1000.5}

    def test_raptors_at_red_buff_fight_and_heal_at_home(self):
        # The large one hits 0.6 s after it comes and 2 s later. At home it heals 10 per second until he comes, all of which he
        # has to take away again.
        fierce = {"crimson_raptor.attack_damage": 100, "crimson_raptor.attack_speed": 0.5, "red_brambleback.health": 3000}
        heals = {"monsters_common.reset_heal": 0.01, "monsters_common.reset_time": 99}
        result = play(two_camps("Red Buff", "Raptors", early=(0, 1), skills="WEE"), self.RAPTORS | fierce | heals)
        home = at(result, "resets")
        self.assertAlmostEqual(home.health, 1000 - 2 * 100)
        alone = at(result, "arrive", "Raptors").time - home.time
        self.assertAlmostEqual(sum(result.damage.values()), 3000 + 1000 + 5 * 100 + 10 * alone)

    def test_shaco_waits_at_red_buff_for_the_raptors(self):
        # Red Buff is dead when they come. A weak raptor dies in his first attack. A strong one goes home after 3 s, and he
        # follows it at once.
        plan = two_camps("Red Buff", "Raptors", early=(0, 1), skills="WEE")
        result = play(plan, self.RAPTORS | {"red_brambleback.health": 900, "crimson_raptor.health": 500})
        self.assertAlmostEqual(at(result, "cleared", "Raptors").time - at(result, "joined").time, 0.2)
        slow = {"red_brambleback.health": 800, "crimson_raptor.health": 5000, "shaco.attack_speed": 0.8}
        result = play(plan, self.RAPTORS | slow)
        way = at(result, "arrive", "Raptors").time - at(result, "joined").time - 3
        self.assertAlmostEqual(way, walk("Red Buff", "Raptors") / 400)
        # The second box at Red Buff goes down after 5.7 s and is armed 2 s later. Red Buff is dead by then, so it waits too.
        plan = plan._replace(later=tuple(2 * (camp == "Red Buff") for camp in CAMPS))
        result = play(plan, self.RAPTORS | {"red_brambleback.health": 1300, "box.cooldown": 5})
        self.assertLess(at(result, "cleared", "Red Buff").time - RED, 7.7)
        self.assertAlmostEqual(times(result, "springs", "Red Buff")[1], at(result, "joined").time)
        # If he is already on his way to them, they stay where they are.
        result = play(plan, self.RAPTORS | {"red_brambleback.health": 100, "shaco.move_speed": 200})
        self.assertGreater(at(result, "arrive", "Raptors").time - RED, 5)
        self.assertEqual(times(result, "pulled"), [])


if __name__ == "__main__":
    unittest.main()
