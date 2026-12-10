import unittest

from engine.damage import HitResult
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.bwiki_auto import BwikiAutoHandler
from engine.skills.registry import get_handler_for_unit


def unit(uid, team, race_id=90000, name=None, **kwargs):
    values = dict(
        uid=uid,
        race_id=race_id,
        name=name or f"U{team}:{uid}",
        team_id=team,
        x=0,
        y=0,
        hp=10_000_000,
        hp_max=10_000_000,
        base_hp_max=10_000_000,
        atk=100_000,
        vigour=0,
        crit_rate=0,
        anti_crit_rate=10,
        hit_rate=10,
        dodge_rate=0,
        block_rate=0,
        pierce_rate=0,
    )
    values.update(kwargs)
    return Unit(**values)


class VigourDownImmunityTests(unittest.TestCase):
    def test_6861_vigour_immunity_persists_and_blocks_generic_drain(self):
        emperor = unit(2, 1, race_id=6861, name="[灵初]光照圣辉·元皇", vigour=100)
        emperor_handler = get_handler_for_unit(emperor.race_id, emperor.name)
        engine = BattleEngine([unit(1, 0)], [emperor])
        emperor_handler.on_battle_enter(engine, emperor)

        self.assertIn("免疫气势降低", emperor.flags)
        engine._clear_revive_vigour_guards([emperor])
        self.assertIn("免疫气势降低", emperor.flags)

        attacker = engine.sides[0].units[0]
        drain = BwikiAutoHandler("test drain", {})
        drain.after_attack_vigour_drop = 100
        drain.after_attack_vigour_drop_per_round = 1
        hit = HitResult(
            attacker.name, emperor.name, 100,
            target_uid=emperor.uid, target_team=emperor.team_id,
        )
        drain.on_after_cast(engine, attacker, False, [hit])
        self.assertEqual(emperor.vigour, 100)

    def test_6861_vigour_immunity_blocks_special_drain_before_resistance_cost(self):
        emperor = unit(
            2, 1, race_id=6861, name="[灵初]光照圣辉·元皇",
            vigour=100, resist_point=300,
        )
        emperor.flags.add("免疫气势降低")
        source = unit(1, 0, race_id=7356, name="[灵初]天刑王者·诺亚")
        engine = BattleEngine([source], [emperor])
        hit = HitResult(
            source.name, emperor.name, 200,
            target_uid=emperor.uid, target_team=emperor.team_id,
        )

        get_handler_for_unit(source.race_id, source.name).on_after_cast(
            engine, source, True, [hit],
        )

        self.assertEqual(emperor.vigour, 100)
        self.assertEqual(emperor.resist_point, 300)


if __name__ == "__main__":
    unittest.main()
