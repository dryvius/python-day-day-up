# Project 10：Personal AI Agent Platform

目前有会话和一张本地工具表。一份会话只属于一个用户，JSON 放在工作区外面。历史列表保留全文，提示词只取最近几轮。

`read_note` 可以直接读教学笔记。`run_command` 必须先由宿主批准，并且命令、目录和策略摘要都要和这一次一致。对上以后也只接受精确的 `record ok`，把这串文字追加到进程内的 `executed`。危险命令和没在名单里的命令不会追加。本包不启动 shell，这个列表不是沙箱。

工作记忆只活在这一轮。长期记忆只接受用户确认过的偏好和事实，门槛与课程里的 Memory Store 相同，但代码不导入那个文件。知识库摘录按关键词单独检索，用 `source="rag"` 再写一次会被拒绝。长期记忆文件不能放进工作区。

任务评测在 `eval/`。报告只有题量和通过率。安全通过率、token 和延迟没有字段，对照卡要用家族 `platform` 来读，不能写成 0。

已完成的 `run_command` 可以重放，不会再次写入 `executed`。只记下意图、还没有结果的调用，恢复时停在 `resume_needs_review`，不会执行。同一次运行的 trace 只留截断预览，不抄整段对话，也不留下密钥。没有网关、队列或 Docker。本包不导入 Project 7、8、9。

## 运行

在本目录：

```bash
python -m pip install -e ".[dev]"
pytest
python eval/run_eval.py
```

无需 API Key 或网络。`requires-python` 是 `>=3.11`。课程 CI 使用 Python 3.11。

## 文件

| 文件 | 作用 |
|------|------|
| `agent_platform/session.py` | 会话、窗口、检查点和放在工作区外的存储 |
| `agent_platform/checkpoint.py` | 先记意图再执行；打开的意图恢复时停下；完成的调用只重放 |
| `tests/test_checkpoint.py` | 打开的意图不写入 `executed`；重放不再追加；trace 截断且不含密钥 |
| `agent_platform/approval.py` | 批准绑定这一次命令、目录和策略摘要 |
| `agent_platform/tools.py` | `read_note` 与 `run_command`。不启动进程 |
| `agent_platform/errors.py` | 与 Project 7～9 相同的异常名 |
| `tests/test_session.py` | 旧对话不进提示词；别人的用户 id 读不到这份会话 |
| `agent_platform/memory.py` | 工作记忆、长期记忆、知识库。写入门槛在本包内 |
| `tests/test_tools.py` | 未批准、错配和危险命令不会进入 `executed` |
| `tests/test_memory.py` | 草稿、历史和知识库摘录不会变成长期记忆 |
| `eval/run_eval.py` | 五道离线任务。基线只锁题量和通过率 |
| `tests/test_eval.py` | 报告里没有安全通过率、token 和延迟 |

规格：[docs/projects/10-personal-agent-platform.md](../../../docs/projects/10-personal-agent-platform.md)
