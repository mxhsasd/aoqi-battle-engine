import unittest

from engine.models import EffectTier, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, attr="27", **kw):
    kw.setdefault("summoned_entered", True)
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr=attr,
        hp=hp, hp_max=kw.pop("hp_max", hp), base_hp_max=kw.pop("base_hp_max", hp),
        atk=atk, patk=atk, matk=atk, pdef=10_000.0, mdef=10_000.0,
        def_val=10_000.0, **kw,
    )


def make_engine(units, enemies):
    return BattleEngine(
        units, enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP15Tests(unittest.TestCase):
    def test_all_eight_registered(self):
        for pid in (6020, 6220, 6453, 5360, 5545, 5918, 6234, 5259):
            self.assertIn(pid, REGISTRY)

    def test_6020_speed_team_and_chaos_star(self):
        unit = make_unit(1, 6020, "无垠天幕·超神", role="神速", vigour=0, vigour_max=200)
        allies = [unit] + [
            make_unit(i + 2, 9001, f"神速友{i}", x=i + 1, y=0, role="神速")
            for i in range(2)
        ]
        engine = make_engine(allies, [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6020]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(all(u.has_status("闪避提升") for u in allies))
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets["chaosstar_pending"], 1)
        handler.on_big_round_start(engine, unit, 1)
        self.assertEqual(unit.vigour, unit.vigour_max)

    def test_6220_contract_and_star_power(self):
        unit = make_unit(1, 6220, "鲸鱼座·刻托")
        contract = make_unit(2, 9001, "契约", is_contract=True, summoned_entered=False)
        engine = make_engine([unit, contract], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6220]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.skill_budgets["whale_star_power"], 2)
        self.assertTrue(contract.summoned_entered)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(len(unit.death_revives), 1)

    def test_6453_miracle_and_double_revive(self):
        unit = make_unit(1, 6453, "奇迹灼烬·龙炎")
        ally = make_unit(2, 9001, "神运奇迹·友", x=1, y=0)
        engine = make_engine([unit, ally], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6453]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 2)
        self.assertTrue(unit.has_status("奇迹炎舞"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertIn("奇迹·炎之奇迹", ally.flags)

    def test_5360_awakening_and_instant_kill(self):
        unit = make_unit(1, 5360, "极炽狂神·龙炎")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[5360]
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit, 1)
        self.assertGreaterEqual(unit.dmg_red, 0.60)
        self.assertEqual(handler.get_skill_spec(engine, unit, True).instant_kill_flat, 999999.0)
        handler.on_big_round_start(engine, unit, 2)
        self.assertEqual(unit.skill_budgets["longyan_awaken"], 2)

    def test_5545_dream_team_and_extra_hits(self):
        unit = make_unit(1, 5545, "燃英炽勇·热血")
        allies = [unit] + [
            make_unit(i + 2, 9001, f"梦之队友{i}", x=i + 1, y=0)
            for i in range(3)
        ]
        engine = make_engine(allies, [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5545]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("梦想无限·热血"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(len(unit.death_revives), 3)

    def test_5918_full_hp_bonus_and_chenzhuo(self):
        unit = make_unit(1, 5918, "沙海怒涛·洛萨")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5918]
        handler.on_battle_enter(engine, unit)
        self.assertGreater(unit.atk, 100_000)
        self.assertGreaterEqual(unit.pierce_rate, 0.60)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets["luosa_chenzhuo_layers"], 3)

    def test_6234_attack_and_shield_forms(self):
        unit = make_unit(1, 6234, "烁金龙皇·阿瑞斯")
        ally = make_unit(2, 9001, "神攻友", x=1, y=0, role="神攻", vigour=10, vigour_max=200)
        enemy = make_unit(101, 9001, "敌", team=1, vigour=200, vigour_max=200)
        engine = make_engine([unit, ally], [enemy])
        handler = REGISTRY[6234]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets["ares_shield_form"], 1)
        self.assertEqual(handler.get_skill_spec(engine, unit, False).support_only, True)
        handler.on_big_round_start(engine, unit, 2)
        self.assertEqual(unit.skill_budgets["ares_shield_form"], 0)

    def test_5259_first_slot_and_guard(self):
        unit = make_unit(1, 5259, "统界次元·龙尊", x=0, y=0, vigour=0, vigour_max=200)
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5259]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.vigour, 100)
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(unit.skill_budgets["ciyuan_normal_guard"], 1)
        self.assertTrue(unit.taunt)


if __name__ == "__main__":
    unittest.main()
