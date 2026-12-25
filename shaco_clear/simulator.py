"""Plays one first clear on the game clock and returns what happened.

Box shots, monster attacks, companion hits and burns wait in one queue, sorted by time. Shaco acts
in between by the fixed rules in `_travel` and `_fight`. Nothing is random, so the same setup always
gives the same clear.
"""
from __future__ import annotations

from heapq import heappop, heappush
from math import exp, inf, log
from typing import NamedTuple

from .data import CAMPS, SIDES
from .rules import Kind, Rules

SOURCES = ("boxes", "attacks", "companion", "Smite", "Two-Shiv Poison", "red burn")
# An early box goes down so late that it still stands this long after the camp appears.
SPARE = 0.5
TINY = 1e-9


class Setup(NamedTuple):
    """Everything the player decides before the game starts."""

    side: str  # the map side, that is your team: "blue" or "red"
    order: tuple  # the camps in the order you clear them, so order[0] is the camp you start on
    early: tuple  # boxes placed before the camps appear: (at the first camp, at the second camp)
    later: tuple  # boxes placed once you get there: one number per camp, in the order of CAMPS
    skills: str  # the abilities taken at levels 1, 2 and 3, for example "WQW"
    smite: tuple  # the camps whose large monster gets Smite


class Event(NamedTuple):
    time: float
    kind: str
    camp: str
    detail: object
    health: float
    mana: float
    level: int


class Result(NamedTuple):
    setup: Setup
    ok: bool
    time: float  # the game clock when the last monster died. A failed clear counts as the time limit.
    reason: str  # empty, or why the clear failed
    level: int
    health: float
    mana: float
    damage: dict  # what the monsters lost to each source
    events: tuple  # only filled when the clear is recorded
    samples: tuple  # (time, health, most health, mana, most mana), only when recorded


def simulate(setup: Setup, rules: Rules, record: bool = False) -> Result:
    """Play the clear. With `record` the result also holds the timeline."""
    return _Clear(setup, rules, record).play()


class _Over(Exception):
    """The clear has ended, well or badly."""


class _Monster:
    __slots__ = ("kind", "home", "place", "health", "feared_until", "fresh", "burn")

    def __init__(self, kind: Kind, home: str, fresh: bool = True):
        self.kind = kind
        self.home = home  # the camp it belongs to
        self.place = home  # the camp it stands at, or empty while it walks
        self.health = kind.health
        self.feared_until = 0.0
        self.fresh = fresh  # not fighting yet
        self.burn = 0


class _Box:
    __slots__ = ("place", "rank", "gone_at", "shots", "next_shot")

    def __init__(self, place: str, rank: int, gone_at: float, shots: int):
        self.place = place
        self.rank = rank  # 0 for the first rank
        self.gone_at = gone_at
        self.shots = shots
        self.next_shot = 0.0


class _Clear:
    def __init__(self, setup: Setup, rules: Rules, record: bool):
        _refuse_nonsense(setup)
        self.setup, self.rules, self.record = setup, rules, record
        self.now = 0.0
        self.queue: list = []
        self.count = 0  # keeps events at the same time in the order they were added
        self.wake = False  # something happened that Shaco may react to
        self.ok, self.reason = False, ""
        self.damage = dict.fromkeys(SOURCES, 0.0)
        self.events: list = []
        self.samples: list = []

        # Shaco
        self.level = 1
        self.stats = rules.levels[0]
        self.experience = 0
        self.health = float(self.stats.max_health)
        self.mana = float(self.stats.max_mana)
        self.settled = 0.0  # the time for which health and mana were last worked out
        self.ranks = {"Q": 0, "W": 0, "E": 0}
        self.ready = {"Q": 0.0, "W": 0.0, "E": 0.0, "attack": 0.0, "smite": 0.0}
        self.unseen_until = self.empowered_until = 0.0
        self.place = None  # the camp he stands at, or None while he walks
        self.fighting = False
        self.fight = 0  # counts the fights, so that leftovers of old ones are ignored
        self.next_hit = 0.0  # when the companion hits next in this fight
        self.hits_left = {}  # by fight, how often the companion still hits after Shaco's last attack
        self.charges = rules.smite_start
        self.marked = set(setup.smite)
        self.first_large = True
        self.potion = True
        self.potion_until = self.blue_until = self.red_until = 0.0
        self.plan = dict(zip(CAMPS, setup.later))  # boxes still to be placed at each camp

        # The jungle
        self.there = dict.fromkeys(CAMPS, False)
        self.at = {camp: [] for camp in CAMPS}  # living monsters by the camp where they stand
        self.left = {camp: len(rules.monsters[camp]) for camp in setup.order}  # still to be killed
        self.minis = {camp: [] for camp in CAMPS}  # (time, number) of Mini Krugs about to appear
        self.waiting = {camp: [] for camp in CAMPS}  # armed boxes that nothing has touched
        self.sprung = {camp: [] for camp in CAMPS}  # boxes that are firing
        self.healing = {}  # camps that gave up, with the time at which they began to heal
        self.coming = None  # the camp to which pulled monsters are walking

        self.ranks[setup.skills[0]] = 1
        self._rates()
        for camp in setup.order:
            self._push(rules.spawn[camp], self._appear, camp)
        self._push(rules.smite_clock + rules.smite_recharge, self._charge, None)
        self._push(rules.give_up, self._give_up, None)

    # ---- the clock ---------------------------------------------------------------------------

    def _push(self, when: float, what, about) -> None:
        self.count += 1
        heappush(self.queue, (when, self.count, what, about))

    def _run(self, until: float) -> bool:
        """Let the world go on. False means that something woke Shaco before `until`."""
        queue = self.queue
        while queue and queue[0][0] <= until:
            self.now, _, what, about = heappop(queue)
            what(about)
            if self.wake:
                self.wake = False
                return False
        self.now = until
        return True

    def _wait(self, until: float) -> None:
        while not self._run(until):
            pass

    def _note(self, kind: str, camp: str = "", detail=None) -> None:
        if self.record:
            self._settle()
            self.events.append(Event(self.now, kind, camp, detail, self.health, self.mana, self.level))

    def _end(self, ok: bool, reason: str) -> None:
        self.ok, self.reason = ok, reason
        self._settle()
        self._note("done" if ok else "failed", detail=reason)
        raise _Over

    def _give_up(self, _) -> None:
        self._end(False, "not done in time")

    # ---- Shaco's health, mana and level --------------------------------------------------------

    def _settle(self) -> None:
        """Bring health and mana up to now. The rates do not change between two calls."""
        passed = self.now - self.settled
        if passed > 0:
            self.settled = self.now
            health = self.health + self.health_rate * passed
            most = self.stats.max_health
            self.health = health if health < most else most
            self.mana = self._mana_in(passed, self.mana)
        if self.record:
            self.samples.append((self.now, self.health, self.stats.max_health, self.mana, self.stats.max_mana))

    def _mana_in(self, seconds: float, mana: float) -> float:
        """Mana after some seconds. Part of the regeneration is a share of what is missing."""
        share = self.stats.mana_share
        level = self.mana_rate / share
        missing = (self.stats.max_mana - mana + level) * exp(-share * seconds) - level
        return self.stats.max_mana - missing if missing > 0 else self.stats.max_mana

    def _rates(self, _=None) -> None:
        self._settle()
        rules, stats = self.rules, self.stats
        self.health_rate = stats.health_regen
        self.mana_rate = stats.mana_regen
        if self.fighting:
            self.health_rate += stats.companion_heal
        if self.now < self.potion_until - TINY:
            self.health_rate += rules.potion_rate
        if self.now < self.red_until - TINY:
            self.health_rate += stats.red_heal
        if self.now < self.blue_until - TINY:
            self.mana_rate += stats.blue_mana

    def _gain(self, amount: float) -> None:
        self.experience += amount
        rules = self.rules
        while self.level <= len(rules.for_level) and self.experience >= rules.for_level[self.level - 1]:
            self._settle()
            old, self.stats = self.stats, rules.levels[self.level]
            self.level += 1
            self.health += self.stats.max_health - old.max_health
            self.mana += self.stats.max_mana - old.max_mana
            skill = self._skill(self.level)
            self.ranks[skill] += 1
            self._rates()
            self._note("level", detail=(self.level, skill))

    def _skill(self, level: int) -> str:
        """Levels 1 to 3 follow the setup. After that, whatever is still missing comes first."""
        if level <= 3:
            return self.setup.skills[level - 1]
        return next((skill for skill in "EQ" if not self.ranks[skill]), "W")

    def _cooldown(self, seconds: float) -> float:
        haste = self.rules.haste + (self.rules.blue_haste if self.now < self.blue_until else 0)
        return seconds * 100 / (100 + haste)

    def _seconds_to(self, mana: float) -> float:
        """How long it takes until there is this much mana."""
        self._settle()
        if mana <= self.mana + 1e-6:  # a wait for just enough mana can end a hair too early
            return 0.0
        if mana > self.stats.max_mana:
            return inf
        share = self.stats.mana_share
        level = self.mana_rate / share
        return log((self.stats.max_mana - self.mana + level) / (self.stats.max_mana - mana + level)) / share

    def _pay(self, cost: float) -> None:
        self._settle()
        self.mana = max(0.0, self.mana - cost)

    def _affordable(self, cost: float, seconds: float = 0.0) -> float:
        """The first moment, in seconds from now, when a spell can be paid without delaying the next planned box.

        It is not earlier than `seconds` from now.
        """
        when = max(seconds, self._seconds_to(cost))
        if when == inf or not any(number and self.left.get(camp) for camp, number in self.plan.items()):
            return when
        box, ready = self.rules.box_mana[self.ranks["W"] - 1], self.ready["W"] - self.now
        if when < ready and self._mana_in(ready - when, self._mana_in(when, self.mana) - cost) >= box:
            return when
        return max(when, ready, self._seconds_to(cost + box))

    def _hurt_shaco(self, kind: Kind) -> None:
        self._settle()
        raw = kind.attack + kind.share * self.health
        self.health -= raw * (self.stats.resist if kind.magic_attack else self.stats.armor)
        if self.health <= 0:
            self.health = 0.0
            self._end(False, f"killed by the {kind.title}")
        if self.potion and self.health < self.rules.potion_below * self.stats.max_health:
            self.potion = False
            self.potion_until = self.now + self.rules.potion_time
            self._rates()
            self._push(self.potion_until, self._rates, None)
            self._note("potion")

    # ---- monsters ------------------------------------------------------------------------------

    def _appear(self, camp: str) -> None:
        self.there[camp] = True
        self.at[camp] = [_Monster(kind, camp) for kind in self.rules.monsters[camp]]
        self._note("appear", camp)
        self._touch(camp)

    def _minis_appear(self, about) -> None:
        camp, number = about
        self.minis[camp].pop(0)
        for _ in range(number):
            mini = _Monster(self.rules.mini, camp, fresh=False)
            self.at[camp].append(mini)
            if self.fighting and self.place == camp:
                self._push(self.now + mini.kind.windup, self._monster_attacks, (mini, self.fight))
        self._touch(camp)
        self.wake = True

    def _hurt(self, monster: _Monster, damage: float, source: str) -> None:
        monster.health -= damage
        self.damage[source] += damage
        if monster.health <= TINY:
            self.damage[source] += monster.health  # only what was left to lose counts
            monster.health = 0.0
            self._dies(monster)

    def _dies(self, monster: _Monster) -> None:
        rules, kind, home, place = self.rules, monster.kind, monster.home, monster.place
        self.wake = True
        self.at[place].remove(monster)
        self.left[home] += kind.splits - 1
        if kind.splits:
            when = self.now + max(TINY, rules.mini_delay)  # after every other hit of this moment
            self.minis[home].append((when, kind.splits))
            self._push(when, self._minis_appear, (home, kind.splits))
        gained = kind.experience
        if kind.large:
            gained += rules.treat + (rules.first_treat if self.first_large else 0)
            self.first_large = False
            self._push(self.now + rules.kill_delay, self._kill_heals, None)
        if kind.crest:
            until = self.now + rules.crest_time
            if kind.crest == "blue":
                self.blue_until = until
            else:
                self.red_until = until
            self._rates()
            self._push(until, self._rates, None)
        if not self.left[home]:
            self._note("cleared", home, place)
        self._gain(gained)
        if not any(self.left.values()):
            self._end(True, "")

    def _kill_heals(self, _) -> None:
        """The companion turns a large kill into health and mana, more of it the more is missing."""
        self._settle()
        stats, scaling = self.stats, self.rules.kill_scaling
        missing = 1 - self.health / stats.max_health
        self.health = min(stats.max_health, self.health + stats.kill_heal * min(1.0, scaling * missing))
        missing = 1 - self.mana / stats.max_mana
        self.mana = min(stats.max_mana, self.mana + stats.kill_mana * (1 + scaling * missing))
        self._settle()
        self.wake = True

    def _monster_attacks(self, about) -> None:
        monster, fight = about
        if monster.health <= 0 or fight != self.fight or monster.place != self.place:
            return
        earliest = monster.feared_until + monster.kind.windup
        if self.now < earliest - TINY:  # it was feared, so it has to start its attack again
            self._push(earliest, self._monster_attacks, about)
            return
        self._hurt_shaco(monster.kind)
        self._push(self.now + monster.kind.period, self._monster_attacks, about)

    def _engage(self) -> None:
        """The monsters at Shaco's place turn on him, and the companion joins in."""
        self.fighting = True
        self.fight += 1
        self.hits_left[self.fight] = 0
        self._rates()
        self.next_hit = self.now + self.rules.companion_first
        self._push(self.next_hit, self._companion_hits, (self.place, self.fight))
        for monster in self.at[self.place]:
            monster.fresh = False
            start = max(self.now, monster.feared_until)
            self._push(start + monster.kind.windup, self._monster_attacks, (monster, self.fight))

    def _companion_hits(self, about) -> None:
        """One hit on every monster at a camp. It stops soon after Shaco has gone on to the next camp."""
        camp, fight = about
        here, left = self.fighting and fight == self.fight, self.hits_left[fight]
        if not here and not left:
            return
        self.hits_left[fight] = max(0, left - 1)
        for monster in self.at[camp][:]:
            if self.rules.companion_feared or monster.feared_until <= self.now:
                self._hurt(monster, self.stats.companion_hit, "companion")
        again = self.now + self.rules.companion_every
        if here:
            self.next_hit = again
            if not left:
                self.wake = True  # he did not count on this hit, so perhaps he can leave now
        self._push(again, self._companion_hits, about)

    # ---- monsters that Shaco leaves alone --------------------------------------------------------

    def _left_alone(self, camp: str) -> None:
        """The last box at a camp has stopped, some monsters live, and Shaco is elsewhere."""
        rules = self.rules
        if rules.pull and camp == "Raptors" and self.place == "Red Buff":
            walkers, self.at[camp] = self.at[camp], []
            self.coming = self.place
            way = rules.legs[self.setup.side, camp, self.place][0]
            self._push(self.now + way / rules.pull_speed, self._pulled, walkers)
            self._note("pulled", camp, tuple((monster.kind.title, monster.health) for monster in walkers))
        else:
            self._push(self.now + rules.patience, self._loses_patience, camp)

    def _loses_patience(self, camp: str) -> None:
        if self.place != camp and self.at[camp] and not self.sprung[camp]:
            for monster in self.at[camp]:
                monster.fresh = True
            self.healing[camp] = self.now
            self._note("resets", camp)

    def _pulled(self, walkers: list) -> None:
        """The raptors reach Red Buff, where Shaco has waited for them. They stay as long as their patience lasts."""
        camp, self.coming = self.coming, None
        self.wake = True
        for monster in walkers:
            monster.place = camp
            self.at[camp].append(monster)
            if self.fighting:
                self._push(self.now + monster.kind.windup, self._monster_attacks, (monster, self.fight))
        self._note("joined", camp, tuple((monster.kind.title, monster.health) for monster in walkers))
        self._touch(camp)
        self._push(self.now + self.rules.patience, self._walk_home, walkers)

    def _walk_home(self, walkers: list) -> None:
        alive = [monster for monster in walkers if monster.health > 0]
        if not alive:
            return
        for monster in alive:
            self.at[monster.place].remove(monster)
            monster.place, monster.fresh = monster.home, True
            self.at[monster.home].append(monster)
        self.healing[alive[0].home] = self.now
        self.wake = True
        self._note("resets", alive[0].home)

    def _stop_healing(self, camp: str) -> None:
        """Shaco reaches a camp that gave up earlier: work out how far it has healed."""
        since = self.healing.pop(camp, None)
        if since is None:
            return
        rules, passed = self.rules, self.now - since
        for monster in self.at[camp]:
            full = monster.kind.health
            healed = monster.health + rules.reset_heal * full * passed
            monster.health = full if passed >= rules.reset_time or healed > full else healed

    # ---- boxes ---------------------------------------------------------------------------------

    def _box_at(self, camp: str) -> float:
        """The first moment when cooldown and mana allow a planned box here."""
        if not self.plan[camp]:
            return inf
        return max(self.ready["W"], self.now + self._seconds_to(self.rules.box_mana[self.ranks["W"] - 1]))

    def _can_box(self, camp: str) -> bool:
        if not self.plan[camp] or self.now < self.ready["W"]:
            return False
        if self._box_at(camp) > self.now:
            self._note("no mana", camp)
            return False
        return True

    def _cast_box(self, camp: str, when: str) -> None:
        """Place a box. Mana is paid and the cooldown starts when the cast ends."""
        rules, rank = self.rules, self.ranks["W"] - 1
        self._wait(self.now + rules.reaction + rules.box_cast)
        self._pay(rules.box_mana[rank])
        self.ready["W"] = self.now + self._cooldown(rules.box_cooldown)
        self.plan[camp] -= 1
        self._push(self.now + rules.box_arm, self._box_arms, _Box(camp, rank, self.now + rules.box_life, rules.shots))
        self._note("box", camp, when)

    def _box_arms(self, box: _Box) -> None:
        if self.at[box.place]:
            self._springs(box)
        else:
            self.waiting[box.place].append(box)

    def _touch(self, camp: str) -> None:
        """Monsters have come to this place, so every armed box there goes off."""
        boxes, self.waiting[camp] = self.waiting[camp], []
        for box in boxes:
            if box.gone_at >= self.now:
                self._springs(box)

    def _springs(self, box: _Box) -> None:
        camp, rules = box.place, self.rules
        until = self.now + rules.fear
        for monster in self.at[camp]:
            monster.fresh = False
            monster.feared_until = max(monster.feared_until, until)
        self.sprung[camp].append(box)
        box.next_shot = self.now + rules.first_shot
        self._push(box.next_shot, self._box_fires, box)
        self._note("springs", camp)
        if self.place == camp and not self.fighting:
            self._engage()
        self.wake = True

    def _box_fires(self, box: _Box) -> None:
        targets = self.at[box.place]
        box.shots -= 1
        box.next_shot += self.rules.shot_interval
        if not box.shots:
            self.sprung[box.place].remove(box)
        if len(targets) == 1:
            self._hurt(targets[0], targets[0].kind.shot_one[box.rank], "boxes")
        else:
            for monster in targets[:]:
                self._hurt(monster, monster.kind.shot_many[box.rank], "boxes")
        if box.shots:
            self._push(box.next_shot, self._box_fires, box)
        elif self.place != box.place and self.at[box.place] and not self.sprung[box.place]:
            self._left_alone(box.place)

    def _dies_without_me(self, camp: str) -> bool:
        """True if the shots still to come from sprung boxes and the last hits of the companion kill everything here."""
        if not self.fighting or self.coming:
            return False
        rules, boxes, hit, left = self.rules, self.sprung[camp], self.stats.companion_hit, self.hits_left[self.fight]
        shots = rank = 0
        for box in boxes:
            shots += box.shots
            rank = max(rank, box.rank)
        for monster in self.at[camp]:
            if monster.home != camp or monster.health > shots * monster.kind.shot_one[rank] + left * hit:
                return False
        if not any(number for other, number in self.left.items() if other != camp):
            return False  # nowhere else to go, so stay and help
        # At the same moment the companion hits first. Do not count on it for Mini Krugs that appear just then.
        times = [(self.next_hit + rules.companion_every * number, None) for number in range(left)]
        times += [(box.next_shot + rules.shot_interval * number, box.rank) for box in boxes for number in range(box.shots)]
        alive = [[monster.kind, monster.health, monster.feared_until] for monster in self.at[camp]]
        minis = list(self.minis[camp])
        for when, rank in sorted(times, key=lambda blow: round(blow[0], 9)):
            while minis and minis[0][0] <= (when - TINY if rank is None else when):
                alive += [[rules.mini, rules.mini.health, 0.0] for _ in range(minis.pop(0)[1])]
            single = len(alive) == 1
            for one in alive:
                if rank is not None:
                    one[1] -= (one[0].shot_one if single else one[0].shot_many)[rank]
                elif rules.companion_feared or one[2] <= when:
                    one[1] -= hit
                if one[1] <= TINY and one[0].splits:
                    minis.append((when + max(TINY, rules.mini_delay), one[0].splits))
            alive = [one for one in alive if one[1] > TINY]
        return not alive and not minis

    # ---- Shaco's other tools ---------------------------------------------------------------------

    def _target(self, camp: str) -> _Monster:
        """The monster that takes the most hits. Pulled ones come first, because they do not stay."""
        monsters = self.at[camp]
        if len(monsters) == 1:
            return monsters[0]
        guests = [monster for monster in monsters if monster.home != camp]
        return max(guests or monsters, key=lambda monster: monster.health * monster.kind.toughness)

    def _from_behind(self, monster: _Monster) -> bool:
        return monster.fresh or monster.feared_until > self.now or self.unseen_until > self.now

    def _strikes(self) -> None:
        """A blow by Shaco himself. It starts the fight, and the companion hits a few more times after the last one."""
        if not self.fighting:
            self._engage()
        self.hits_left[self.fight] = self.rules.companion_last

    def _attack(self, camp: str) -> None:
        rules, stats, target = self.rules, self.stats, self._target(camp)
        if rules.reaction:
            self._wait(self.now + rules.reaction)
        behind = self._from_behind(target)
        empowered = self.now <= self.empowered_until
        self.ready["attack"] = self.now + stats.period
        land = self.now + stats.windup
        while target.health > 0 and target.place == camp:
            if self._run(land):
                break
        else:
            self.ready["attack"] = self.now  # the target is gone, so the attack is called off
            return
        damage = stats.attack + (stats.backstab if behind else 0)
        if empowered:
            damage += rules.deceive_damage[self.ranks["Q"] - 1] + stats.deceive
            damage *= rules.behind_factor if behind else 1
            self.empowered_until = 0.0
        self.unseen_until = 0.0
        self._strikes()
        self._hurt(target, damage * target.kind.physical, "attacks")
        if self.now < self.red_until and target.health > 0:
            target.burn += 1
            self._burns((target, target.burn))
            for tick in range(1, rules.burn_ticks + 1):
                self._push(self.now + tick, self._burns, (target, target.burn))

    def _burns(self, about) -> None:
        monster, number = about
        if monster.health > 0 and monster.burn == number:  # a newer hit starts the burn again
            self._hurt(monster, self.rules.burn, "red burn")
            self.wake = True  # perhaps he can leave now

    def _shiv_at(self) -> float:
        """The first moment when cooldown and mana allow a throw. After the next attack he thinks again anyway."""
        if not self.ranks["E"] or self.ready["E"] >= self.ready["attack"]:
            return inf
        return self.now + self._affordable(self.rules.shiv_mana, self.ready["E"] - self.now)

    def _shiv(self, camp: str) -> None:
        rules, stats, target = self.rules, self.stats, self._target(camp)
        behind = self._from_behind(target)
        thrown = self.now + rules.reaction + rules.shiv_cast
        while not self._run(thrown):
            if target.health <= 0 or target.place != camp:
                return  # called off, which costs nothing
        self._pay(rules.shiv_mana)
        self.ready["E"] = self.now + self._cooldown(rules.shiv_cooldown)
        self.unseen_until = 0.0
        damage = rules.shiv_damage[self.ranks["E"] - 1] + stats.shiv + (stats.shiv_behind if behind else 0)
        self._push(self.now + rules.reach[camp] / rules.shiv_speed, self._shiv_lands, (target, damage * target.kind.magic))
        self._note("shiv", camp)

    def _shiv_lands(self, about) -> None:
        monster, damage = about
        if monster.health > 0:
            if monster.place == self.place:
                self._strikes()
            weak = monster.health < self.rules.execute_below * monster.kind.health
            self._hurt(monster, damage * (self.rules.execute_factor if weak else 1), "Two-Shiv Poison")
            self.wake = True  # perhaps he can leave now

    def _charge(self, _) -> None:
        self.charges = min(self.rules.smite_max, self.charges + 1)
        self._push(self.now + self.rules.smite_recharge, self._charge, None)
        self.wake = True

    def _marked_here(self, camp: str) -> _Monster | None:
        """The large monster of a marked camp, if there is one and a charge for it."""
        if self.charges and self.marked:
            for monster in self.at[camp]:
                if monster.kind.large and monster.home in self.marked:
                    return monster
        return None

    def _smite(self, monster: _Monster) -> None:
        self.charges -= 1
        self.marked.remove(monster.home)
        self.ready["smite"] = self.now + self.rules.smite_cooldown
        self._note("smite", monster.home, (monster.kind.title, monster.health))
        self._strikes()
        self._hurt(monster, self.rules.smite_damage, "Smite")

    # ---- what Shaco does -------------------------------------------------------------------------

    def play(self) -> Result:
        order = self.setup.order
        try:
            self._open()
            here = order[0]
            for camp in order:
                if self.left[camp] and camp != here:
                    self._travel(here, camp)
                    here = camp
                if self.left[camp]:
                    self._fight(camp)
            self._wait(self.rules.give_up)  # the last boxes finish on their own
        except _Over:
            pass
        time = self.now if self.ok else self.rules.give_up
        return Result(
            self.setup, self.ok, time, self.reason, self.level, self.health, self.mana, self.damage,
            tuple(self.events), tuple(self.samples),
        )

    def _open(self) -> None:
        """From the base to the first camp, with a detour if boxes go to the second camp."""
        rules, order, side = self.rules, self.setup.order, self.setup.side
        at_first, at_second = self.setup.early
        first = order[0]
        self._wait(rules.leave_base)
        self._note("leave base")
        way = rules.base[side, first]
        if at_second:
            self._run_out(rules.base[side, order[1]] - rules.box_range)
            self._early_boxes(order[1], at_second)
            way = rules.legs[side, order[1], first][0]
        if at_first:
            self._run_out(way - rules.box_range)
            self._early_boxes(first, at_first)
            way = rules.box_range
        self._run_out(way - rules.reach[first])
        self._note("arrive", first)

    def _early_boxes(self, camp: str, number: int) -> None:
        """Place boxes as soon as the cooldown allows. What does not fit in is placed in the fight."""
        rules, spawn = self.rules, self.rules.spawn[camp]
        self.plan[camp] += number
        for _ in range(number):
            start = max(self.now, self.ready["W"], spawn - rules.box_life + SPARE - rules.box_cast)
            if start >= spawn:
                return
            self._wait(start)
            if not self._can_box(camp):
                return
            self._cast_box(camp, "early")

    def _run_out(self, distance: float) -> None:
        """Walk with the extra speed that the base gives for the first seconds."""
        rules = self.rules
        fast = max(0.0, rules.leave_base + rules.start_speed_time - self.now)
        seconds = min(fast, distance / rules.start_speed)
        self._wait(self.now + seconds + (distance - seconds * rules.start_speed) / rules.speed)

    def _travel(self, start: str, end: str) -> None:
        """Walk to the next camp. Use Deceive if it saves time, even after a short wait for its cooldown or for mana.

        While he walks, the last camp can still die and bring a level or mana. He has left it because he foresaw
        that, so he also knows which way to take and is at the right spot in time.
        """
        rules, speed = self.rules, self.rules.speed
        walk, before, after = rules.legs[self.setup.side, start, end]
        begun = self.now - rules.reach[start] * rules.stand / speed  # as if he came from the middle of the camp
        there = begun + (walk - rules.reach[end]) / speed
        rest = rules.hop_delay + max(0.0, after - rules.reach[end]) / speed
        while self.now < there:
            hop = inf
            if self.ranks["Q"]:
                hop = self.now + self._affordable(rules.hop_mana, max(begun + before / speed, self.ready["Q"]) - self.now)
            if hop > self.now or hop + rest >= there:
                self._run(hop if hop + rest < there else there)
                continue
            self._pay(rules.hop_mana)
            self.ready["Q"] = self.now + self._cooldown(rules.hop_cooldown[self.ranks["Q"] - 1])
            self.unseen_until = self.now + rules.stealth[self.ranks["Q"] - 1]
            self.empowered_until = self.unseen_until + rules.grace
            self._note("hop", end, start)
            self._wait(self.now + rest)
            break
        self._note("arrive", end)

    def _fight(self, camp: str) -> None:
        """Fight at a camp until it is dead, or until it will die without Shaco."""
        ready, here = self.ready, self.at
        self.place = camp
        while not self.there[camp]:
            self._run(self.rules.spawn[camp])
        self._stop_healing(camp)
        if not self.fighting and any(not monster.fresh for monster in here[camp]):
            self._engage()
        while here[camp] or self.minis[camp] or self.coming == camp:
            if self._dies_without_me(camp):
                self._note("leave", camp, (len(self.sprung[camp]), self.hits_left[self.fight]))
                break
            marked = self._marked_here(camp)
            if marked and self.now >= ready["smite"]:
                self._smite(marked)
            elif here[camp] and self.now >= ready["attack"]:
                self._attack(camp)
            elif self._can_box(camp):
                self._cast_box(camp, "in the fight")
            elif not here[camp]:  # Mini Krugs or raptors are on their way
                self._run(min(self.now + 1, self._box_at(camp)))
            else:
                shiv = self._shiv_at()
                if shiv <= self.now:
                    self._shiv(camp)
                else:
                    self._run(min(ready["attack"], self._box_at(camp), shiv, ready["smite"] if marked else inf))
        self.fighting = False
        self.place = None
        self._rates()


def _refuse_nonsense(setup: Setup) -> None:
    if setup.side not in SIDES:
        raise ValueError(f"the map side must be blue or red, not {setup.side!r}")
    if not setup.order or len(set(setup.order)) != len(setup.order) or not set(setup.order) <= set(CAMPS):
        raise ValueError(f"the order must name different camps, not {setup.order!r}")
    if len(setup.early) != 2 or min(setup.early) < 0 or (setup.early[1] and len(setup.order) < 2):
        raise ValueError(f"early needs the boxes at the first and at the second camp, not {setup.early!r}")
    if len(setup.later) != len(CAMPS) or min(setup.later) < 0:
        raise ValueError(f"later needs one number of boxes per camp, not {setup.later!r}")
    if len(setup.skills) != 3 or setup.skills[0] != "W" or setup.skills[1] not in "QE" or setup.skills[2] not in "QWE":
        raise ValueError(f"levels 1 to 3 cannot be {setup.skills!r}: the box comes first, then Q or E, then any")
    if not set(setup.smite) <= set(setup.order):
        raise ValueError(f"Smite needs camps from the order, not {setup.smite!r}")
