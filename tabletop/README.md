# 从一条消息读代码

1. [httpd.py](httpd.py) 接收本机浏览器请求。[store.py](store.py) 核对席位凭据、存档版本和操作。
2. [game.py](game.py) 管流程，[view.py](view.py) 按角色和频道投影。不要把完整案卷交给接话模块。
3. [agent/runtime.py](agent/runtime.py) 选择下一席。[agent/dialogue.py](agent/dialogue.py) 构造请求。[agent/turn.py](agent/turn.py) 保留原稿并检查是否能发言。
4. [agent/rules.py](agent/rules.py) 限定许可。[agent/leads.py](agent/leads.py) 处理私记。[../audit/replay.py](../audit/replay.py) 用当时的前缀重放。
5. 更改材料、视图、接话或写盘时，同时检查 [tests](../tests) 和[设计约束](../docs/architecture.md)。
