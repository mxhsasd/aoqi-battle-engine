import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import hero_skills as hero_fx
from engine.config import data_path
from engine.damage import strike
from engine.data_loader import load_battle_from_replay
from engine.models import DamageKind, Unit
from engine.replay_compare import compare_bundle
from engine.runner import BattleEngine
from engine.skills.core_pets import jieshen_priority_target
from engine.skills.registry import get_handler_for_unit


def unit(uid, team, attr, race_id=9000, x=0, y=0, name='U', **kw):
    return Unit(uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr=attr, **kw)


def noah_team():
    # 神光 / 神灵 / 神无极 / 神光：4位且3种
    return [unit(4, 1, '25', race_id=7517, name='[灵初]擎穹凰临·诺亚', x=2, y=2),
            unit(3, 1, '26', x=0, y=0), unit(5, 1, '27', x=0, y=1), unit(2, 1, '25', x=1, y=0)]


class TestNoahHeroSkill(unittest.TestCase):
    def test_condition_counts_used_units_only(self):
        team = noah_team()
        self.assertTrue(hero_fx.noah_condition_met(team))
        # 只有2种神属性：不触发
        self.assertFalse(hero_fx.noah_condition_met([unit(i, 1, '25') for i in range(5)]))
        # 契约兽不算“使用”的精灵
        team[3].is_contract = True
        self.assertFalse(hero_fx.noah_condition_met(team))

    def test_big_round_start_grants_preempt_only_with_hero_selected(self):
        enemy = [unit(1, 0, '23')]
        e = BattleEngine(enemy, noah_team(), hero_skills={1: 307517})
        hero_fx.on_big_round_start(e, 1)
        noah = e.sides[1].units[0]
        self.assertTrue(noah.has_status('抢占先机'))
        e2 = BattleEngine([unit(1, 0, '23')], noah_team(), hero_skills={1: 307605})
        hero_fx.on_big_round_start(e2, 1)
        self.assertFalse(e2.sides[1].units[0].has_status('抢占先机'))

    def test_mark_stacks_after_hits_and_spreads_on_death(self):
        a = unit(1, 0, '23', x=1, y=0)
        b = unit(2, 0, '23', x=1, y=1)
        c = unit(3, 0, '23', x=0, y=0)
        e = BattleEngine([a, b, c], noah_team(), hero_skills={1: 307517})
        noah = e.sides[1].units[0]
        hero_fx.on_big_round_start(e, 1)
        hero_fx.on_before_cast(e, noah, [a])
        self.assertTrue(a.has_status('凰临印记'))
        self.assertEqual(hero_fx.anti_crit_penalty(a), 0.0)  # 受到攻击后才降低
        # 只在下1次出手前挂印记
        hero_fx.on_before_cast(e, noah, [b])
        self.assertFalse(b.has_status('凰临印记'))
        for _ in range(4):
            hero_fx.on_after_hit(e, a, True)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(a), 0.90)  # 最多3层
        hero_fx.on_after_hit(e, a, False)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(a), 0.90)
        a.hp = 0
        hero_fx.on_death(e, a)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(b), 0.60)  # 同纵列 x=1
        self.assertEqual(hero_fx.anti_crit_penalty(c), 0.0)
        hero_fx.on_after_hit(e, b, True)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(b), 0.60)
        hero_fx.on_after_hit(e, b, True)
        self.assertEqual(hero_fx.anti_crit_penalty(b), 0.0)  # 持续2次受击


class TestNoahReplayFirstActor(unittest.TestCase):
    def test_superbaihu_replay_noah_acts_first(self):
        path = data_path('replay_dir', 'data/replays') / '20261120191638-1-fail.txt'
        if not path.exists():
            self.skipTest('本机缺少战报')
        bundle = load_battle_from_replay(str(path), 0)
        self.assertEqual(bundle.hero_skills, {0: 307217, 1: 307517})
        result = compare_bundle(bundle, 42)
        first_off, first_eng = result['official_trace'][0], result['engine_trace'][0]
        self.assertEqual(first_off['actor'], [1, 4])
        self.assertEqual(first_eng['actor'], [1, 4])
        self.assertEqual(first_eng['targets'][0]['key'], first_off['targets'][0]['key'])


def biqiong_team():
    # 神草 / 神水 / 神火 / 神无极：4位且4种
    return [unit(11, 0, '21', x=0, y=0, hp=1e7, hp_max=1e7), unit(12, 0, '22', x=0, y=1, hp=1e7, hp_max=1e7),
            unit(13, 0, '23', x=0, y=2, hp=1e7, hp_max=1e7), unit(14, 0, '27', x=1, y=0, hp=1e7, hp_max=1e7)]


class TestBiqiongHeroSkill(unittest.TestCase):
    def test_condition(self):
        self.assertTrue(hero_fx.biqiong_condition_met(biqiong_team()))
        self.assertFalse(hero_fx.biqiong_condition_met(biqiong_team()[:3]))
        self.assertFalse(hero_fx.biqiong_condition_met([unit(i, 0, '21') for i in range(5)]))

    def _engine(self, hs=307616, team=None):
        e = BattleEngine(team or biqiong_team(), [unit(1, 1, '25', hp=1e7, hp_max=1e7)], hero_skills={0: hs})
        e.current_big_round = 1
        hero_fx.on_big_round_start(e, 0)
        return e

    def test_triggers_at_2000_pct_once_per_big_round(self):
        e = self._engine()
        side = e.sides[0]
        side.units[0].big_round_mult_taken = 1200.0
        side.units[1].big_round_mult_taken = 799.0
        self.assertFalse(hero_fx.check_biqiong(e, 0))
        hero_fx.record_mult_taken(side.units[2], DamageKind.DESTROY, 1.0, False)
        self.assertTrue(hero_fx.check_biqiong(e, 0))
        for u in side.units:
            boost = [s for s in u.statuses if s.name == '伤害提升']
            self.assertEqual(len(boost), 1)
            self.assertAlmostEqual(boost[0].value, 0.60)
            self.assertEqual((boost[0].remaining_turns, boost[0].timing_unit), (6, 'own_full_turn'))
        side.units[0].big_round_mult_taken += 5000.0
        self.assertFalse(hero_fx.check_biqiong(e, 0))  # 同一大回合仅1次
        e.current_big_round = 2
        hero_fx.on_big_round_start(e, 0)
        self.assertEqual(sum(u.big_round_mult_taken for u in side.units), 0.0)
        side.units[0].big_round_mult_taken = 2000.0
        self.assertTrue(hero_fx.check_biqiong(e, 0))

    def test_counts_only_landed_attack_and_destroy(self):
        u = unit(1, 0, '21')
        hero_fx.record_mult_taken(u, DamageKind.ATTACK, 400.0, False)
        hero_fx.record_mult_taken(u, DamageKind.DESTROY, 100.0, False)
        hero_fx.record_mult_taken(u, DamageKind.ATTACK, 400.0, True)   # 闪避
        hero_fx.record_mult_taken(u, DamageKind.FIXED, 300.0, False)
        hero_fx.record_mult_taken(u, DamageKind.DOT, 300.0, False)
        self.assertAlmostEqual(u.big_round_mult_taken, 500.0)

    def test_strike_records_mult(self):
        a, t = unit(1, 1, '25', atk=1e5), unit(2, 0, '21', hp=1e9, hp_max=1e9)
        strike(a, t, 400.0, rng=random.Random(1), force_dodge=False)
        self.assertAlmostEqual(t.big_round_mult_taken, 400.0)

    def test_condition_not_met_or_other_hero(self):
        e = self._engine(team=biqiong_team()[:3])
        e.sides[0].units[0].big_round_mult_taken = 3000.0
        self.assertFalse(hero_fx.check_biqiong(e, 0))
        e2 = self._engine(hs=307517)
        e2.sides[0].units[0].big_round_mult_taken = 3000.0
        self.assertFalse(hero_fx.check_biqiong(e2, 0))


def liekong_team():
    # 6位神平衡 + 1位神攻；站位最前(x 小优先, 同列 y 小优先)的3位神平衡是 21/22/23
    pos = [(21, 0, 0), (22, 0, 1), (23, 1, 0), (24, 1, 1), (25, 2, 0), (26, 2, 1)]
    team = [unit(uid, 1, '25', x=x, y=y, role='神平衡', hp=1e7, hp_max=1e7, atk=1e5) for uid, x, y in pos]
    team.append(unit(27, 1, '23', x=0, y=2, role='神攻', hp=1e7, hp_max=1e7))
    return team


class TestLiekongHeroSkill(unittest.TestCase):
    def _engine(self, team=None, enemies=None):
        enemies = enemies or [unit(1, 0, '21', x=0, y=0, hp=5e6, hp_max=5e6),
                              unit(2, 0, '21', x=0, y=1, hp=3e6, hp_max=5e6)]
        e = BattleEngine(enemies, team or liekong_team(), hero_skills={1: 306553}, rng=random.Random(3))
        e.current_big_round = 1
        return e

    def test_condition_and_front_three(self):
        self.assertTrue(hero_fx.liekong_condition_met(liekong_team()))
        self.assertFalse(hero_fx.liekong_condition_met(liekong_team()[:4]))
        e = self._engine()
        hero_fx.on_big_round_start(e, 1)
        got = sorted(u.uid for u in e.sides[1].units if u.has_status('裂空炎狱'))
        self.assertEqual(got, [21, 22, 23])

    def test_full_turn_end_destroys_lowest_hp_and_consumes(self):
        e = self._engine()
        hero_fx.on_big_round_start(e, 1)
        actor = next(u for u in e.sides[1].units if u.uid == 21)
        actor.full_turn_casts = 1
        low = next(u for u in e.sides[0].units if u.uid == 2)
        # 21 所在横排 y=0：21/23/25 都存活 -> 200%
        hero_fx.on_full_turn_end(e, 1, actor)
        self.assertLess(low.hp, 3e6)
        self.assertFalse(actor.has_status('裂空炎狱'))
        dealt = 3e6 - low.hp
        hp_before = low.hp
        hero_fx.on_full_turn_end(e, 1, actor)  # 已消耗，不再触发
        self.assertEqual(low.hp, hp_before)
        # 同排有阵亡 -> 100%
        e2 = self._engine()
        hero_fx.on_big_round_start(e2, 1)
        a2 = next(u for u in e2.sides[1].units if u.uid == 21)
        a2.full_turn_casts = 1
        next(u for u in e2.sides[1].units if u.uid == 25).hp = 0
        low2 = next(u for u in e2.sides[0].units if u.uid == 2)
        hero_fx.on_full_turn_end(e2, 1, a2)
        self.assertAlmostEqual(3e6 - low2.hp, dealt / 2, delta=dealt * 0.02)

    def test_no_trigger_without_cast_or_charge(self):
        e = self._engine()
        hero_fx.on_big_round_start(e, 1)
        low = next(u for u in e.sides[0].units if u.uid == 2)
        idle = next(u for u in e.sides[1].units if u.uid == 21)
        hero_fx.on_full_turn_end(e, 1, idle)  # 未出手
        no_charge = next(u for u in e.sides[1].units if u.uid == 24)
        no_charge.full_turn_casts = 1
        hero_fx.on_full_turn_end(e, 1, no_charge)
        self.assertEqual(low.hp, 3e6)


class TestYiJieshen(unittest.TestCase):
    def _units(self):
        yi = unit(1, 0, '22', race_id=7546, name='[灵初]圣意解神·亦', x=0, y=0, role='神速', hp=1e7, hp_max=1e7)
        ally = unit(2, 0, '23', x=1, y=0, role='神攻', hp=1e7, hp_max=1e7)
        foes = [unit(10, 1, '23', x=0, y=0, role='神平衡', fight_power=33000, hp=1e7, hp_max=1e7),
                unit(11, 1, '23', x=2, y=2, role='神攻', fight_power=32000, hp=1e7, hp_max=1e7),
                unit(12, 1, '23', x=1, y=1, role='神速', fight_power=31000, hp=1e7, hp_max=1e7)]
        return yi, ally, foes

    def test_longzun_grants_hide_control_and_mark(self):
        yi, ally, foes = self._units()
        e = BattleEngine([yi, ally], foes)
        yi.flags.add('龙尊权能')
        get_handler_for_unit(7546, yi.name).on_battle_enter(e, yi)
        hide = next(s for s in yi.statuses if s.name == '隐身')
        self.assertEqual((hide.remaining_turns, hide.timing_unit), (3, 'big_round'))
        self.assertTrue(yi.has_status('解神掌控'))
        # 神平衡 33000 不计；神攻/神速中最高的是 uid 11
        self.assertEqual([f.uid for f in foes if f.has_status('解神印记')], [11])
        self.assertIs(jieshen_priority_target(e, yi), foes[1])
        self.assertIs(jieshen_priority_target(e, foes[1]), yi)   # 无视隐身
        self.assertIsNone(jieshen_priority_target(e, foes[0]))
        self.assertIsNone(jieshen_priority_target(e, ally))
        foes[1].hp = 0
        self.assertIsNone(jieshen_priority_target(e, yi))

    def test_without_longzun_nothing(self):
        yi, ally, foes = self._units()
        e = BattleEngine([yi, ally], foes)
        get_handler_for_unit(7546, yi.name).on_battle_enter(e, yi)
        self.assertFalse(yi.has_status('隐身') or yi.has_status('解神掌控'))
        self.assertFalse(any(f.has_status('解神印记') for f in foes))

    def test_fallback_to_other_roles(self):
        yi, ally, foes = self._units()
        for f in foes:
            f.role = '神盾'
        e = BattleEngine([yi, ally], foes)
        yi.flags.add('龙尊权能')
        get_handler_for_unit(7546, yi.name).on_battle_enter(e, yi)
        self.assertEqual([f.uid for f in foes if f.has_status('解神印记')], [10])

    def test_replay_192820_ji_first_target(self):
        path = data_path('replay_dir', 'data/replays') / '20261120192820-1-fail.txt'
        if not path.exists():
            self.skipTest('本机缺少战报')
        result = compare_bundle(load_battle_from_replay(str(path), 0), 42)
        off, eng = result['official_trace'], result['engine_trace']
        self.assertEqual(eng[0]['actor'], off[0]['actor'])
        self.assertEqual(eng[0]['targets'][0]['key'], off[0]['targets'][0]['key'])  # 亦隐身 -> 极打诺亚 1095


class TestHeroSkillIdFallback(unittest.TestCase):
    def test_skin_hero_skill_id_counts_even_without_30race_match(self):
        """皮肤英雄技 id 未必等于 30{raceId}（7260 → 307225 群星归寂）；
        players[0].hs>0 即存在生效英雄技，应吃到属性效果与 5w 血量扣除。"""
        import json
        import tempfile

        report = {
            "win": 0,
            "fr": [],
            "or": {"sn": "", "team": [
                {"id": 0, "players": [{"hs": 307225, "sp": 1000, "cts": [{
                    "id": 100006, "raceId": 7260, "name": "无尽夏日·超神",
                    "maxHp": 1_000_000, "hp": 1_000_000,
                    "nskill": 107260, "uskills": "207260",
                    "x": 0, "y": 0, "attr": "24", "vigour": 130}]}]},
                {"id": 1, "players": [{"hs": 0, "sp": 900, "cts": [{
                    "id": 1, "raceId": 7260, "name": "无尽夏日·超神",
                    "maxHp": 2_000_000, "hp": 2_000_000,
                    "nskill": 107260, "uskills": "207260",
                    "x": 0, "y": 0, "attr": "24", "vigour": 130}]}]},
            ]},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False)
            path = fh.name
        try:
            bundle = load_battle_from_replay(path, 0)
        finally:
            os.unlink(path)
        self.assertEqual(bundle.hero_skills.get(0), 307225)
        u = bundle.team0_units[0]
        self.assertTrue(u.hero_atk_boost)
        self.assertTrue(u.hero_dmg_red)
        self.assertEqual(u.base_hp_max, 950_000.0)
        v = bundle.team1_units[0]
        self.assertFalse(v.hero_atk_boost)
        self.assertFalse(v.hero_dmg_red)
        self.assertEqual(v.base_hp_max, 2_000_000.0)


if __name__ == '__main__':
    unittest.main()
