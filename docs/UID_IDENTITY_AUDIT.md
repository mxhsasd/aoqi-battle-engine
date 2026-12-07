# Cross-team UID identity audit

Date: 2026-12-07. Baseline: `a3d9e23c75f0ccb299a9202c0e94bd544bbb3d6a`.

## Identity contract

A UID is unique within a side, not across a battle. Cross-team keys and
comparisons use `(team_id, uid)`. Existing serialized `team:uid` keys keep their
format. A bare UID lookup must first select the intended `sides[team_id]`.
Renaming is tested after loading, updating the side's soul and envoy references
as well as unit UIDs. UID tie-break ordering within a side is preserved.

## Audit results

All 17 Python modules under `engine/` were searched for `.uid`, `target_uid`,
`actor_uid`, `source_unit_id`, source/owner references, sets and dictionaries.

| Location | Finding and disposition |
| --- | --- |
| `runner.run` | Fixed all four admission paths: the two ordinary turns and both battle-frenzy paths now share a set of `(team_id, uid)` keys. |
| `runner.enqueue_extra_hit` | Fixed cross-team queue deduplication; same-side duplicate requests still do not stack. |
| `runner._pop_next_combo` | Made `team_id` mandatory; direct-combo UID comparison now always operates on a single team's eligible entries. Production callers already supply the team. |
| `runner._tick_statuses_on_full_turn_end` | The original line 922 searched only the opposing side, but that assumption fails when confusion applies burn to its caster. Burn now resolves within its recorded source team. Old manually constructed statuses without a team retain the opposing-team default. |
| `models.Unit.add_status` | Source refresh compares `(source_team_id, source_unit_id)`. An unmatched source must append rather than fall through to name-only merging when `independent=False`. The optional source team field is appended to preserve positional constructor arguments. |
| `core_pets.HuanglinNoahHandler` | Hit deduplication uses `(target_team, target_uid)` and enemy-only effects require an actual enemy hit. Confused self-hits cannot drain the same-UID opponent. |
| `bwiki_auto.BwikiAutoHandler` | Qualified the hit-to-enemy map and deduplication set. The golden Longzun row attack also requires the first hit's team to be the enemy team. |
| `core_pets.LeiHandler` | Duel flags now encode `team_id:uid`, preventing the caster from claiming the enemy Lei's mark during a self-hit. |
| `core_pets.AnheiHandler` | The previous resonance actor comparison includes the step's team. |
| `core_pets.WangzheLongzunHandler` | Clone UID allocation uses only the summoner's side; changing enemy IDs no longer changes local clone IDs. |
| Source-producing skill handlers / `hero_skills` | Recorded source teams for status effects; Mobatianwang's source-specific cleanup uses the pair. Super-star marks already store their source team in `meta['source_team']` and resolve only that side. |
| `runner` entry critical growth and Lei domain caches | Already use `(team_id, uid)`; retained. |
| `runner` elite, soul-owner, envoy, last-player lookups | Already restricted respectively to team1, chosen soul team, owner's team, or team0; retained. `ComboToken.source_id` is stored but never used as a cross-team lookup or key. |
| `core_pets` Jieshen controller/mark linking | Controls originate on the controller's own side; marks on its opponents. Each branch searches only the corresponding opposite side and matches the complementary status kind. The local `granted` set therefore contains only that side's controllers; retained. |
| `core_pets` entry-attribute cache, ally exclusions, soul-owner and envoy lookups | Caches belong to an individual unit and are populated/read only from its side; retained. Hit-derived Longzun target lookup already uses `sides[r.target_team]`. |
| `hero_skills` blood-crown grants and healed UID lists | Per-source-unit grants and result lists are restricted to its side; retained. |
| `field`, `skills.registry` | Selection, adjacency and focus comparisons operate on one explicit side. Focus redirection happens before confusion replaces targets; retained. |
| `data_loader`, `profiles` | Owner links are created per team; elite UID references explicitly belong to team1. Profile roster/equipment keys already encode `team:uid`; retained. |
| `damage`, `replay_compare` | Hit records carry both target team and UID; merged hit maps, action actors and state dictionaries are team-qualified; retained. |
| `soul`, `challenge` | Owner/elite IDs have explicit side context at their use sites; retained. |
| `config`, `trial_stats`, both `__init__` modules | No cross-team UID identity lookup/cache. |

## Tests

Added `tests/test_uid_identity.py` with 11 tests. The symmetric test covers
100 paired battles: 10 seeds (0-9), either side acting first, and five frenzy
schedules (none, or either side triggering a frenzy for either side). Both
ordinary and both frenzy admission paths execute. Each side has UIDs
3352/3356/3360; team1 is renamed to 5000/5001/5002 for the paired run.

The complete `BattleLog` is converted to deterministic JSON bytes. Only actor
IDs, hit target IDs and state-map keys belonging to the renamed side are mapped
back. No steps, hit fields, random results, damage, HP, shields, vigour, timing,
notes, events or winner fields are dropped or rounded. The entire byte strings
must match. The other tests cover the queue, combos, burn, status refresh,
confused hit effects, duel flags, clone allocation and resonance actor identity.

Before editing engine code, the initial 60-case version plus focused tests
failed with 71 failing assertions/subtests and zero errors. The final version
passes with all 100 paired traces equal.

## Gates

| Gate | Before | After |
| --- | --- | --- |
| `python -B -m unittest discover -s tests -p "test_*.py"` | 342 tests; 0 failures/errors; 1 skipped | 353 tests; 0 failures/errors; 1 skipped |
| `python -B tools/regress_all.py --json ...` | 257/269 = 95.53903345724907%; exit 0 | 257/269 = 95.53903345724907%; exit 0 |
| Valid-data subset | 257/262 = 98.09160305343511% | Same |
| Blind subset (included in 269) | 14/14 | 14/14 |
| Execution errors | 0 | 0 |

The complete before/after regression JSON summaries are identical, including
the wrong list, blind rows and recorded first divergences. No official winner
outcomes flipped in the default 269-report corpus. Its 12 existing mismatches
remain: `战斗回放21.json#4/#5/#7`, `战斗回放24.json#0-6` (missing data), and
`战斗回放3.json#1/#67`.

## Root replay 3/4 with trial=True

The default regression searches `F:/奥奇传说/replays/` before the parent
directory and deduplicates by filename. Thus its replay3 has 71 reports and
replay4 has 1 report; these differ from the user's newer root replay3/4, each
with 5 reports. The newer files were additionally measured by absolute path.
Neither the corpus nor its denominator was changed.

Measurement: `load_battle_from_replay(path, index, trial=True)`, original bundle
speeds, souls, challenge and hero skills, `BattleEngine` default
`duola_rules='june_2026'`, `trace_states=True`. Seeds 0-9 supply the ten-seed
counts below; seed 42 is measured separately. Every official winner is team0.
Counts always mean **team0 wins**.

| Root report indices | Before, original UIDs | Before, renamed team1 | After, either UID scheme | Seed42 winner before -> after | Seed42 steps before -> after |
| --- | --- | --- | --- | --- | --- |
| `战斗回放3.json#0/#1/#2/#3/#4` (each) | 10/10 | 0/10 | 0/10 | 0 -> 1 | 46 -> 40 |
| `战斗回放4.json#0` | 10/10 | 0/10 | 0/10 | 0 -> 1 | 46 -> 40 |
| `战斗回放4.json#1/#2/#3/#4` (each) | 9/10 | 10/10 | 10/10 | 0 -> 0 | 37 -> 35 |

Replay4#1-4's pre-fix losses occur at seed5; those four reports switch from
team1 to team0 at that seed. Across seeds 0-9, root replay3 moves from 50/50
matches to 0/50; root replay4 moves from 46/50 to 40/50. At seed42 the combined
newer root files move from 10/10 matches to 4/10. The newly exposed official
winner mismatches are exactly replay3#0-4 and replay4#0.

Across the 10 reports and 11 seeds, original-versus-renamed complete log equality
moves from **0/110 to 110/110**. In addition, all 110 fixed original-ID traces
equal the pre-fix renamed-ID traces. Diagnostics in these real replay logs
contain UID labels: only those explicitly UID-labelled numbers are inverse
mapped, in addition to structured actor/target/state identities. Damage values,
counts and other numeric fields are never text-replaced.

This environment reproduces the reported flip in the direction 10/10 -> 0/10
when counting team0 wins (0/10 -> 10/10 for team1). Remaining gameplay accuracy
differences are preserved and recorded; no winner overrides or score tuning
were added.

Raw logs, trial rows with per-run SHA-256, and the reproduction probe are retained
under `work/uid_collision/` and in the delivered verification archive.
