# AP Shaco clear optimizer

The fastest first jungle clear this program finds for AP Shaco ends at **2:29.7** on the game clock. This is the time of a simulated clear, not a prediction. The numbers are for patch 26.24, which the game files call 16.24.

- Map side: blue
- Start on: Red Buff
- Then: Krugs, Raptors, Wolves, Blue Buff, Gromp
- Boxes before the camps appear: two boxes at Red Buff
- Boxes once you are there: one box at every camp
- Levels 1 to 3: Jack in the Box (W), Deceive (Q), Jack in the Box (W)
- Smite: Red Buff and Gromp

![The route on the map, with the time at which each camp dies](artifacts/route_map.svg)

![Health and mana during the clear, with every fight, box and Smite](artifacts/clear_timeline.svg)

This plan is for the blue side of the map. On the red side, the same plan takes 2:29.9.

The simulator has perfect hands. With 0.1 s lost before every attack, box and throw, the same plan takes 2:32.7. We find no better plan for that case.

The whole answer is in [artifacts/report.html](artifacts/report.html). Open that file in a browser. It shows every step, other good clears, the checks, the assumptions and the sources. The same text is in [artifacts/report.md](artifacts/report.md), which you can read on GitHub.

## Run it

You need Python 3.10 or newer. There is nothing to install.

```bash
python shaco_clear_optimizer.py
```

This takes about a minute, and about 80 seconds with Python 3.10. It writes the report and six charts to `artifacts/`. These options change the run:

| Option | What it does |
| --- | --- |
| `--quick` | A smaller run with fewer checks, in about 10 seconds. It can miss better clears from the slower camps. |
| `--seed 7` | Other random choices. The default is 1, and the same seed always gives the same files. |
| `--budget 2400` | The number of simulated clears in the model-guided search. The default is 1200. |
| `--out results` | Another folder for the report. |
| `--patch-check` | Compares the data with the current game files and writes nothing. |
| `--measure-map` | Measures all walks again and stores them in the data file. |

A new report replaces the one in `artifacts/`. Add `--out results` to keep both.

## How sure is the answer?

- There are 1,247,114,880 possible setups, far too many to try. The program played 33,628 of them, and none is faster. That is strong evidence but no proof.
- Parts of the space were tried in full. With the same boxes, skills and Smite camps, every order of the camps was played on both map sides. None of these 1,440 routes is faster. The same is true of the 5,170 plans with one or two changes.
- In a small space of 2,880 setups the true best is known. The search found it in 5 of 5 runs.
- Skill-Capped gives 2:40 as the fastest route for this patch. The best clear with the same opening takes 2:31.7 here, so the simulator is 8.3 s faster. One likely reason: it never hesitates. With 0.1 s lost before every attack, box and throw, the clear takes 2:34.5.
- The same guide says that two boxes bring the big raptor down to about 600 health. Here 724 are left. If the guide is right, boxes do more damage than we assume. Then its opening is the fastest, at 2:24.8.
- With other assumptions the same plan takes between 2:26.4 and 2:38.8. In 19 of 23 cases we find no better plan for the blue side. The report names the better ones.
- The walks are measured on the minimap, to one pixel. Errors of that size move the time by −0.5 s to +0.5 s.

## How it works

**Data.** The file [shaco_clear/game_data.json](shaco_clear/game_data.json) holds every number with its unit and its source. Most of them come straight from the game files. The League of Legends Wiki and a guide by Skill-Capped fill the gaps. Where two sources disagree, the file names both numbers and the reason for the choice.

**Simulator.** It plays one clear event by event, from the base to the last monster. It covers boxes and fear, attacks and Backstab, Deceive, Two-Shiv Poison, Smite, the jungle companion, levels, buffs, health and mana. Walks follow measured paths between the real camp positions. A longer walk never brings Shaco to the next camp earlier. The whole clear can still end earlier, because a box or a hit then falls into a better moment. A clear fails if Shaco dies or is not done by 5:00. A missing number stops the program.

**Setups.** A setup has two separate choices at the start: the map side, which is your team, and the camp you start on. The others are the order of the camps, the boxes placed early, the boxes at each camp, the skills and the camps that get Smite.

**Learner.** Gradient-boosted regression trees, written from scratch. They learn from the clears played so far and guess the time of many new ones. The simulator plays the most promising of those, and the trees learn again. After six rounds the best clears are improved one change at a time, until no change helps. This is repeated with other early boxes, on the other map side and for the ten fastest routes. The answer is the fastest clear of the whole run, its checks included.

**Does the learner help?** Yes, for the same number of clears. With 200 clears from one starting camp it reaches 2:34.8 on average. Local search reaches 2:38.6 and random search 2:49.2. But learning takes time. Local search plays 600 clears in about the same time and then reaches 2:34.2. That lead is so small that luck can explain it. So the learner saves simulated clears, but no computing time.

## What is assumed

Some rules of the game are not documented. The data file holds our choice for them, marked as an assumption, with the reason. The report lists all of these choices and tries other values for most of them. These matter most:

- Nobody hesitates: no time is lost before an attack, a box or a throw.
- All ten shots of a box hit. Boxes also get the damage bonus of the jungle companion.
- The companion hits frightened monsters, too. Its first hit comes one second after the fight starts.
- Shaco ends each fight on the side of the camp that faces the next one.
- The rune shards are two adaptive ones and one for health. Adaptive shards give Shaco attack damage, so he has no ability power yet. The first clear is therefore the same for AP and AD Shaco.

No source says when you can leave the base. We count back from the first box of the Skill-Capped guide, which goes down at 0:25. Enemies, help from your team and keystone runes are left out.

## After a new patch

1. Run `python shaco_clear_optimizer.py --patch-check`. It reads the current game files and lists every value that changed.
2. Write the new values into `shaco_clear/game_data.json`, with the new patch, build and date.
3. The check also lists the values that come from the wiki and the guide, with links. Compare those by hand.
4. If the map has changed, run `python shaco_clear_optimizer.py --measure-map`.
5. Run `python shaco_clear_optimizer.py` and update the numbers in this file. One test compares the two and fails until they agree.

## Tests

```bash
python -m unittest
```

The tests need only Python and take one to two minutes. They compare the simulator with calculations by hand and the search with brute force. They also check the data, the learner, and that every label stays inside its chart.

This project is not endorsed by Riot Games and uses no Riot artwork.
