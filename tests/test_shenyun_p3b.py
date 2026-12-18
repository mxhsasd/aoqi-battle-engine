import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0, atk=100_000.0,
              role="", attr="27", vigour=0, vigour_max=100, **kw):
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team,
        x=x, y=y, hp=hp, hp_max=hp, base_hp_max=hp,
        atk=atk, patk=atk, matk=0.0, def_val=10_000.0,
        pdef=10_000.0, mdef=10_000.0, role=role, attr=attr,
        vigour=vigour, vigour_max=vigour_max, **kw,
    )


class ShenyunP3bRegistrationTests(unittest.TestCase):
    def test_handlers_registered(self):
        names = {
            5264: "ShenyunYisa5264Handler",
            5455: "ShenyunAn5455Handler",
            6009: "ShenyunXixi6009Handler",
            6264: "ShenyunVictoria6264Handler",
        }
        for race_id, name in names.items():
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, name)


class ShenyunYisa5264Tests(unittest.TestCase):
    def _engine(self):
        yisa = make_unit(1, 5264, "造灵王者·以撒", attr="神灵")
        dead = make_unit(2, 9001, "已阵亡友军", x=1, y=0, hp=1_500_000.0)
        dead.hp = 0
        low = make_unit(3, 9002, "缺气友军", x=2, y=0, vigour=20)
        enemy = make_unit(4, 9003, "敌", team=1)
        return BattleEngine([yisa, dead, low], [enemy]), yisa, dead, low

    def test_super_revives_highest_hp_cap_dead_ally_and_restores_vigour(self):
        engine, yisa, dead, low = self._engine()
        handler = REGISTRY[5264]
        handler.on_after_cast(engine, yisa, True, [])
        self.assertGreater(dead.hp, 0)
        self.assertGreaterEqual(dead.immunity, 1)
        self.assertGreaterEqual(low.vigour, 70)
        self.assertEqual(yisa.skill_budgets["shenyun_5264_revive_count"], 1)

    def test_element_skill_changes_attr_and_activates_all_shenling(self):
        engine, yisa, _dead, low = self._engine()
        low.attr = "神无"
        REGISTRY[5264].activate_element_skill(engine, yisa, low)
        self.assertEqual(low.attr, "26")
        self.assertTrue(yisa.has_status("元素活化"))

    def test_hero_immunity_soul_gain_caps_at_five(self):
        engine, yisa, _dead, _low = self._engine()
        yisa.flags.add("机械神纪")
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append((team_id, delta))
        for _ in range(7):
            REGISTRY[5264].on_immune_triggered(engine, yisa, yisa)
        self.assertEqual(records, [(0, 1)] * 5)


class ShenyunAn5455Tests(unittest.TestCase):
    def _engine(self):
        an = make_unit(1, 5455, "殛魔幻主·安")
        front = make_unit(2, 9001, "敌神速", team=1, x=0, y=0, role="神速")
        back = make_unit(3, 9002, "敌神攻", team=1, x=1, y=1, role="神攻")
        return BattleEngine([an], [front, back]), an, front, back

    def test_entry_locks_front_speed_and_immunity(self):
        engine, an, front, _back = self._engine()
        REGISTRY[5455].on_battle_enter(engine, an)
        self.assertTrue(front.has_status("强力枷锁"))
        self.assertTrue(front.is_action_locked())
        self.assertIn("免疫无法行动", an.flags)
        self.assertIn("no_reverse_counter_penalty", an.flags)

    def test_super_extra_hits_and_revive_once(self):
        engine, an, _front, _back = self._engine()
        handler = REGISTRY[5455]
        handler.on_after_cast(engine, an, True, [])
        self.assertEqual(len(engine._extra_hit_queue), 2)
        self.assertEqual(len(an.death_revives), 1)
        handler.on_after_cast(engine, an, True, [])
        self.assertEqual(len(an.death_revives), 1)


class ShenyunXixi6009Tests(unittest.TestCase):
    def _engine(self):
        xixi = make_unit(1, 6009, "甜心派对·茜茜", attr="神火", vigour=50, vigour_max=150)
        longyan = make_unit(2, 6567, "炽狱狂神·龙炎", x=1, y=0, vigour=20)
        enemy = make_unit(3, 9001, "敌", team=1, dodge_rate=0.5, block_rate=0.5)
        return BattleEngine([xixi, longyan], [enemy]), xixi, longyan, enemy

    def test_partner_entry_gives_vigour_and_revive(self):
        engine, xixi, longyan, _ = self._engine()
        REGISTRY[6009].on_battle_enter(engine, xixi)
        self.assertEqual(xixi.vigour, 150)
        self.assertEqual(longyan.vigour, 100)
        self.assertEqual(len(xixi.death_revives), 1)
        self.assertEqual(len(longyan.death_revives), 1)

    def test_super_stuns_high_vigour_and_temporarily_boosts_accuracy(self):
        engine, xixi, _longyan, enemy = self._engine()
        handler = REGISTRY[6009]
        xixi.skill_budgets["_cast_vigour_used"] = 200
        handler.on_before_cast(engine, xixi, True, [enemy])
        self.assertTrue(enemy.has_status("眩晕"))
        self.assertTrue(enemy.has_status("强力枷锁"))
        self.assertEqual(enemy.dodge_rate, 0.0)
        self.assertEqual(enemy.block_rate, 0.0)
        self.assertGreater(xixi.hit_rate, 0.0)
        handler.on_after_cast(engine, xixi, True, [])
        self.assertEqual(enemy.dodge_rate, 0.0)


class ShenyunVictoria6264Tests(unittest.TestCase):
    def _engine(self):
        victoria = make_unit(1, 6264, "凛霜舞锋·维多利亚", x=0, y=0, vigour=20)
        target = make_unit(2, 9001, "前排敌", team=1, x=0, y=0, vigour=200)
        behind = make_unit(3, 9002, "身后敌", team=1, x=1, y=0, vigour=200)
        last = make_unit(4, 9003, "同排最后", team=1, x=2, y=0, vigour=200)
        dishi = make_unit(5, 6658, "星冕圣王·帝释天", x=1, y=1)
        return BattleEngine([victoria, dishi], [target, behind, last]), victoria, target, behind, last

    def test_entry_revive_and_partner_combo_reserve(self):
        engine, victoria, _target, _behind, _last = self._engine()
        REGISTRY[6264].on_battle_enter(engine, victoria)
        self.assertEqual(len(victoria.death_revives), 1)
        self.assertEqual(victoria.combo_reserve, 1)
        self.assertEqual(engine.sides[0].units[1].combo_reserve, 1)

    def test_super_attacks_behind_then_absorbs_and_transforms(self):
        engine, victoria, target, behind, last = self._engine()
        handler = REGISTRY[6264]
        self.assertEqual(handler.select_targets(
            engine, victoria, True, handler.get_skill_spec(engine, victoria, True),
            engine.sides[1],
        )[0].uid, behind.uid)
        victoria.skill_budgets["shenyun_6264_target_uid"] = behind.uid
        handler.on_after_cast(engine, victoria, True, [])
        self.assertEqual(behind.vigour, 50)
        self.assertEqual(victoria.race_id, last.race_id)


if __name__ == "__main__":
    unittest.main()
