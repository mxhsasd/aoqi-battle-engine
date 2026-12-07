# Order Longzun ordinary-battle assist attribution

Baseline: `7b50623`, 2026-12-07. All report indices below are zero-based.

## Evidence

The newer root `战斗回放3.json` and `战斗回放4.json` contain five reports each,
and differ from the identically named historical files under `replays/`.
Both root files have scene `default`; the historical challenge examples have
scene `superbaihuround` and create an engine `ChallengeRule`.

The root replay3 report0 first four cast records are frame0 records5-8:

| Cast | Actor / skill | Target | Official damage | Target vigour |
| --- | --- | --- | --- | --- |
| 0 | `1:3356 / 207355` | `0:3386` | 3,692,417; crit; block | 130 |
| 1 | `1:3389 / 207356` | `0:3386` | 1,624,438; no crit; block | 130 |
| 2 | `0:3386 / 207605` | `1:3356` | 480,604; no crit; block | 0 |
| 3 | `0:3396 / 207356` | `1:3356` | 10,921,464; crit; no block | 0 |

Cast1 has `cn.att_vgs=-100` and `cn.avg=0`: these are the **caster's** own
vigour expense. Its target has `tn.avg=130`, no target vigour delta, zero
`att_shps` and zero `ashp`, and no newly added or removed defensive buff.
Cast2 has the king's own `cn.att_vgs=-130`; it really is a super.
Cast3 kills the target's current life and triggers its 40% death revive:
`tn.ab_hps=-1_1523599_2`, `tn.ahp=1523599`. It is not permanent true death.

A corpus scan covered 40 paths, 37 unique file hashes, and 578 actual
race7356/skill207356 target hits. Units were identified by `(team_id, uid)`.
The 200 hits in the newer root files preserve target vigour, with no target
vigour-delta fields. Historical files contain 94 negative `ab_vgs` records;
66 hits show an actual before/after decrease (the rest can already be zero).
Therefore removing all 7356 vigour effects globally would contradict evidence.
The patch distinguishes ordinary ally-super assists from direct execution and
retains the existing challenge behavior.

`data/skill_text.json` skill207355 and the corresponding client override describe
the spirit as 400% and -3 enemy souls. Skill207356's separate description also
contains a -100 target-vigour main branch and a 200%/-2-soul spirit branch.
Those descriptions cannot be conflated. In the actual newer reports, the soul
delta after cast3 is explicitly `vc=-3`, so the implementation retains **-3**.
A candidate using -2 reached higher scores but was rejected for contradicting
the observed soul delta.

## Damage attribution

There is no evidence for an additional king-specific lock, shield or damage
cap in cast1. Its documented defenses are [坚固防御·200] (2,000,000 flat
attack reduction), a successful block (x0.5), and the hero defense factor
(x0.8). The king's damage-reduction status is otherwise zero and both shields
are zero. These defenses were already active in the engine.

The baseline seed42 4,779,728 versus official 1,624,438 is not a single missing
threefold defensive multiplier. Under the same trial stats:

| Controlled change to baseline cast1 | Damage |
| --- | --- |
| Original RNG crit, erroneous extra 500k | 4,779,728 |
| Same crit, ordinary-battle extra 500k removed | 4,279,728 |
| Official noncrit/block outcomes, extra 500k removed | 1,661,264 |

The remaining noncrit difference is 36,826 (2.2670%). It remains unresolved;
the patch does not force the official critical result or tune a damage scalar.
The exact deterministic noncrit arithmetic is:

`floor((1137979-556098)*6) = 3491286`;
hero attack x1.25 then attribute x1.5 gives 6,546,160;
block x0.5 and hero defense x0.8 gives 2,618,464;
add pierce 1,042,800 and subtract solid defense 2,000,000 => 1,661,264.

The extra 500k channel was originally derived from historical challenge
`ab_hps` records, but was applied to ordinary battles solely by skill/race ID.
It is now restricted to the existing challenge context. Fixed-damage arithmetic
in `damage.py` is unchanged.

## Other causal fixes

Copying all body statuses onto the spirit incorrectly copied the body's
Jieshen control/mark link and its one-cast battle intent. After restoring the
king's super, that caused cast3 to attack the enemy controller (`1:3378`) rather
than the official target (`1:3356`). These identity-specific links and battle
intent no longer transfer; the body's statuses remain intact. Permanent build
and other existing buff copying are retained.

Black-gold Jiu's ordinary-battle counter collection now counts actual hit
multipliers including battle intent and settles the collected full-turn amount
at turn end. The opening official record credits 10 counter souls after the
combined 400%+600% hits, then 2 turn-end souls. The old implementation used
base multipliers and credited 6. Existing challenge and diamond-Jiu settlement
semantics remain unchanged.

## Verification and remaining differences

Seven focused behavior tests were added, covering normal-assist vigour and
resistance, legacy challenge vigour reduction, source-bound status copying,
challenge fixed-damage scope, the king-super/spirit action chain, and actual
counter collection and challenge compatibility. All 360 tests pass (one existing skip). The 100 paired
synthetic UID-remapping cases from `test_uid_identity.py` remain green.

Before adding the archived new files, full regression remains **257/269**, with
the identical 12 wrong battle labels and **14/14 blind**. No original matched
winner becomes wrong. The newer root files also pass **10/10** under the default
cached-stat regression profile. That profile is not the trial profile.

Using `trial=True`, default `june_2026` rules, seed42 and seeds0-9:

| Root reports | Seed42 before -> after | Seeds0-9 before -> after, each report |
| --- | --- | --- |
| replay3 #0-4 | wrong -> correct | 0/10 -> 10/10 |
| replay4 #0 | wrong -> correct | 0/10 -> 10/10 |
| replay4 #1-4 | correct -> wrong | 10/10 -> 5/10 |

Total seed42: **4/10 -> 6/10**. Total seeds0-9: **40/100 -> 80/100**.
The six originally identified failures become **60/60 correct** across seeds0-9.
The remaining four reports fail at seeds1,2,5,6,9 and at seed42. Their first
noncrit/block damage is already different before the spirit assist (king to
Ares: official 796,542 versus trial engine 1,121,955), so this is a remaining
damage/build accuracy gap, not the original missing-super action chain.
The requested 10/10 trial target is **not achieved** by this commit.

At seed42 the repaired replay3 opening skills and targets match the official
four-cast chain. Damage is still approximate: 964,535; 4,279,728 (RNG crit);
480,606; 12,102,840. These are reported rather than described as exact replay
reproduction.

Raw corpus rows, original frames, controlled interventions, per-seed results,
and full gate logs are retained in the task's `work/longzun-fork/` evidence.
The repository temporary directories `work/uid_collision/` and `work/r3fork/`
were moved outside the repository into that task's backup directory. Their
cleanup and the external replay archival are not part of the commit.
