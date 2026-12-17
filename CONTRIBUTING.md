# 一起维护

新建独立分支，尽量让一个 PR 解决一个能复现的问题。公开 Issue 只放最小化的虚构例子，勿上传私人导出。

1. 说明触发条件、期望和实际表现。如果只有截图，标明哪些只是推测。
2. 涉及接话、记忆或权限时，增加一组成功例和反例。核对旧局能否按原协议回放。新增版本时检查 `tabletop/agent/runtime.py` 的 `writer_settings` 和 `tabletop/store.py` 的版本开关，保持已验证的新局行为。
3. 运行 `python -m unittest discover -s tests -t . -q`、`python -m study.course`。变更网页时，再在浏览器走一次新局和一次恢复。
4. 同步 [CHANGELOG.md](CHANGELOG.md)、[网页版本记录](tabletop/releases.py) 与相关设计文档。填真实的日期、前版、维护者账号、证据和局限。
5. 逐文件暂存，执行 `git diff --cached --stat`、`git diff --cached --check` 和 `python tools/check_public.py`。复核没有凭据、私有材料、原局或未经授权的图片后再推送。

发布用单独的公开版本标签，不把课堂私库的历史合并进来。
