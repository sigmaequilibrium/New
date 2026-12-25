# 2:29.7 is the fastest first clear the simulator finds for AP Shaco

Start on Red Buff and finish with Gromp at 2:29.7 on the game clock. This is the time of a simulated clear, not a prediction.

The numbers are for patch 26.24, which the game files call 16.24.

This plan is for the blue side of the map. On the red side, the same plan takes 2:29.9.

The simulator has perfect hands. With 0.1 s lost before every attack, box and throw, the same plan takes 2:32.7. We find no better plan for that case.

- Map side: blue
- Start on: Red Buff
- Then: Krugs, Raptors, Wolves, Blue Buff, Gromp
- Boxes before the camps appear: two boxes at Red Buff
- Boxes once you are there: one box at every camp
- Levels 1 to 3: Jack in the Box (W), Deceive (Q), Jack in the Box (W)
- Smite: Red Buff and Gromp

## The clear step by step

![The route on the blue side](route_map.svg)

Solid lines are walks and dotted lines are jumps with Deceive. The times say when each camp dies. Lanes and river are only sketched.

1. **Red Buff**, 0:55.0 to 1:04.0
   - 0:13.7 Leave the base.
   - 0:25.5 Place a box at Red Buff.
   - 0:40.7 Place another box at Red Buff.
   - 0:55.0 Red Buff appears. Both boxes spring.
   - 0:55.0 Smite the Red Brambleback at 2,300 health.
   - 0:56.0 Place another box during the fight.
   - 1:04.0 Leave. The companion finishes this camp.
   - 1:04.0 Red Buff dies.
   - 1:04.0 Level 2: take Deceive (Q).
   - Now: 700 health, 216 mana, level 2
2. **Krugs**, 1:07.0 to 1:22.3
   - 1:05.6 Use Deceive on the way to Krugs.
   - 1:11.2 Place a box during the fight.
   - 1:21.4 Leave. The companion finishes this camp.
   - 1:22.3 Krugs die.
   - Now: 612 health, 197 mana, level 2
3. **Raptors**, 1:28.4 to 1:40.0
   - 1:21.4 Use Deceive on the way to Raptors.
   - 1:29.0 Place a box during the fight.
   - 1:40.0 Raptors die.
   - 1:40.0 Level 3: take Jack in the Box (W).
   - Now: 630 health, 225 mana, level 3
4. **Wolves**, 1:47.6 to 2:00.9
   - 1:40.1 Use Deceive on the way to Wolves.
   - 1:48.1 Place a box during the fight.
   - 1:59.9 Leave. The companion finishes this camp.
   - 2:00.9 Wolves die.
   - Now: 641 health, 243 mana, level 3
5. **Blue Buff**, 2:02.5 to 2:20.8
   - 2:02.3 Use Deceive on the way to Blue Buff.
   - 2:03.4 Place a box during the fight.
   - 2:19.3 Leave. The companion finishes this camp.
   - 2:20.8 Blue Buff dies.
   - Now: 578 health, 214 mana, level 3
6. **Gromp**, 2:21.7 to 2:29.7
   - 2:19.5 Use Deceive on the way to Gromp.
   - 2:21.7 Smite Gromp at 2,050 health.
   - 2:22.3 Place a box during the fight.
   - 2:29.7 Gromp dies.
   - 2:29.7 Level 4: take Two-Shiv Poison (E).
   - Now: 666 health, 327 mana, level 4

No source says when you can leave the base, so that moment is an assumption. It is worked back from the Skill-Capped guide, which has a box at the raptors at 0:25.

Who does the damage: boxes 35%, companion 30%, attacks 24%, Smite 8% and red burn 3%.

Shaco has no ability power during this clear, because adaptive rune shards give him attack damage. So the first clear is the same for AP and AD Shaco.

## Health and mana

Health is lowest at 1:40.0, with 555 of 766 points. Mana is lowest at 1:29.0, with 150 of 326 points. Shaco does not need his potion. No box has to wait for mana.

![Health and mana during the clear](clear_timeline.svg)

The shaded parts are the fights.

| Clock | Where | Health | Mana |
| --- | --- | --- | --- |
| 0:00.0 | in the base | 695 | 297 |
| 0:10.0 | in the base | 695 | 297 |
| 0:20.0 | on the way to Red Buff | 695 | 297 |
| 0:30.0 | on the way to Red Buff | 695 | 237 |
| 0:40.0 | on the way to Red Buff | 695 | 258 |
| 0:50.0 | waiting at Red Buff | 695 | 214 |
| 1:00.0 | Red Buff | 675 | 174 |
| 1:10.0 | Krugs | 669 | 227 |
| 1:20.0 | Krugs | 575 | 195 |
| 1:30.0 | Raptors | 613 | 155 |
| 1:40.0 | on the way to Wolves | 630 | 225 |
| 1:50.0 | Wolves | 661 | 200 |
| 2:00.0 | on the way to Blue Buff | 638 | 240 |
| 2:10.0 | Blue Buff | 674 | 213 |
| 2:20.0 | on the way to Gromp | 576 | 211 |

## Other good clears

These are the best clears found from each starting camp and on the red side. Starting on Raptors costs 2.5 s. Starting on Krugs costs 6.5 s. A longer search may still find faster ones for the slower starts. Differences are worked out before rounding, so they can be 0.1 s off the times shown.

![The best clear found from each camp](top_setups.svg)

Boxes are listed in the order of the route. 2+1 means two boxes before the camp appears and one later.

| Time | Behind | Map side | Route | Boxes | Skills | Smite |
| --- | --- | --- | --- | --- | --- | --- |
| 2:29.7 | fastest | blue | Red Buff, Krugs, Raptors, Wolves, Blue Buff, Gromp | 2+1, 1, 1, 1, 1, 1 | W Q W | Red Buff and Gromp |
| 2:29.9 | +0.2 s | red | Red Buff, Krugs, Raptors, Wolves, Blue Buff, Gromp | 2+1, 1, 1, 1, 1, 1 | W Q W | Red Buff and Gromp |
| 2:32.2 | +2.5 s | blue | Raptors, Red Buff, Krugs, Wolves, Blue Buff, Gromp | 2+1, 1, 1, 1, 1, 1 | W Q W | Red Buff and Gromp |
| 2:32.6 | +2.9 s | blue | Wolves, Gromp, Blue Buff, Raptors, Red Buff, Krugs | 2+1, 1, 2, 1, 1, 1 | W Q W | Gromp and Red Buff |
| 2:33.2 | +3.5 s | blue | Blue Buff, Gromp, Wolves, Raptors, Red Buff, Krugs | 2+1, 2, 1, 1, 1, 1 | W Q W | Wolves and Red Buff |
| 2:35.8 | +6.1 s | blue | Gromp, Blue Buff, Wolves, Raptors, Red Buff, Krugs | 3+0, 2, 1, 1, 1, 1 | W Q W | Gromp and Red Buff |
| 2:36.3 | +6.5 s | blue | Krugs, Red Buff, Raptors, Wolves, Blue Buff, Gromp | 3+1, 1, 1, 1, 1, 1 | W Q W | Red Buff and Gromp |

## How sure is this answer?

This run played 33,628 different clears, and none is faster. The model-guided search found this one, and the checks after it found nothing better. The whole space has 1,247,114,880 setups, so this is strong evidence but no proof.

Some parts of the space are small enough to try every setup in them. What a row does not name stays as in the answer. This is how the answer ranks there:

| Part of the space | Setups | Rank | Fastest |
| --- | --- | --- | --- |
| every order of the camps, on both map sides | 1,440 | 1 | 2:29.7 |
| every number of boxes at every camp | 729 | 1 | 2:29.7 |
| every mix of early boxes, skills and Smite camps | 1,188 | 1 | 2:29.7 |
| every plan with one or two changes | 5,170 | 1 | 2:29.7 |
| the small test space | 2,880 | 1 | 2:29.7 |

The search was also tested where the truth is known. The small test space holds every order of the camps on the blue side, with two early boxes at the first camp or two early boxes at the second camp, one later box at each camp, skills W Q W and Smite at Gromp and Red Buff or at Blue Buff and Raptors. All 2,880 setups in it were played, and the fastest takes 2:29.7. With 200 simulated clears, the model-guided search found that clear in 5 of 5 runs.

The walks were measured on a picture in which a pixel is 29 units wide. So we played the good clears again with every walk one pixel shorter, with every walk one pixel longer, and with 200 random errors of up to one pixel. The time of this clear moved by −0.5 s to +0.5 s. In 202 of 202 cases no good clear from another camp was faster.

A longer walk does not always make a clear slower. We made all walks 1% longer in 1,000 random clears. Even so, 18 clears ended earlier, by up to 1.0 s. The reason: a box, a hit or a cooldown can then fall into a better moment of a fight.

Skill-Capped gives 2:40 as the fastest route for patch 26.24. The page does not say how this time was measured. The route opens with two boxes at Raptors and then fights Red Buff. The best clear found with that opening takes 2:31.7 here, so the simulator is 8.3 s faster. One likely reason: the simulator never hesitates. With 0.1 s lost before every attack, box and throw, the same clear takes 2:34.5.

The guide also says that the two boxes bring the big raptor down to about 600 health. Here 724 of 1,200 are left. Without magic resistance, 20 shots of 30 would leave exactly 600, so the guide may have ignored it. If the guide is right, boxes do 17% more damage than here. Then the clear with its opening takes 2:24.8, on the blue side. The best plan that we find for such boxes on the blue side takes 2:24.8 and has the same opening. So the opening of the guide would be the fastest.

For patch 26.22, Skill-Capped gave 3:11 as the average clear. We saw this number only in a search engine's copy of the page. The page for patch 26.24 no longer shows it.

## What the assumptions change

Some rules of the game are not documented, and players differ. With other assumptions the same plan takes between 2:26.4 and 2:38.8. In 19 of 23 cases we find no better plan for the blue side. Another plan gains most, 1.6 s, in this case: boxes deal 17% more damage, which fits the guide. 2 of the 4 better plans keep the route.

![What the assumptions change](what_if.svg)

Each bar changes one assumption and plays the same plan again. Bars to the left are faster.

| Change | Time | Difference | Better plan |
| --- | --- | --- | --- |
| Boxes deal 17% more damage, which fits the guide | 2:26.4 | −3.3 s | 1.6 s faster: Red Buff, Raptors, Krugs, Wolves, Blue Buff, Gromp; boxes 2, 2+0, 1, 1, 1, 1; Smite at Raptors and Gromp |
| The companion hits as soon as the fight starts | 2:27.1 | −2.7 s | none found |
| An attack speed shard replaces an adaptive one | 2:27.7 | −2.0 s | none found |
| Mini Krugs appear at once | 2:28.3 | −1.4 s | none found |
| The first box shot comes at once, so there is one more | 2:29.1 | −0.7 s | 0.3 s faster: Smite at Raptors and Gromp |
| Fear lasts 2.2 s, as the wiki says | 2:29.7 | 0.0 s | none found |
| The Ancient Krug has 1,350 health, as the wiki says | 2:29.7 | 0.0 s | none found |
| The companion's mana comes every second, not every 5 s | 2:29.7 | 0.0 s | none found |
| Monsters hit halfway into their attack | 2:29.7 | 0.0 s | none found |
| Monsters stay angry for 6 s without Shaco | 2:29.7 | 0.0 s | none found |
| The raptors never follow Shaco to Red Buff | 2:29.7 | 0.0 s | none found |
| The first box goes down 3 s later | 2:30.3 | +0.6 s | none found |
| All walks are 5% longer | 2:30.9 | +1.2 s | none found |
| The companion stops with Shaco's last hit | 2:32.0 | +2.3 s | none found |
| Shaco gains 0 attack damage per level, as Data Dragon says | 2:32.3 | +2.5 s | none found |
| Boxes do not get the companion's damage bonus | 2:32.5 | +2.7 s | none found |
| A movement speed shard replaces an adaptive one | 2:32.6 | +2.9 s | none found |
| 0.1 s is lost before every attack, box and throw | 2:32.7 | +3.0 s | none found |
| Shaco ends each fight in the middle of the camp | 2:32.8 | +3.1 s | none found |
| An ability haste shard replaces an adaptive one | 2:32.9 | +3.2 s | 0.8 s faster: Blue Buff, Gromp, Wolves, Raptors, Red Buff, Krugs; boxes 2+1, 2, 1, 1, 1, 1; Smite at Blue Buff and Red Buff |
| The companion skips feared monsters | 2:33.9 | +4.1 s | none found |
| Two shots of every box miss | 2:35.6 | +5.9 s | none found |
| 0.25 s is lost before every attack, box and throw | 2:38.8 | +9.1 s | 1.1 s faster: Smite at Red Buff and Blue Buff |

These changes make no difference to this plan: fear lasts 2.2 s, as the wiki says; the Ancient Krug has 1,350 health, as the wiki says; the companion's mana comes every second, not every 5 s; monsters hit halfway into their attack; monsters stay angry for 6 s without Shaco; the raptors never follow Shaco to Red Buff.

## Does the model help?

Yes, for the same number of clears. After 200 simulated clears the model is 3.8 s ahead of local search and 14.3 s ahead of random search. These are means of 12 runs. Each run keeps to one starting camp, like the search itself, and the camps take turns. In 10 of 12 runs the model did at least as well as local search. Luck alone would give such a difference between the two in less than 1% of all cases. The model leads for good only after clear 88.

The model is a set of small decision trees. It learns from the clears played so far and guesses the time of many new plans. Only the most promising ones are played, and then it learns again. Local search needs no model: it changes one decision at a time and keeps what is not slower. Random search plays plans at random.

Computing time is another question. A simulated clear takes about a millisecond, and the model needs time to learn. Local search plays 3 times as many clears in about the same time. Then its mean is 2:34.2, against 2:34.8 for the model. Luck alone can explain this difference. So this run cannot tell which one gets further in the same time.

![Best time found with the same number of clears](search_comparison.svg)

The curves start at clear 20. The model begins with random clears, because it needs some to learn from.

| Method | Clears | Mean best | Best run | Worst run |
| --- | --- | --- | --- | --- |
| Model-guided search | 200 | 2:34.8 | 2:32.2 | 2:43.2 |
| Local search | 200 | 2:38.6 | 2:32.2 | 2:54.4 |
| Random search | 200 | 2:49.2 | 2:35.7 | 2:59.1 |
| Local search | 600 | 2:34.2 | 2:29.7 | 2:39.8 |

The model learned from 1,000 random clears and guessed 400 others. The mean error is 4.1 s. Always guessing the mean gives 14.0 s. The rank correlation is 0.95, and 0.78 within the fastest quarter.

![Guessed and simulated clear times](predicted_vs_actual.svg)

Each dot is a random clear that the model has not seen. On the dashed line the guess is right.

| Held-out clears | Mean simulated | Mean guess | Mean error |
| --- | --- | --- | --- |
| fastest quarter | 3:11.7 | 3:13.3 | 3.9 s |
| second quarter | 3:28.9 | 3:29.1 | 3.8 s |
| third quarter | 3:40.4 | 3:40.3 | 4.0 s |
| slowest quarter | 3:56.3 | 3:54.5 | 4.8 s |

## What the simulator does

It plays the clear event by event, on the game clock, from level 1 to the last monster:

- Early boxes go down before the camp appears, but not so early that they would be gone by then. The others go down between two attacks, as soon as cooldown and mana allow.
- A box arms after 2 s. A monster nearby sets it off. It frightens the camp and fires 10 shots.
- Shaco attacks whenever he can. Between attacks he uses what is ready: Smite, a planned box, then Two-Shiv Poison. Deceive and Two-Shiv Poison wait if a planned box needs the mana.
- Backstab counts when a monster is frightened, not yet fighting, or cannot see Shaco.
- The companion hits every monster of the camp, with 1 s between two hits. After Shaco's last hit, it hits two more times. So he leaves a camp as soon as these hits and the firing boxes will finish it.
- Buffs, levels, potion and mana follow the game files and the wiki. Blue Buff only shortens the cooldowns that begin after it.
- Walks use measured paths between the real camp positions. Shaco shortens a walk with Deceive, and waits for it if that is still faster. This also works if he learns Deceive on the way.
- Monsters hit back. The clear fails if Shaco dies or is not done by 5:00. It then counts as 5:00.

These things are left out: enemies, help from your team, river crabs, keystone runes and mistakes.

## What is assumed

No source settles these points. They are choices, not facts.

- **Adaptive rune shards: 2.** A common choice. Shards are the only runes in this model, because keystones need an enemy champion.
- **Health rune shards: 1.** The same choice: the defensive shard gives health.
- **Ability haste rune shards: 0.** Not taken. The report shows what changes with one in place of an adaptive shard.
- **Attack speed rune shards: 0.** Not taken. The report shows what changes with one in place of an adaptive shard.
- **Movement speed rune shards: 0.** Not taken. The report shows what changes with one in place of an adaptive shard.
- **Shaco leaves the base: in time for the first box of the guide.** No source says when the way out of the base opens. The Skill-Capped guide says when its first box goes down at the raptors. We count back the cast and the walk from there, for the mean of the two map sides.
- **Time until the first shot of a box: 0.5 s.** A sprung box fires every 0.5 s for 5 s. No source says when the first shot comes. We count it after 0.5 s.
- **Shots of a box, all hits: 10.** 5 s at one shot every 0.5 s. All ten hit, because monsters stay near a box or attack it. The Skill-Capped guide leaves camps at 20 to 30% health for a box to finish, which needs about that many.
- **Boxes get the companion's damage bonus: yes.** The companion gives 10% more damage to monsters. The wiki does not say whether boxes count as your damage. We say yes. The report compares the damage of two boxes with a number from the Skill-Capped guide.
- **Backstab counts when the monster is: feared, not yet fighting, or unable to see Shaco.** A feared monster turns its back. A camp that is not fighting yet can be hit from behind. At all other times it faces Shaco.
- **Average level of all champions: Shaco's own level.** The healing after a kill grows with the average level of all ten champions. We use the level of Shaco.
- **First hit of the companion after: 1 s.** The companion hits once per second. We count its first hit one second after the fight starts.
- **The companion hits feared monsters: yes.** The companion hits monsters that are attacking you. We count a feared monster as still attacking.
- **The first hit of a monster lands after: 30% of the attack.** A monster hits 30% into its attack, the default of the game files. Some monsters differ by up to 12 points, which moves a hit by a few tenths of a second.
- **Mini Krugs appear after: 1 s.** The wiki says that Mini Krugs appear over one second. We let them all appear at its end.
- **The companion's share of missing mana comes every: 5 s.** The companion gives a share of missing mana as mana regeneration. The wiki measures mana regeneration per 5 s, so we read the share that way.
- **Monsters stay angry for: 3 s.** How long monsters stay angry without Shaco in reach, or away from home. After that they walk back and heal. No source gives the time.
- **The Raptors can follow Shaco to Red Buff: yes.** The Skill-Capped guide says that boxes hurt the raptors while you fight Red Buff, and that the big one then walks to you. We allow this for that one pair of camps and no other.
- **Shaco ends a fight nearer to the next camp by: 100% of melee reach.** Shaco can step around a camp between two attacks. So he ends each fight on the side that faces the next camp, at melee reach.
- **Factor on all walks: 1.** Distances were measured on the minimap, where one pixel is 29 units. They can be a few percent off.
- **Time lost before every attack, box and throw: 0 s.** Zero means perfect hands. Smite and Deceive lose nothing in any case, because Shaco can use them while he attacks or walks.
- **Shaco drinks his potion below: 50% of maximum health.** At half health the whole potion fits in, and there is still time to drink it.
- **A clear fails after: 300 s on the game clock.** None of 3,000 random plans took that long. The limit only stops a plan that cannot finish.

## Where the sources disagree

Here two sources give different numbers. The bold number is the one we use.

- **Attack damage Shaco gains per level: 3 attack damage.** Other value: 0 (Data Dragon: Shaco). Data Dragon shows no growth. Shaco's game file and the wiki both say 3 per level, so we use 3.
- **Fear of a box: 2 s.** Other value: 2.2 (League of Legends Wiki: Shaco). The in-game tooltip prints the file's 2.0 s for monsters. The wiki says 2.2 s. We use the file.
- **Healing by the companion during a fight: 6 health per second.** Other value: 6 to 36, rising every level (League of Legends Wiki: Gustwalker Hatchling). The file keeps 6 until level 3 and adds 2 per level from level 4. We use the file.
- **Health of the Ancient Krug: 1,400 health.** Other value: 1,350 (League of Legends Wiki: Ancient Krug, Krug and Mini Krug). The game loads the file, so we use the file.

## Sources

All values were read on 2026-12-24. The file shaco_clear/game_data.json holds every number with its source.

Game files (20):

- [Game version of the files](https://raw.communitydragon.org/latest/content-metadata.json)
- [Shaco's game file](https://raw.communitydragon.org/latest/game/data/characters/shaco/shaco.bin.json)
- [Jungle companion game file](https://raw.communitydragon.org/latest/game/data/characters/sru_jungle_companions/sru_jungle_companions.bin.json)
- [Shared spells (Smite, companion damage, kill healing)](https://raw.communitydragon.org/latest/game/shared.cdtb.bin.json)
- [Runes and shards](https://raw.communitydragon.org/latest/game/perks.cdtb.bin.json)
- [Items](https://raw.communitydragon.org/latest/game/items.cdtb.bin.json)
- [Summoner's Rift rules (experience table)](https://raw.communitydragon.org/latest/game/data/maps/shipping/map11/map11.bin.json)
- [Summoner's Rift layout (camp markers, spawn points, monster records)](https://raw.communitydragon.org/latest/game/data/maps/mapgeometry/map11/base_srx.materials.bin.json)
- [The game's minimap picture, used only to measure walls](https://raw.communitydragon.org/latest/game/assets/maps/info/map11/2dlevelminimap_base_baron1.png)
- [Blue Sentinel game file](https://raw.communitydragon.org/latest/game/data/characters/sru_blue/sru_blue.bin.json)
- [Red Brambleback game file](https://raw.communitydragon.org/latest/game/data/characters/sru_red/sru_red.bin.json)
- [Gromp game file](https://raw.communitydragon.org/latest/game/data/characters/sru_gromp/sru_gromp.bin.json)
- [Ancient Krug game file](https://raw.communitydragon.org/latest/game/data/characters/sru_krug/sru_krug.bin.json)
- [Krug game file](https://raw.communitydragon.org/latest/game/data/characters/sru_krugmini/sru_krugmini.bin.json)
- [Mini Krug game file](https://raw.communitydragon.org/latest/game/data/characters/sru_krugminimini/sru_krugminimini.bin.json)
- [Greater Murk Wolf game file](https://raw.communitydragon.org/latest/game/data/characters/sru_murkwolf/sru_murkwolf.bin.json)
- [Murk Wolf game file](https://raw.communitydragon.org/latest/game/data/characters/sru_murkwolfmini/sru_murkwolfmini.bin.json)
- [Crimson Raptor game file](https://raw.communitydragon.org/latest/game/data/characters/sru_razorbeak/sru_razorbeak.bin.json)
- [Raptor game file](https://raw.communitydragon.org/latest/game/data/characters/sru_razorbeakmini/sru_razorbeakmini.bin.json)
- [Data Dragon: Shaco](https://ddragon.leagueoflegends.com/cdn/16.24.1/data/en_US/champion/Shaco.json)

League of Legends Wiki (23):

- [Shaco](https://wiki.leagueoflegends.com/en-us/Shaco)
- [Monster](https://wiki.leagueoflegends.com/en-us/Monster)
- [Smite](https://wiki.leagueoflegends.com/en-us/Smite)
- [Gustwalker Hatchling](https://wiki.leagueoflegends.com/en-us/Gustwalker_Hatchling)
- [Homeguard](https://wiki.leagueoflegends.com/en-us/Homeguard)
- [Crest of Insight](https://wiki.leagueoflegends.com/en-us/Crest_of_Insight)
- [Crest of Cinders](https://wiki.leagueoflegends.com/en-us/Crest_of_Cinders)
- [Movement speed](https://wiki.leagueoflegends.com/en-us/Movement_speed)
- [Armor](https://wiki.leagueoflegends.com/en-us/Armor)
- [Magic resistance](https://wiki.leagueoflegends.com/en-us/Magic_resistance)
- [Champion statistic](https://wiki.leagueoflegends.com/en-us/Champion_statistic)
- [Haste](https://wiki.leagueoflegends.com/en-us/Ability_haste)
- [Adaptive force](https://wiki.leagueoflegends.com/en-us/Adaptive_force)
- [Experience](https://wiki.leagueoflegends.com/en-us/Experience_(champion))
- [Mana regeneration](https://wiki.leagueoflegends.com/en-us/Mana_regeneration)
- [Gold](https://wiki.leagueoflegends.com/en-us/Gold)
- [Patch V26.01](https://wiki.leagueoflegends.com/en-us/V26.01)
- [Blue Sentinel](https://wiki.leagueoflegends.com/en-us/Blue_Sentinel)
- [Red Brambleback](https://wiki.leagueoflegends.com/en-us/Red_Brambleback)
- [Gromp](https://wiki.leagueoflegends.com/en-us/Gromp)
- [Ancient Krug, Krug and Mini Krug](https://wiki.leagueoflegends.com/en-us/Krug)
- [Greater Murk Wolf and Murk Wolf](https://wiki.leagueoflegends.com/en-us/Murk_Wolf)
- [Crimson Raptor and Raptor](https://wiki.leagueoflegends.com/en-us/Raptor)

Guides (1):

- [Skill-Capped: Shaco jungle guide, patch 26.24](https://www.skill-capped.com/lol/guides/builds/shaco/jungle)

This project is not endorsed by Riot Games and uses no Riot artwork.
