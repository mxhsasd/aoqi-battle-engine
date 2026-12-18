import copy
import json
import random
import unittest
from dataclasses import asdict
from unittest.mock import patch

from engine.damage import HitResult
from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine, StepEvent
from engine.skills.bwiki_auto import BwikiAutoHandler
from engine.skills.registry import get_handler_for_unit
from engine.soul import SoulState, get_resonance_rule


def unit(team, uid=3352, **kwargs):
    return Unit(uid=uid, team_id=team, race_id=kwargs.pop('race_id', 99000),
                name=kwargs.pop('name', 'mirror'), x=kwargs.pop('x', 0),
                y=kwargs.pop('y', 0), **kwargs)


def hit(team):
    return HitResult('mirror', 'mirror', 100.0, target_uid=3352, target_team=team)


def trace_bytes(log, inverse):
    """Undo only the deliberate team1 renaming; compare every log field."""
    data = asdict(log)
    for step in data['steps']:
        if step['team_id'] == 1:
            step['actor_uid'] = inverse.get(step['actor_uid'], step['actor_uid'])
        for hit in step['hits']:
            if hit['target_team'] == 1:
                hit['target_uid'] = inverse.get(hit['target_uid'], hit['target_uid'])
        for field in ('state_after', 'state_after_full_turn'):
            if step[field] is not None:
                step[field] = {
                    f"{tid}:{inverse.get(int(uid), int(uid)) if tid == '1' else uid}": value
                    for key, value in step[field].items()
                    for tid, uid in [key.split(':')]
                }
    for event in data.get('vigour_events', []):
        if event['team_id'] == 1:
            event['uid'] = inverse.get(event['uid'], event['uid'])
        if event['source_uid'] is not None:
            event['source_uid'] = inverse.get(event['source_uid'], event['source_uid'])
    return json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()


class UnitIdentityTests(unittest.TestCase):
    def test_symmetric_battle_trace_is_invariant_under_enemy_uid_renaming(self):
        for seed in range(10):
            for first_team in (0, 1):
                for frenzy in (None, (0, 0), (0, 1), (1, 0), (1, 1)):
                    with self.subTest(seed=seed, first_team=first_team, frenzy=frenzy):
                        teams = [[unit(tid, uid, y=i, atk=75_000, crit_rate=0.45,
                                       dodge_rate=0.25, block_rate=0.2)
                                  for i, uid in enumerate((3352, 3356, 3360))]
                                 for tid in (0, 1)]
                        traces = []
                        for remap in (False, True):
                            left, right = copy.deepcopy(teams)
                            inverse = {}
                            if remap:
                                for i, member in enumerate(right):
                                    inverse[5000 + i] = member.uid
                                    member.uid = 5000 + i
                            engine = BattleEngine(left, right, rng=random.Random(seed),
                                                  team0_speed=2 if first_team == 0 else 1,
                                                  team1_speed=2 if first_team == 1 else 1,
                                                  trace_states=True)
                            run_turn = engine._run_full_turn
                            fired = False

                            def with_frenzy(*args, **kwargs):
                                nonlocal fired
                                run_turn(*args, **kwargs)
                                if not fired and frenzy is not None and args[0] == frenzy[0]:
                                    fired = True
                                    engine._battle_frenzy_team = frenzy[1]

                            with patch.object(engine, '_run_full_turn', side_effect=with_frenzy):
                                log = engine.run()
                            self.assertEqual({step.team_id for step in log.steps}, {0, 1})
                            traces.append(trace_bytes(log, inverse))
                        self.assertEqual(*traces)

    def test_extra_hits_deduplicate_by_team_and_uid(self):
        left, right = unit(0), unit(1)
        engine = BattleEngine([left], [right])
        engine.enqueue_extra_hit(left, count=2)
        engine.enqueue_extra_hit(right, count=2)
        engine.enqueue_extra_hit(left)
        engine.enqueue_extra_hit(right)
        self.assertEqual([(u.team_id, u.uid) for u in engine._extra_hit_queue],
                         [(0, 3352), (0, 3352), (1, 3352), (1, 3352)])
        with patch.object(engine, '_execute_cast') as cast:
            engine._drain_pr_queues(3352, team_id=1, pr=1, is_resonance=False)
        self.assertEqual([call.args[0].team_id for call in cast.call_args_list], [1, 1])
        self.assertEqual([u.team_id for u in engine._extra_hit_queue], [0, 0])

    def test_direct_combo_is_scoped_to_current_team(self):
        left, right = unit(0), unit(1)
        ally = unit(1, 3356, y=1)
        engine = BattleEngine([left], [right, ally])
        engine.grant_combo(left, source_id=3352, mode='direct')
        engine.grant_combo(ally, source_id=3352)
        engine.grant_combo(right, source_id=3352, mode='direct')
        self.assertIs(engine._pop_next_combo(3352, team_id=1)[0], right)
        self.assertIs(engine._pop_next_combo(3352, team_id=1)[0], ally)
        self.assertIs(engine._pop_next_combo(3352, team_id=0)[0], left)

    def test_burn_uses_actual_caster_even_after_confused_self_hit(self):
        for caster_team in (0, 1):
            for self_hit in (False, True):
                with self.subTest(caster_team=caster_team, self_hit=self_hit):
                    caster = unit(caster_team, race_id=6491, atk=100_000)
                    enemy = unit(1 - caster_team, atk=900_000)
                    teams = {caster_team: [caster], 1 - caster_team: [enemy]}
                    engine = BattleEngine(teams[0], teams[1])
                    target = caster if self_hit else enemy
                    get_handler_for_unit(6491).on_before_cast(engine, caster, True, [target])
                    engine._tick_statuses_on_full_turn_end(target.team_id)
                    self.assertEqual(target.hp, 925_000)

    def test_status_refresh_distinguishes_casters_with_same_uid(self):
        target = unit(0)
        for independent in (False, True):
            with self.subTest(independent=independent):
                target.statuses.clear()
                for team, turns in ((0, 2), (1, 3), (0, 5)):
                    target.add_status(StatusInstance(
                        'burn', source_unit_id=3352, source_team_id=team,
                        remaining_turns=turns, refresh_on_reapply=True, independent=independent,
                    ))
                self.assertEqual([(s.source_team_id, s.remaining_turns, s.stacks)
                                  for s in target.statuses], [(0, 5, 1), (1, 3, 1)])

    def test_noah_self_hit_does_not_drain_enemy_with_same_uid(self):
        caster, enemy = unit(0, race_id=7517), unit(1, resist_point=0)
        engine = BattleEngine([caster], [enemy])
        handler = get_handler_for_unit(7517)
        handler.on_after_cast(engine, caster, False,
                              [hit(0)])
        self.assertEqual(enemy.vigour, 130)
        caster.skill_budgets.clear()
        handler.on_after_cast(engine, caster, False,
                              [hit(1)] * 2)
        self.assertEqual(enemy.vigour, 30)

    def test_auto_vigour_drop_uses_hit_team_before_uid_deduplication(self):
        caster, enemy = unit(0), unit(1, resist_point=0)
        engine = BattleEngine([caster], [enemy])
        handler = BwikiAutoHandler('test', {})
        handler.after_attack_vigour_drop = 50
        handler.after_attack_vigour_drop_resist = 0
        handler.on_after_cast(engine, caster, False,
                              [hit(0)])
        self.assertEqual(enemy.vigour, 130)
        caster.skill_budgets.clear()
        handler.on_after_cast(engine, caster, False,
                              [hit(0), hit(1)])
        self.assertEqual(enemy.vigour, 80)

    def test_golden_longzun_self_hit_does_not_attack_enemy_row(self):
        caster, enemy = unit(0), unit(1)
        engine = BattleEngine([caster], [enemy])
        handler = BwikiAutoHandler('煌耀璨金·龙尊', {})
        handler.on_after_cast(engine, caster, True,
                              [hit(0)])
        self.assertEqual(enemy.hp, enemy.hp_max)

    def test_lei_does_not_claim_enemy_duel_mark_on_self_hit(self):
        left, right = unit(0, race_id=6984), unit(1, race_id=6984)
        engine = BattleEngine([left], [right])
        handler = get_handler_for_unit(6984)
        handler.on_battle_enter(engine, left)
        handler.on_battle_enter(engine, right)
        handler.on_before_cast(engine, left, False, [left])
        self.assertFalse(left.has_status('固伤提升'))
        handler.on_before_cast(engine, left, False, [right])
        self.assertTrue(left.has_status('固伤提升'))

    def test_clone_ids_do_not_depend_on_opposing_roster(self):
        clone_ids = []
        for enemy_uid in (3352, 5000):
            caster, enemy = unit(0, race_id=7666), unit(1, enemy_uid)
            caster.flags.add("龙尊权能")
            engine = BattleEngine([caster], [enemy])
            get_handler_for_unit(7666).on_battle_enter(engine, caster)
            clone_ids.append([u.uid for u in engine.sides[0].units])
        self.assertEqual(clone_ids, [[3352, 3353, 3354]] * 2)

    def test_anhei_last_resonance_actor_is_team_qualified(self):
        caster, enemy = unit(0, race_id=6471, name='暗黑'), unit(1, name='暗黑')
        soul = SoulState(0, get_resonance_rule(220459), owner_uid=3352)
        engine = BattleEngine([caster], [enemy], soul0=soul)
        engine.log.steps.append(StepEvent(1, 1, 1, 3352, '暗黑', False, False, notes=['通灵']))
        get_handler_for_unit(6471).on_full_turn_end(engine, caster, 0)
        self.assertEqual(soul.points, 4)


if __name__ == '__main__':
    unittest.main()
