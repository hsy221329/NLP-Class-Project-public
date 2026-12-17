# 剧本杀 Agent

**一个人也能开一桌推理游戏。** 你扮演一名玩家，其他席位分别读本、对话、保留自己的判断并独立交卷。结案后，点一句让你意外的发言，就能核对当时的原文、实际发给模型的内容、听众和后续修正。

[版本沿革](CHANGELOG.md) · [架构与设计](docs/architecture.md) · [评估与局限](docs/evaluation.md) · [编写剧本](docs/cases.md) · [共同维护](CONTRIBUTING.md)

## 先跑一局

在装有 Python 3.11 或 3.12 的电脑上，下载并解压本仓库，进入根目录。只需 Python 标准库。Windows 可双击「启动游戏.cmd」，macOS 可在终端运行 `sh 启动游戏.command`。也可直接运行下面的命令，macOS 和 Linux 通常将 `python` 换成 `python3`。

```bash
python -B -X utf8 play.py --open
```

默认打开 [127.0.0.1:19641](http://127.0.0.1:19641)。端口占用时可加 `--port 19642`。保留终端窗口，按 Ctrl+C 停止服务。**默认是离线演练**，同桌使用预写台词，无需密钥。想看模型根据你的问题现场推理，请选下面的真实模式。

| 原创剧本 | 玩法 | 适合观察 |
| --- | --- | --- |
| 会迟到的印章 | 3 人，约 5 分钟 | 看似冲突的时间证词能否同时成立 |
| 开幕式的第三只鸭 | 4 人，约 10–15 分钟 | 角色立场、私聊、误导许可与新证据 |

选本、选席、读手册。可以点名一位或多位玩家，也可以让同桌自己接话。点「回复」指定对象，选中文字引用只提供上下文。点「听他们聊」观察同桌如何推进。到下一幕后再核对新材料。交卷前不会自动揭晓答案。

## 真实模式

选一条命令。终端会隐藏输入，密钥只进本次服务进程，不写入仓库或配置。使用者须有相应服务的可用账号。

```bash
python -B -X utf8 play.py --ask-key deepseek --open
python -B -X utf8 play.py --ask-key openlux --open
```

也可在终端外预设个人环境变量 `DEEPSEEK_API_KEY` 和/或 `OPENLUX_API_KEY`，运行 `python -B -X utf8 play.py --models --open`。在大厅选模型。列表来自代码配置，能否调用取决于账号和服务端。没有可用密钥时仍可离线演练。切换启动模式或密钥前先停止旧进程。

真实模式会将当前席位可见的材料、相关对话及任务发给所选服务，产生费用。程序保留本地回执。DeepSeek 的本地估算采用代码内的费率快照和默认 30 元累计估算上限，OpenLux 独立记录用量。实际费用以服务商账单为准。请勿使用真实敏感信息。[数据边界与凭据](SECURITY.md)

## 从源码复验

```bash
python -B -X utf8 -m unittest discover -s tests -t . -q
python -B -X utf8 -m study.course
```

测试用离线代答走正式引擎。v4.4.7 新增的回归覆盖双点名、遗漏声明、格式损坏、保密与许可。另有两个可重复的定量实验，分别检查整页请求和私记更新。完整数值与负例见[评估记录](docs/evaluation.md)。

## 源码导览

| 要找什么 | 入口 |
| --- | --- |
| 启动、加载剧本、模型选择 | [play.py](play.py) · [tabletop/models.py](tabletop/models.py) |
| 游戏状态、席位可见性、Agent 决策 | [tabletop](tabletop/README.md) · [tabletop/agent](tabletop/agent) |
| 可替换的原创内容 | [examples](examples) |
| 网页交互 | [web](web) |
| 逐句回放、证据对照、评读 | [audit](audit) |
| 可重跑实验与回归 | [study](study) · [tests](tests) |
| 框架取舍、评估、扩展 | [docs](docs) |

这是 NLP 课程项目的公开源码版。对局和诊断共用 v4.4.7 的核心逻辑。组内课堂本、相关原页与勘误、组员数据、授权包和旧 Git 历史不进入公开仓库。手机原页拼接等依赖特定材料的功能保留代码，两个原创样例采用角色本玩法。
