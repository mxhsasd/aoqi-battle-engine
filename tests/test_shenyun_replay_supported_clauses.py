"""P3 第 657 批：回放直接命中的 5992 / 6295 超杀条款，按真实 _execute_cast 实算核验。

对应 `14 待补验证.csv` 中三条此前只有 handler 代码、没有行为断言的条款：
- 205992:1 攻击1位精灵，造成200%伤害；
- 205992:2 出手后，吸收目标100点气势，并获得2点通灵之魂；
- 206295:1 攻击3位精灵，合计造成450%伤害。

断言口径：
- 倍率以引擎 `_execute_cast` 写进 `HitResult.mult_pct` 的实际生效值为准；
- 5992 用仍存活的目标核验吸收/加魂（既有用例只覆盖了击杀目标的吸收）；
- 6295 用 4 个存活敌人核验“合计 450% 分摊给 3 位”，每位 150%，第 4 位不出手。
"""

import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_fox(vigour):
    return Unit(
        3152, 5992, "[神运]勇者之路·狐光", 0, 0, 0,
        atk=1_000_000, crit_rate=0, vigour=vigour, vigour_max=130,
    )


def make_target(uid, *, vigour):
    return Unit(
        uid, 9001, f"靶子{uid}", 1, 0, 0,
        hp=10_000_000, hp_max=10_000_000, base_hp_max=10_000_000,
        dodge_rate=0, vigour=vigour, vigour_max=130,
    )


class Huguang5992ReplayClauseTests(unittest.TestCase):
    def _cast(self, fox_vigour, target_vigour, soul_points=3):
        caster = make_fox(fox_vigour)
        target = make_target(2552, vigour=target_vigour)
        soul = SoulState(0, get_resonance_rule(220483), points=soul_points)
        engine = BattleEngine([caster], [target], soul0=soul)
        engine._execute_cast(caster)
        return caster, target, soul, engine.log.steps[-1]

    def test_205992_1_super_hits_exactly_one_unit_at_200_percent(self):
        _, target, _, step = self._cast(130, 130)

        self.assertTrue(step.is_super)
        self.assertEqual(len(step.hits), 1)
        hit = step.hits[0]
        self.assertEqual(hit.target_uid, target.uid)
        self.assertEqual(hit.mult_pct, 200.0)
        self.assertFalse(hit.dodged)
        self.assertFalse(hit.immune)
        self.assertGreater(hit.raw, 0.0)
        self.assertGreater(hit.to_hp, 0.0)
        # 200% 实际落到血量上：目标只掉这一击的血量，且这一击不是击杀。
        self.assertFalse(hit.died)
        self.assertAlmostEqual(target.hp, target.hp_max - hit.to_hp)

    def test_205992_2_super_after_cast_drains_exactly_100_vigour_and_adds_two_souls(self):
        caster, target, soul, step = self._cast(130, 130)

        self.assertTrue(step.is_super)
        self.assertEqual(len(step.hits), 1)
        self.assertTrue(target.alive)

        # 超杀先清空自身130气势 → 吸收目标100 → 回到100。
        self.assertEqual(caster.vigour, 100)
        # 目标原有130气势（高于100），只被吸走100：130 → 30，受击回气+25 → 55。
        # 若错误地全吸130，目标会是 0+25=25；若未吸收，则会是 130+25 封顶130。
        self.assertEqual(target.vigour, 55)
        # 出手后 +2 点通灵之魂（沿用既有校准用例的 220483 规则：3 → 5）。
        self.assertEqual(soul.points, 5)

    def test_205992_normal_cast_does_not_absorb_or_add_souls(self):
        caster, target, soul, step = self._cast(50, 100, soul_points=3)

        self.assertFalse(step.is_super)
        self.assertEqual(len(step.hits), 1)
        self.assertEqual(step.hits[0].mult_pct, 100.0)
        # 普攻不吸气势、不加魂：目标只是自然受击回气 100 → 125。
        self.assertEqual(target.vigour, 125)
        self.assertEqual(soul.points, 3)
        # 施放者只拿到神运普攻的自然回气：50 → 100。
        self.assertEqual(caster.vigour, 100)


class Luyingarde6295ReplayClauseTests(unittest.TestCase):
    def test_206295_1_super_hits_three_units_at_150_each_totalling_450_percent(self):
        unit = Unit(
            1, 6295, "[神运]永沦终湮·路因加德", 0, 0, 0,
            atk=1_000_000, patk=1_000_000, crit_rate=0,
            vigour=130, vigour_max=130,
        )
        enemies = [
            Unit(
                101 + i, 9001, f"敌{i}", 1, i, 0,
                hp=50_000_000, hp_max=50_000_000, base_hp_max=50_000_000,
                dodge_rate=0, def_val=10_000, pdef=10_000,
            )
            for i in range(4)
        ]
        engine = BattleEngine([unit], enemies)
        REGISTRY[6295].on_battle_enter(engine, unit)

        engine._execute_cast(unit)
        step = engine.log.steps[-1]

        self.assertTrue(step.is_super)
        self.assertEqual(len(step.hits), 3)
        self.assertEqual({hit.target_uid for hit in step.hits}, {101, 102, 103})
        self.assertTrue(all(hit.mult_pct == 150.0 for hit in step.hits))
        self.assertEqual(sum(hit.mult_pct for hit in step.hits), 450.0)

        # 四个同面板敌人，前三位各吃一份相同的 150% 伤害；第 4 位未被选中。
        self.assertEqual(len({round(hit.raw, 6) for hit in step.hits}), 1)
        for enemy, hit in zip(enemies[:3], step.hits):
            self.assertEqual(hit.target_uid, enemy.uid)
            self.assertFalse(hit.dodged)
            self.assertGreater(hit.raw, 0.0)
            self.assertGreater(hit.to_hp, 0.0)
            self.assertFalse(hit.died)
            self.assertAlmostEqual(enemy.hp, enemy.hp_max - hit.to_hp)
        self.assertEqual(enemies[3].hp, enemies[3].hp_max)


if __name__ == "__main__":
    unittest.main()
