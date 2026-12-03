"""Portable regressions for the stage-three transform and opening damage."""
import copy
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from engine.challenge import (SHURE_ELITE_PIERCE_RATE,
                              make_screenshot_transform_challenge)
from engine.damage import HitResult
from engine.data_loader import load_battle_from_replay
from engine.models import DamageKind, Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import superdragon_round_start, superstar_after_hit
from engine.skills.registry import SkillHandler, SkillSpec, get_handler_for_unit

FIXTURE = Path(__file__).parent / 'fixtures' / 'stage3_v4_opening.json'


def unit(uid, team, **kwargs):
    values = dict(uid=uid, race_id=9000 + uid, name=f'U{uid}', team_id=team,
                  x=0, y=0, hp=50_000_000, hp_max=50_000_000,
                  base_hp_max=50_000_000, atk=1_000_000)
    values.update(kwargs)
    return Unit(**values)


class Stage3V4Tests(unittest.TestCase):
    def test_transform_keeps_two_high_damage_targets(self):
        boss = unit(1, 1, is_elite=True, transformed_from=7319, vigour=130)
        targets = [unit(10 + i, 0, x=i, y=i, block_rate=0) for i in range(3)]
        engine = BattleEngine(targets, [boss], rng=random.Random(42),
                              challenge=make_screenshot_transform_challenge(transformed_attack_floor=True))
        engine._execute_cast(boss)
        hits = engine.log.steps[-1].hits
        self.assertEqual(len(hits), 2)
        self.assertEqual(len({h.target_uid for h in hits}), 2)
        self.assertTrue(all(h.mult_pct >= 400 and h.to_hp >= 4_000_000 for h in hits))

    def test_transformed_cached_spec_not_modified_and_shared_damage_floor(self):
        cached = SkillSpec(mult_pct=100, total_share=True)
        class CachedHandler(SkillHandler):
            def get_skill_spec(self, *args):
                return cached
        boss = unit(1, 1, is_elite=True, transformed_from=9999, vigour=130)
        engine = BattleEngine([unit(10, 0), unit(11, 0, y=1)], [boss],
                              challenge=make_screenshot_transform_challenge(transformed_attack_floor=True))
        with patch('engine.runner.get_handler_for_unit', return_value=CachedHandler()):
            engine._execute_cast(boss)
        self.assertEqual((cached.mult_pct, cached.target_count, cached.target_mode), (100, 1, 'front'))
        self.assertEqual([h.mult_pct for h in engine.log.steps[-1].hits], [400, 400])

    def test_pierce_and_transform_configuration_only_stage_three(self):
        data = json.loads(FIXTURE.read_text(encoding='utf-8'))
        stage3 = load_battle_from_replay(str(FIXTURE))
        self.assertAlmostEqual(stage3.challenge.elite_profile.pierce_rate, 1.9 - 3 / 19)
        for rid in (166196, 166852):
            changed = copy.deepcopy(data)
            boss = next(c for c in changed['br']['or']['team'][1]['players'][0]['cts'] if c['id'] == 1)
            boss.update(raceId=rid, maxHp=185_050_000, name='Stage 1/2')
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'replay.json'
                path.write_text(json.dumps(changed), encoding='utf-8')
                other = load_battle_from_replay(str(path))
            self.assertIsNone(other.challenge.elite_profile.pierce_rate)
            self.assertFalse(other.challenge.elite_profile.transformed_attack_floor)

    def test_all_target_shared_transform_keeps_per_target_floor(self):
        class SharedHandler(SkillHandler):
            def get_skill_spec(self, *args):
                return SkillSpec(mult_pct=1000, total_share=True, target_mode='all')
        boss = unit(1, 1, is_elite=True, transformed_from=9999, vigour=130)
        targets = [unit(10 + i, 0, x=i % 3, y=i // 3) for i in range(7)]
        engine = BattleEngine(targets, [boss],
                              challenge=make_screenshot_transform_challenge(transformed_attack_floor=True))
        with patch('engine.runner.get_handler_for_unit', return_value=SharedHandler()):
            engine._execute_cast(boss)
        self.assertEqual([h.mult_pct for h in engine.log.steps[-1].hits], [400] * 7)

    def test_noah_drain_once_and_resistance(self):
        noah = unit(1, 1, race_id=7522)
        target = unit(2, 0, vigour=130, resist_point=148)
        engine = BattleEngine([target], [noah])
        handler = get_handler_for_unit(7522)
        handler.on_battle_enter(engine, noah)
        handler.on_big_round_start(engine, noah, 1)
        hit = HitResult(noah.name, target.name, 200, target_uid=target.uid, target_team=0)
        handler.on_after_cast(engine, noah, False, [hit, hit])
        self.assertEqual(target.vigour, 30)
        target.vigour = 130
        handler.on_after_cast(engine, noah, False, [hit])
        self.assertEqual(target.vigour, 130)
        handler.on_big_round_start(engine, noah, 2)
        target.resist_point = 165
        handler.on_after_cast(engine, noah, False, [hit])
        self.assertEqual((target.vigour, target.resist_point), (130, 0))
        self.assertEqual(noah.flat_boost, 1500)
        self.assertEqual(handler.get_skill_spec(engine, noah, False).target_count, 2)

    def test_mark_deals_damage_even_when_attack_was_zero_and_consumes_once(self):
        source = unit(1, 1, race_id=7184, pierce_rate=0, hit_rate=10)
        source.flags.add('龙尊权能')
        front = unit(2, 0, block_point=1000, block_rate=10)
        other_row = unit(3, 0, y=1)
        engine = BattleEngine([front, other_row], [source])
        superdragon_round_start(engine, 1)
        self.assertTrue(front.has_status('超星标记'))
        self.assertFalse(other_row.has_status('超星标记'))
        hit = HitResult('Noah', front.name, 200, to_hp=0, is_block=True)
        before = front.hp
        superstar_after_hit(engine, front, hit)
        self.assertEqual(before - front.hp, 1_000_000)
        self.assertEqual(front.block_point, 1000)
        superstar_after_hit(engine, front, hit)
        self.assertEqual(before - front.hp, 1_000_000)

    def test_replay10_opening_and_outcome(self):
        b = load_battle_from_replay(str(FIXTURE))
        engine = BattleEngine(b.team0_units, b.team1_units, b.soul0, b.soul1,
                              challenge=b.challenge, hero_skills=b.hero_skills,
                              team0_speed=b.team0_speed, team1_speed=b.team1_speed,
                              rng=random.Random(42), trace_states=True)
        result = engine.run()
        self.assertEqual(result.winner, b.winner)
        self.assertEqual(result.steps[0].actor_uid, 100009)
        state = result.steps[0].state_after['0:1667']
        self.assertEqual(state['vigour'], 30)
        self.assertAlmostEqual(8_129_272 - state['hp'], 1_292_217, delta=10_000)
        self.assertTrue(any('超星标记' in e for e in result.events))
        boss = next(u for u in b.team1_units if u.uid == 1)
        self.assertEqual(boss.pierce_rate, SHURE_ELITE_PIERCE_RATE)


if __name__ == '__main__':
    unittest.main()
