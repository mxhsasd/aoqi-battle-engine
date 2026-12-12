import random
import unittest

from engine.damage import strike
from engine.models import Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule


def _make(uid: int, name: str, *, team: int = 0, race_id: int = 0, attr: str = "神无极",
          x: int = 0, y: int = 0, hp: float = 2_000_000.0, atk: float = 500_000.0,
          vigour: int = 130) -> Unit:
    return Unit(
        uid=uid, name=name, team_id=team, race_id=race_id, attr=attr,
        x=x, y=y, hp=hp, hp_max=hp, atk=atk, patk=atk, matk=atk,
        def_val=100_000.0, pdef=100_000.0, mdef=100_000.0,
        speed=1500, vigour=vigour, block_rate=0.0, dodge_rate=0.0,
        crit_rate=0.0, anti_crit_rate=0.0,
    )


class TestShenyunJi6371Handler(unittest.TestCase):
    def test_super_grants_150pct_shield_and_seals_enemy_max_2_times(self):
        ji = _make(1, "[神运]元始御尊·极", team=0, race_id=6371, x=0, y=0, hp=1_000_000.0)
        e1 = _make(2, "敌1", team=1, attr="神火", x=0, y=0, hp=50_000_000.0)
        eng = BattleEngine([ji], [e1], rng=random.Random(1))
        eng._phase_battle_enter()
        self.assertTrue(ji.has_status("元素活化"))
        self.assertEqual(ji.skill_budgets.get("wuji_power_charges", 0), 0)

        for _ in range(3):
            ji.vigour = 100
            eng._execute_cast(ji)
        self.assertEqual(ji.skill_budgets["ji6371_shield_cnt"], 2)
        self.assertEqual(ji.skill_budgets["ji6371_seal_cnt"], 2)
        self.assertGreater(ji.shield_att, 0.0)
        self.assertTrue(e1.is_super_sealed())

    def test_non_wuji_damage_reduction_upgrades_to_60pct(self):
        ji = _make(1, "[神运]元始御尊·极", team=0, race_id=6371, x=0, y=0)
        wuji_att = _make(2, "神无极攻", team=1, attr="神无极", x=0, y=0)
        fire_att = _make(3, "神火攻", team=1, attr="神火", x=1, y=0)
        eng = BattleEngine([ji], [wuji_att, fire_att], rng=random.Random(2))
        eng._phase_battle_enter()

        # 神无极攻击仅享 30% 基础减伤；神火攻击触发 60% 减伤（且均不触发属性克制）
        ji_hp_before = ji.hp
        h_wuji = strike(wuji_att, ji, 100.0, rng=random.Random(2))
        ji.hp = ji_hp_before
        ji.dmg_red = 0.30
        h_fire = strike(fire_att, ji, 100.0, rng=random.Random(2))
        self.assertGreater(h_wuji.to_hp, h_fire.to_hp)

    def test_four_wuji_allies_grant_wuji_power_and_4th_layer_seals(self):
        ji = _make(1, "[神运]元始御尊·极", team=0, race_id=6371, x=0, y=0, vigour=50)
        a2 = _make(2, "队友2", team=0, attr="神无极", x=1, y=0, vigour=50)
        a3 = _make(3, "队友3", team=0, attr="神无极", x=2, y=0, vigour=0)
        a4 = _make(4, "队友4", team=0, attr="神无极", x=2, y=1, vigour=0)
        e1 = _make(5, "敌1", team=1, attr="神火", x=0, y=0, hp=50_000_000.0)
        s0 = SoulState(0, get_resonance_rule(220483), points=0, owner_uid=2)
        s1 = SoulState(1, get_resonance_rule(220483), points=5, owner_uid=99)
        eng = BattleEngine([ji, a2, a3, a4], [e1], soul0=s0, soul1=s1, rng=random.Random(3))
        eng._phase_battle_enter()

        for u in (ji, a2, a3, a4):
            self.assertEqual(u.skill_budgets.get("wuji_power_charges"), 2)

        for actor in (ji, a2, a3, a4):
            eng._execute_cast(actor, force_normal=True)
        self.assertEqual(ji.skill_budgets.get("wuji_zhiyuan_layers"), 4)
        self.assertGreaterEqual(s0.points, 4)
        self.assertTrue(e1.is_super_sealed())
        self.assertEqual(s1.points, 2)


if __name__ == "__main__":
    unittest.main()
