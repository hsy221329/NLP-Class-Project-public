# 接入剧本

先复制 [examples/parcel.json](../examples/parcel.json) 到本地 `private/cases/`。修改文件名和同名小写 `id`，用 `python -B -X utf8 play.py --cases private/cases --open` 单独加载。想同时保留两个示例可用 `--add-cases private/cases`，代号不得重复。只加载可信来源的数据。

| 字段 | 用途 |
| --- | --- |
| `format`、`id`、`title`、`summary` | 格式为 3。标题、简介在入场前可见 |
| `stages` | 按顺序填写每幕名称和当幕提示。把答案放在结案资料中 |
| `roles` | 每席有公开身份、说话风格、按幕解锁的个人材料及离线演练发言 |
| `roles.*.objectives` | 个人目标需在本席对应幕的书页中有唯一逐字出处 |
| `roles.*.locks` | 可选的敏感表达规则。可指定生效幕和特许私聊对象，不能穷举语义同义词 |
| `permissions`、`boundaries` | 如允许某席故意误导，绑定规则、反向事实和完整听众名单。见 [beacon.json](../examples/beacon.json) 的罗盘席 |
| `releases`、`deck`、`pools` | 固定发放及可选搜证。全桌材料用星号，私人材料按角色发放 |
| `question`、`options`、`answer` | 独立作答题、候选项和结案还原 |

从 [cases.validate](../tabletop/cases.py) 和 [rules.validate_role](../tabletop/agent/rules.py) 了解结构约束。语义层面的例外，例如第二幕必须解释日志，需要在人物任务中写清楚并实测。结构校验只检查可核对的条件。

换本后逐席确认开局可见内容、第二幕解锁、私聊旁观者、点名顺序、拒绝与重试、独立交卷和局后回放。新稿不要覆盖保存过的原局。仅提交有权公开的原创材料。
