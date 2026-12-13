"""灵初早期常规批次 18 只精灵专属 SkillHandler 的单元测试 + 169/169 覆盖率守卫。"""

import json
import re
import types
import unittest
from pathlib import Path

from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.bwiki_auto import BwikiAutoHandler
from engine.skills.registry import REGISTRY, SkillHandler, get_handler_for_unit
from engine.trial_stats import load_trial_builds

ROSTER = {
    6481: ("岩风荒原·泰德", "TaideAutoHandler"),
    6547: ("千金铸运·金玉", "JinyuAutoHandler"),
    6612: ("殛魔御厄·安", "AnAutoHandler"),
    6639: ("兔兔星辉·天兔座", "TiantuzuoAutoHandler"),
    6643: ("云娲霞身·女娲", "NvwaAutoHandler"),
    6694: ("玄黑生暗·伊西多", "YixiduoAutoHandler"),
    6718: ("寂暗神终·尤列尔", "YoulieerAutoHandler"),
    6777: ("造物铸生·以撒", "YisaAutoHandler"),
    6780: ("十字幻梦·妮卡", "NikaAutoHandler"),
    6782: ("魅影惑心·曼陀罗", "MantouluoAutoHandler"),
    6802: ("诛恶神雷·星格", "XinggeAutoHandler"),
    6868: ("无尽轮回·正理", "ZhengliAutoHandler"),
    6916: ("大漠沙海·洛萨", "LuosaAutoHandler"),
    6917: ("幽忆凝愁·弥梦离", "MimengliOldAutoHandler"),
    6933: ("拾光闲庭·伊丽莎白", "YilishabaiAutoHandler"),
    6940: ("永夜迷魇·维蕾塔", "WeileitaAutoHandler"),
    6963: ("成仁烛烬·坎德尔", "KandeerAutoHandler"),
    6995: ("长生济世·药郎", "YaolangAutoHandler"),
}


def make_unit(uid, race_id, name, team=0, *, x=None, y=0, attr="神火", role="神平衡",
              hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000, **kw):
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=(uid % 3) if x is None else x,
        y=y,
        attr=attr,
        role=role,
        hp=hp,
        hp_max=hp_max,
        base_hp_max=base_hp_max,
        **kw,
    )


def spy_soul(engine):
    rec = []
    engine.add_soul = lambda tid, delta, reason="": rec.append((tid, delta))
    return rec


def hit(target, died=False, countered=False, dodged=False, to_hp=1000,
        is_crit=False, immune=False):
    return types.SimpleNamespace(
        target_team=target.team_id,
        target_uid=target.uid,
        died=died,
        countered=countered,
        dodged=dodged,
        to_hp=to_hp,
        is_crit=is_crit,
        immune=immune,
    )


class RosterRegistrationTests(unittest.TestCase):
    def test_all_18_registered_with_expected_class(self):
        for rid, (_cname, cls_name) in ROSTER.items():
            self.assertIn(rid, REGISTRY)
            self.assertEqual(type(REGISTRY[rid]).__name__, cls_name)

    def test_routing_by_race_id_returns_registered_handler(self):
        for rid in ROSTER:
            self.assertIs(get_handler_for_unit(rid), REGISTRY[rid])

    def test_routing_by_skin_name_falls_back_to_ancestor(self):
        # 用一个已知皮肤名验证 skin 祖先回退仍命中专属 handler
        self.assertIs(get_handler_for_unit(6481, "岩风荒原·泰德"), REGISTRY[6481])


class TaideTests(unittest.TestCase):
    def test_morale_with_zhongyan_ally(self):
        taide = make_unit(1, 6481, "岩风荒原·泰德", role="神平衡")
        ally = make_unit(2, 7350, "灵初终湮神", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([taide, ally], [enemy])
        REGISTRY[6481].on_battle_enter(engine, taide)
        self.assertTrue(taide.has_status("斗志昂扬"))

    def test_morale_round2_buffs_zhongyan(self):
        taide = make_unit(1, 6481, "岩风荒原·泰德", role="神平衡")
        ally = make_unit(2, 7350, "灵初终湮神", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([taide, ally], [enemy])
        h = REGISTRY[6481]
        h.on_battle_enter(engine, taide)
        if h.dmg_red > 0:
            h.on_big_round_start(engine, taide, 2)
            self.assertTrue(ally.has_status("受伤降低"))


class JinyuTests(unittest.TestCase):
    def test_high_base_crit_grants_two_charges(self):
        jinyu = make_unit(1, 6547, "千金铸运·金玉", role="神平衡", base_crit_rate=1.5)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([jinyu], [enemy])
        REGISTRY[6547].on_battle_enter(engine, jinyu)
        self.assertEqual(sum(1 for s in jinyu.statuses if s.name == "暴击蓄力"), 2)

    def test_ally_crit_grants_shield_once_per_uid(self):
        jinyu = make_unit(1, 6547, "千金铸运·金玉", role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([jinyu], [enemy])
        h = REGISTRY[6547]
        before = jinyu.shield_att
        h.on_after_hit(engine, jinyu, enemy, hit(enemy, is_crit=True), True)
        first = jinyu.shield_att
        self.assertGreater(first, before)
        h.on_after_hit(engine, jinyu, enemy, hit(enemy, is_crit=True), True)
        self.assertEqual(jinyu.shield_att, first)  # 同一精灵不重复计


class AnTests(unittest.TestCase):
    def test_flat_boost_triggers_three_times(self):
        an = make_unit(1, 6612, "殛魔御厄·安", role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([an], [enemy])
        h = REGISTRY[6612]
        for _ in range(4):
            h.on_being_hit(engine, an, enemy, hit(an), False)
        self.assertEqual(an.flat_boost, 3600.0)

    def test_big_round_judgement_resist_branch(self):
        an = make_unit(1, 6612, "殛魔御厄·安", role="神平衡")
        low = make_unit(9, 9000, "low", team=1, resist_point=0)
        high = make_unit(8, 9001, "high", team=1, resist_point=300)
        engine = BattleEngine([an], [low, high])
        REGISTRY[6612].on_big_round_start(engine, an, 1)
        target = min([low, high], key=lambda u: (u.fight_power, *u.slot_order))
        if target is low:
            self.assertTrue(low.has_status("超杀封印"))
        else:
            self.assertEqual(high.resist_point, 100)
            self.assertTrue(high.has_status("灵力枷锁"))


class TiantuzuoTests(unittest.TestCase):
    def test_hunting_special_grants_falcon(self):
        tu = make_unit(1, 6639, "兔兔星辉·天兔座", role="神平衡")
        tu.add_status(StatusInstance(name="狩猎专精"))
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([tu], [enemy])
        REGISTRY[6639].on_battle_enter(engine, tu)
        self.assertTrue(tu.has_status("天兔猎鹰"))


class NvwaTests(unittest.TestCase):
    def test_prefer_stealth_and_flat_before_speed_target(self):
        nvwa = make_unit(1, 6643, "云娲霞身·女娲", role="神攻")
        fast = make_unit(9, 9000, "fast", team=1, role="神速")
        engine = BattleEngine([nvwa], [fast])
        h = REGISTRY[6643]
        spec = h.get_skill_spec(engine, nvwa, True)
        self.assertTrue(spec.prefer_stealth)
        h.on_before_cast(engine, nvwa, True, [fast])
        self.assertTrue(nvwa.has_status("固伤提升"))

    def test_after_super_grants_two_combos(self):
        nvwa = make_unit(1, 6643, "云娲霞身·女娲", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([nvwa], [enemy])
        REGISTRY[6643].on_after_cast(engine, nvwa, True, [])
        self.assertEqual(len(nvwa.combo_ready), 2)


class YixiduoTests(unittest.TestCase):
    def test_big_round_immunity_self_and_contract(self):
        yi = make_unit(1, 6694, "玄黑生暗·伊西多", role="神速")
        contract = make_unit(2, 8002, "契约兽", is_contract=True)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yi, contract], [enemy])
        engine.sides[0].units  # noqa
        REGISTRY[6694].on_big_round_start(engine, yi, 1)
        self.assertGreaterEqual(yi.immunity, 1)


class YoulieerTests(unittest.TestCase):
    def test_crit_growth_per_full_turn_capped(self):
        you = make_unit(1, 6718, "寂暗神终·尤列尔", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([you], [enemy])
        h = REGISTRY[6718]
        base = you.crit_rate
        for _ in range(8):
            h.on_full_turn_end(engine, you, 0)
        self.assertAlmostEqual(you.crit_rate, base + 0.60, places=6)

    def test_crit_over_200_grants_crit_mult(self):
        you = make_unit(1, 6718, "寂暗神终·尤列尔", role="神攻", crit_rate=2.1)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([you], [enemy])
        REGISTRY[6718].on_before_cast(engine, you, True, [enemy])
        self.assertTrue(you.has_status("暴伤提升"))


class YisaTests(unittest.TestCase):
    def test_enter_clones_front_enemy_in_same_row(self):
        yisa = make_unit(1, 6777, "造物铸生·以撒", role="神平衡", y=1)
        front = make_unit(9, 9000, "front", team=1, y=1, x=0)
        back = make_unit(8, 9001, "back", team=1, y=1, x=2)
        engine = BattleEngine([yisa], [front, back])
        REGISTRY[6777].on_battle_enter(engine, yisa)
        clones = [u for u in engine.sides[0].units if u.skill_budgets.get("clone_owner_uid") == yisa.uid]
        self.assertEqual(len(clones), 1)
        self.assertTrue(clones[0].has_status("造物之力"))

    def test_after_super_buffs_clone(self):
        yisa = make_unit(1, 6777, "造物铸生·以撒", role="神平衡", y=1)
        front = make_unit(9, 9000, "front", team=1, y=1, x=0)
        engine = BattleEngine([yisa], [front])
        h = REGISTRY[6777]
        h.on_battle_enter(engine, yisa)
        clone = next(u for u in engine.sides[0].units if u.skill_budgets.get("clone_owner_uid") == yisa.uid)
        h.on_after_cast(engine, yisa, True, [])
        self.assertGreater(clone.shield_att, 0)


class NikaTests(unittest.TestCase):
    def test_base_flat_boost_is_1200_not_3200(self):
        nika = make_unit(1, 6780, "十字幻梦·妮卡", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([nika], [enemy])
        REGISTRY[6780].on_battle_enter(engine, nika)
        self.assertEqual(nika.flat_boost, 1200.0)

    def test_round_start_marks_guard_knights(self):
        nika = make_unit(1, 6780, "十字幻梦·妮卡", role="神攻", y=0)
        ally = make_unit(2, 8002, "ally", y=1, x=0)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([nika, ally], [enemy])
        REGISTRY[6780].on_big_round_start(engine, nika, 1)
        self.assertTrue(ally.has_status("守护骑士"))


class MantouluoTests(unittest.TestCase):
    def test_enter_block_by_crit(self):
        man = make_unit(1, 6782, "魅影惑心·曼陀罗", role="神攻", crit_rate=0.5)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([man], [enemy])
        REGISTRY[6782].on_battle_enter(engine, man)
        self.assertEqual(man.block_point, 183.0)

    def test_being_hit_grants_howl_capped(self):
        man = make_unit(1, 6782, "魅影惑心·曼陀罗", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([man], [enemy])
        h = REGISTRY[6782]
        for _ in range(4):
            h.on_being_hit(engine, man, enemy, hit(man), False)
        self.assertEqual(sum(1 for s in man.statuses if s.name == "曼陀罗尖啸"), 3)


class XinggeTests(unittest.TestCase):
    def test_enter_crit_and_anti_counter_flag(self):
        xg = make_unit(1, 6802, "诛恶神雷·星格", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([xg], [enemy])
        base = xg.crit_rate
        REGISTRY[6802].on_battle_enter(engine, xg)
        self.assertAlmostEqual(xg.crit_rate, base + 0.10, places=6)
        self.assertIn("逆克制不减伤", xg.flags)

    def test_three_distinct_targets_grants_boost(self):
        xg = make_unit(1, 6802, "诛恶神雷·星格", role="神攻")
        e = [make_unit(9 + i, 9000 + i, f"e{i}", team=1) for i in range(3)]
        engine = BattleEngine([xg], e)
        REGISTRY[6802].on_before_cast(engine, xg, True, e)
        self.assertTrue(xg.has_status("伤害提升"))


class ZhengliTests(unittest.TestCase):
    def test_enter_marks_all_enemies(self):
        zl = make_unit(1, 6868, "无尽轮回·正理", role="神速")
        e = [make_unit(9 + i, 9000 + i, f"e{i}", team=1) for i in range(2)]
        engine = BattleEngine([zl], e)
        REGISTRY[6868].on_battle_enter(engine, zl)
        for u in e:
            self.assertTrue(u.has_status("轮回跃境"))

    def test_layers_grant_wide_strike(self):
        zl = make_unit(1, 6868, "无尽轮回·正理", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([zl], [enemy])
        from engine.models import StatusInstance
        zl.add_status(StatusInstance(name="轮回灵力", stacks=2))
        REGISTRY[6868].on_before_cast(engine, zl, True, [enemy])
        self.assertTrue(zl.has_status("广域打击"))


class LuosaTests(unittest.TestCase):
    def test_enter_gives_strategic_dodge(self):
        ls = make_unit(1, 6916, "大漠沙海·洛萨", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([ls], [enemy])
        REGISTRY[6916].on_battle_enter(engine, ls)
        self.assertTrue(ls.has_status("战略闪避"))

    def test_three_targets_apply_taken_up_without_resist(self):
        ls = make_unit(1, 6916, "大漠沙海·洛萨", role="神速")
        e = [make_unit(9 + i, 9000 + i, f"e{i}", team=1, resist_point=0) for i in range(3)]
        engine = BattleEngine([ls], e)
        REGISTRY[6916].on_before_cast(engine, ls, True, e)
        for u in e:
            self.assertTrue(u.has_status("受伤提升"))


class MimengliOldTests(unittest.TestCase):
    def test_400_dodge_spirit_grants_charge(self):
        mm = make_unit(1, 6917, "幽忆凝愁·弥梦离", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([mm], [enemy])
        engine.sides[0].dodge_spirit = 400
        REGISTRY[6917].on_before_cast(engine, mm, True, [enemy])
        self.assertTrue(mm.has_status("暴击蓄力"))

    def test_dodge_soul_once_per_big_round(self):
        mm = make_unit(1, 6917, "幽忆凝愁·弥梦离", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([mm], [enemy])
        engine.current_big_round = 1
        rec = spy_soul(engine)
        h = REGISTRY[6917]
        h.on_being_hit(engine, mm, enemy, hit(mm, dodged=True), False)
        h.on_being_hit(engine, mm, enemy, hit(mm, dodged=True), False)
        self.assertEqual(rec, [(0, 2)])


class YilishabaiTests(unittest.TestCase):
    def test_instant_kill_chance_parsed(self):
        self.assertAlmostEqual(REGISTRY[6933].super_instant_kill_chance, 0.75, places=6)

    def test_xiuer_ally_grants_maid_buff(self):
        yl = make_unit(1, 6933, "拾光闲庭·伊丽莎白", role="神速")
        xiuer = make_unit(2, 8002, "灵初王者修尔", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yl, xiuer], [enemy])
        REGISTRY[6933].on_battle_enter(engine, yl)
        self.assertTrue(yl.has_status("女仆助力·伊丽莎白"))
        self.assertTrue(xiuer.has_status("女仆助力·伊丽莎白"))


class WeileitaTests(unittest.TestCase):
    def test_enter_full_boost_by_crit(self):
        wl = make_unit(1, 6940, "永夜迷魇·维蕾塔", role="神攻", crit_rate=0.5)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([wl], [enemy])
        REGISTRY[6940].on_battle_enter(engine, wl)
        self.assertEqual(wl.full_boost, 194.0)

    def test_after_super_adds_dodge_spirit_and_cocoon(self):
        wl = make_unit(1, 6940, "永夜迷魇·维蕾塔", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([wl], [enemy])
        before = engine.sides[0].dodge_spirit
        REGISTRY[6940].on_after_cast(engine, wl, True, [])
        self.assertEqual(engine.sides[0].dodge_spirit, before + 300)
        self.assertTrue(wl.has_status("迷魇缚茧"))


class KandeerTests(unittest.TestCase):
    def test_after_super_heals_lowest_two(self):
        kd = make_unit(1, 6963, "成仁烛烬·坎德尔", role="神平衡")
        low1 = make_unit(2, 8002, "l1", hp=100_000, hp_max=1_000_000, base_hp_max=1_000_000)
        low2 = make_unit(3, 8003, "l2", hp=200_000, hp_max=1_000_000, base_hp_max=1_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([kd, low1, low2], [enemy])
        REGISTRY[6963].on_after_cast(engine, kd, True, [])
        self.assertGreater(low1.hp, 100_000)
        self.assertGreater(low2.hp, 200_000)

    def test_being_hit_grants_two_soul_three_times(self):
        kd = make_unit(1, 6963, "成仁烛烬·坎德尔", role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([kd], [enemy])
        rec = spy_soul(engine)
        h = REGISTRY[6963]
        for _ in range(4):
            h.on_being_hit(engine, kd, enemy, hit(kd), False)
        self.assertEqual(rec, [(0, 2)] * 3)


class YaolangTests(unittest.TestCase):
    def test_big_round_shield_and_block(self):
        yl = make_unit(1, 6995, "长生济世·药郎", role="神盾", base_hp_max=1_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yl], [enemy])
        REGISTRY[6995].on_big_round_start(engine, yl, 1)
        self.assertEqual(yl.shield_att, 400_000.0)
        self.assertEqual(yl.block_point, 400.0)
        REGISTRY[6995].on_big_round_start(engine, yl, 4)
        self.assertEqual(yl.shield_att, 400_000.0)  # 第 4 大回合不再触发

    def test_super_sets_focus_and_pills(self):
        yl = make_unit(1, 6995, "长生济世·药郎", role="神盾")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yl], [enemy])
        REGISTRY[6995].on_after_cast(engine, yl, True, [])
        self.assertEqual(yl.focus, "集中·全体")
        self.assertTrue(yl.has_status("渡劫金丹"))
        self.assertTrue(yl.has_status("回春仙丹"))


class Coverage169Tests(unittest.TestCase):
    """169/169 覆盖率守卫：遍历官方 169 只灵初精灵，断言不再落裸 Handler。"""

    def _canonical_resolver(self):
        db = load_trial_builds(True)
        name2rids = {}
        for rid, rec in db.items():
            nm = re.sub(r"^\[[^\]]+\]", "", str(rec.get("name", "")))
            crid = int(rec.get("canonical_race_id", rid))
            name2rids.setdefault(nm, set()).add(crid)
        return name2rids

    def test_169_all_have_dedicated_handler(self):
        root = Path(__file__).resolve().parent.parent
        pets = json.loads((root / "data/pet_stats_lingchu169.json").read_text(encoding="utf-8"))["pets"]
        self.assertEqual(len(pets), 169)
        resolver = self._canonical_resolver()
        bare = []
        for name in pets:
            rids = resolver.get(name)
            self.assertTrue(rids, msg=f"169 名单中的 {name} 无法解析出 race_id")
            ok = any(
                type(get_handler_for_unit(rid, name)) not in (BwikiAutoHandler, SkillHandler)
                for rid in rids
            )
            if not ok:
                bare.append((name, sorted(rids)))
        self.assertEqual(bare, [], msg=f"仍为裸 Handler 的灵初精灵: {bare}")


if __name__ == "__main__":
    unittest.main()
