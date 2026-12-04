# Agent 1：16份回放盘点与 PVP 引擎基准

## 范围与分类

目标文件为奥奇传说根目录 `战斗回放.json`、`战斗回放1.json` 至 `战斗回放15.json`，共16份、191场。依原始 `or.sn` 和双方队伍结构分类：`scene="superbaihuround"` 的187场为特殊挑战；空 `scene` 的4场中，回放4、5、7双方均有玩家名且多精灵，判为普通PVP；回放6的敌方为单体Boss，判为普通PVE。不存在证据不足的其他 `scene`。完整逐场单位与步骤索引见 `work/v10_agent1_replay_index.json`。

## 普通PVP对比

对 `战斗回放4.json#0`、`战斗回放5.json#0`、`战斗回放7.json#0` 使用仓库现有 `tools/replay_diff.py` / `engine.replay_compare.compare_bundle`，默认 seed=42 与仓库默认规则 profile。3场胜负均一致（3/3），动作序列完全一致0/3；官方记录动作共56，引擎动作共75；读取/模拟 errors=0。首个差异按 `first_divergence` 的原始帧/记录位置列出：

| 文件/场次 | 官方动作 / 引擎动作 | 胜负一致 | 首差字段 | 官方步骤与证据 | 官方值 | 引擎值 |
|---|---:|---:|---|---|---:|---:|
| 战斗回放4.json#0 | 10 / 19 | 是 | `1:1465.hp_damage` | `fr[0].rl[7]` | 7,963,206 | 5604110.0 |
| 战斗回放5.json#0 | 7 / 8 | 是 | `1:466.crit` | `fr[0].rl[8]` | False | True |
| 战斗回放7.json#0 | 39 / 48 | 是 | `1:247.hp_damage` | `fr[0].rl[13]` | 5,855,855 | 0.0 |

## 分歧频率榜

仅有3场普通PVP，目前 first divergence 字段各出现1次，样本不足以声称稳定的高频机制：

1. `hp_damage`：1次（回放4#0）。
2. `crit`：1次（回放5#0）。
3. `hp_damage`：1次（回放7#0；该项按伤害对象 `1:247` 区分，与回放4目标不同）。

引擎面板覆盖提示：回放5#0 的队伍1 `raceId=5307`「[神运]绝域时空·龙尊」uid469缺少当前面板，`compare_bundle` 标记 missing_stats；该场的模拟差异不应单独归因为机制。回放4、7无缺面板。

## 逐场索引字段

`v10_agent1_replay_index.json` 为每场记录：分类、scene、winner、frame数、原始rl记录数、官方施法数、双方玩家/英雄技ID、每只精灵名称/raceId/uid/普攻技能/超杀技能/初始buff ID；并逐条保存官方施法所在 `fr[i].rl[j]`、施法ID、步骤序号、行动者、目标与目标血量/灵盾/气势/buff增删字段。PVP实际对比完整trace另见 `work/v10_agent1_pvp_compare.json`。
