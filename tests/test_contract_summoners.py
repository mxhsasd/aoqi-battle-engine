import os
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.config import data_path
from engine.data_loader import load_battle_from_replay
from engine.models import Unit
from engine.replay_compare import compare_bundle
from engine.runner import BattleEngine
from engine.skills.core_pets import OrderLongzunHandler
from engine.skills.bwiki_auto import own_contract_units
from engine.skills.registry import SkillHandler, SkillSpec, get_handler_for_unit


def unit(uid, team, race_id=9000, name='U', x=0, y=0, **kw):
    return Unit(uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr='25',
                hp=1e7, hp_max=1e7, **kw)


class TestOwnContracts(unittest.TestCase):
    def test_only_listed_contracts_count(self):
        qi = unit(1, 0, 7495, '[灵初]辰光星钥·启')
        xi = unit(2, 0, 7410, '[灵初]圣翎启世·夕', is_contract=True)
        other = unit(3, 0, 6567, '[灵初]炽狱狂神·龙炎', is_contract=True)
        e = BattleEngine([qi, xi, other], [unit(9, 1)])
        self.assertEqual([c.uid for c in own_contract_units(e, qi)], [2])
        # 不在召唤数据中的召唤者：退回为己阵全部契约精灵
        self.assertEqual([c.uid for c in own_contract_units(e, unit(4, 0, name='未知'))], [2, 3])


class TestQiPreempt(unittest.TestCase):
    def test_own_contract_gets_preempt(self):
        qi = unit(1, 0, 7495, '[灵初]辰光星钥·启')
        xi = unit(2, 0, 7410, '[灵初]圣翎启世·夕', is_contract=True)
        other = unit(3, 0, 6567, '[灵初]炽狱狂神·龙炎', is_contract=True)
        e = BattleEngine([qi, xi, other], [unit(9, 1)])
        get_handler_for_unit(7495, qi.name).on_battle_enter(e, qi)
        self.assertTrue(xi.has_status('抢占先机'))
        self.assertFalse(other.has_status('抢占先机'))


class TestCanjinRoundCombo(unittest.TestCase):
    def _run(self, with_contract):
        cj = unit(1, 0, 7213, '[灵初]煌耀璨金·龙尊')
        team = [cj]
        if with_contract:
            team.append(unit(2, 0, 7225, '[灵初]渊夜无终·超神', is_contract=True))
        e = BattleEngine(team, [unit(9, 1)])
        h = get_handler_for_unit(7213, cj.name)
        got = []
        for br in (1, 2, 3, 4):
            h.on_big_round_start(e, cj, br)
            got.append(cj.skill_budgets.pop('round_start_combo_pending', 0))
        return got

    def test_first_three_big_rounds_with_contract(self):
        self.assertEqual(self._run(True), [1, 1, 1, 0])
        self.assertEqual(self._run(False), [0, 0, 0, 0])


class TestContractReplayFirstActors(unittest.TestCase):
    def _result(self, name):
        path = Path(data_path('compare_dir', 'data/compare')) / name
        if not path.exists():
            self.skipTest('本机缺少战报')
        return compare_bundle(load_battle_from_replay(str(path), 0), 42)

    def test_qi_contract_acts_first(self):
        for name in ('战斗回放20.json', '战斗回放13.json'):
            r = self._result(name)
            self.assertEqual(r['engine_trace'][0]['actor'], r['official_trace'][0]['actor'], name)

    def test_canjin_combo_before_order_assist(self):
        r = self._result('战斗回放21.json')
        off, eng = r['official_trace'], r['engine_trace']
        self.assertEqual([a['actor'] for a in eng[:3]], [a['actor'] for a in off[:3]])

    def test_order_assist_runs_after_teammates_after_cast_effects(self):
        events = []

        class TeammateHandler(SkillHandler):
            def get_skill_spec(self, engine, actor, is_super):
                return SkillSpec(mult_pct=200.0)

            def on_after_cast(self, engine, actor, is_super, results):
                events.append("teammate_after_cast")

        class ObservedOrderHandler(OrderLongzunHandler):
            def on_ally_after_cast(self, engine, spirit, actor, is_super, results):
                if actor.uid == 1 and is_super:
                    events.append("order_assist")
                super().on_ally_after_cast(engine, spirit, actor, is_super, results)

        teammate = unit(1, 0, 9991, "队友", atk=100_000, vigour=130,
                        crit_rate=0.0, block_rate=0.0)
        body = unit(2, 0, 7355, "[灵初]恒规秩序·龙尊", atk=100_000, vigour=130,
                    crit_rate=0.0, block_rate=0.0)
        body.skill_budgets["order_soul"] = 1
        spirit = unit(3, 0, 7356, "异灵", atk=100_000, vigour=100,
                      crit_rate=0.0, block_rate=0.0)
        enemy = unit(9, 1, crit_rate=0.0, block_rate=0.0)
        engine = BattleEngine([teammate, body, spirit], [enemy], rng=random.Random(42))
        order_handler = ObservedOrderHandler()
        teammate_handler = TeammateHandler()

        def handler_for(race_id, name=""):
            if race_id == 9991:
                return teammate_handler
            if race_id == 7356:
                return order_handler
            return SkillHandler()

        with patch("engine.runner.get_handler_for_unit", side_effect=handler_for):
            engine._run_full_turn(0, teammate)

        self.assertEqual(events, ["teammate_after_cast", "order_assist"])
        self.assertEqual([step.actor_uid for step in engine.log.steps], [1, 3])


if __name__ == '__main__':
    unittest.main()
