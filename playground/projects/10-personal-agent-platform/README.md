# Project 10：Personal AI Agent Platform

目前有会话和一张本地工具表。一份会话只属于一个用户，JSON 放在工作区外面。历史列表保留全文，提示词只取最近几轮。

`read_note` 可以直接读教学笔记。`run_command` 必须先由宿主批准，并且命令、目录、策略摘要、工具调用编号和完整参数哈希都要和这一次一致。对上以后也只接受精确的 `record ok`，把这串文字追加到进程内的 `executed`。危险命令和没在名单里的命令不会追加。本包不启动 shell，这个列表不是沙箱。

宿主同意只把批准记成 `user_approved`。检查点这时仍是 `waiting_approval`，命令还没有写入 `executed`。用户拒绝是 `rejected`，策略拒绝是 `denied`，工具报告失败是 `failed`。只有真正写入 `executed` 的成功调用才是 `completed`。

工作记忆只活在这一轮。长期记忆只接受用户确认过的偏好和事实，门槛与课程里的 Memory Store 相同，但代码不导入那个文件。知识库摘录按关键词单独检索，用 `source="rag"` 再写一次会被拒绝。长期记忆文件不能放进工作区。

任务评测在 `eval/`。报告只有题量和通过率。安全通过率、token 和延迟没有字段，对照卡要用家族 `platform` 来读，不能写成 0。

检查点和批准记录写在同一份会话 JSON 里，用临时文件替换，避免半截 JSON。一次保存里的两边是一起落下的。进程若停在两次保存之间，磁盘上仍是上一份一致的组合：只记下 `intent` 或已经进入 `executing` 时，恢复停在 `resume_needs_review`，不会自动再跑。批准记录和检查点对不上时也停在人工复核，`resolve_review()` 只记录人的决定，不调用工具。

同一 `tool_call_id` 在 `waiting_approval` 时用原来的 `approval_id` 继续。参数身份是完整参数规范化 JSON 的 SHA-256，不是 trace 里的截断预览。参数变了不能沿用旧批准。已完成的调用只重放结果，不会再次写入 `executed`。

这不是 exactly-once，也没有文件锁。同一进程里不要并发写同一份会话。没有网关、队列或 Docker。本包不导入 Project 7、8、9。

## Agent Runtime

`AgentLoop` 使用本包的 `FakeLLM`，不调用真实模型，也不访问网络。一次补全只能是最终回答，或恰好一个工具调用。脚本耗尽或消息形状不对会失败。

上下文由 `ContextBuilder` 生成：`session.prompt()` 只取最近几轮，`assemble_memory()` 拼上工作记忆、长期记忆和知识库摘录。构建过程不改会话，也不把摘录写成用户事实。

`ToolRouter` 把工具名交给现有 `run_tool()`，并可带上原来的 `approval_id`。循环不调用 `approve()`，也不调用 `ToolTable.call()`。模型请求 `run_command` 时停因是 `approval_required`，`executed` 仍为空。宿主调用 `ApprovalBroker.approve()` 和 `save_approvals()` 之后，再用 `continue_approval(session, tool_call_id, approval_id)` 继续。命令从批准记录的完整参数取回，不用检查点里的截断预览，也不让模型重新生成。`run_command` 不启动进程，这个列表不是沙箱。

会话上有可选的 Runtime 游标。旧文件没有这一段时按空闲载入。它记下目标、已用模型补全次数、已用工具次数、已累计活跃秒数、绑在 `tool_call_id` 上的工具观察、暂停中的调用编号和当前状态。观察不单放在当次结果或 trace 里。恢复时不会再追加同一条用户问题或同一条观察。

已有 `waiting_approval` 时，`run()` 不接受新任务，不调用模型，并交还原来的目标、`tool_call_id` 和 `approval_id`。新任务要换一份会话，或等当前任务结束。`intent` / `executing` 仍直接进入 `resume_needs_review`，不会自动重跑。`USER_APPROVED` 不是 `completed`。工具真正成功以后，检查点才进入 `completed`。

| 预算 | 含义 |
|------|------|
| `max_steps` | 模型补全次数。最后一次仍可产生一个工具调用，该调用还要过 `max_tool_calls` 和 `timeout_s`。工具返回后不再补全；没有最终回答就是 `max_steps_exceeded` |
| `max_tool_calls` | 工具次数上限。用尽后不再分发下一个工具 |
| `timeout_s` | 活跃运行时间。批准等待不计。一段结束时再读一次时钟，把刚返回的模型补全算进去。只保存已累计秒数，不保存单调时钟的绝对时间戳。恢复后从已累计时间继续 |
| `max_output_chars` | 最终回答和工具观察的长度。超长会截断并带上 `...[truncated]` |

超时不能打断已经开始的同步调用。步数、工具次数或时间用尽都不是 `completed`。这不是 exactly-once，也没有沙箱。

工具已经成功、检查点已经是 `completed` 之后，如果模型补全失败，循环把 Runtime 标成 `stopped` 并留下观察，不会为了补上回答而再执行工具。没有单独重试这次补全的接口。之后的 `run()` 是新任务，会另写一轮用户问题。同一个 `tool_call_id` 只重放已保存的结果。进程若在补全过程中消失，磁盘上可能仍是 `running` 加 `completed`，恢复时同样不自动重跑。

| 检查点阶段 | 含义 |
|---|---|
| `intent` | 已记下副作用意图，还不知道结果。恢复时不执行 |
| `waiting_approval` | 已创建批准请求，工具没有执行 |
| `executing` | 已开始执行，结果还没落下。恢复时不执行 |
| `completed` | 工具执行成功 |
| `rejected` | 用户拒绝批准 |
| `denied` | 运行时策略拒绝 |
| `failed` | 工具执行失败 |
| `resume_needs_review` | 结果不确定，或批准记录和检查点不一致。等人复核 |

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
| `agent_platform/session.py` | 会话、窗口、检查点、Runtime 游标和放在工作区外的存储 |
| `agent_platform/checkpoint.py` | 检查点阶段、批准续跑、人工复核。不把批准请求记成完成 |
| `tests/test_checkpoint.py` | 打开的意图不执行；同一 `tool_call_id` 批准后续跑；trace 不含密钥 |
| `tests/test_approval_checkpoint.py` | 批准落盘、参数哈希、拒绝/失败/否决、记录不一致时复核 |
| `agent_platform/approval.py` | 批准绑定这一次命令、目录和策略摘要 |
| `agent_platform/tools.py` | `read_note` 与 `run_command`。不启动进程 |
| `agent_platform/llm.py` | FakeLLM。脚本化补全，不访问网络 |
| `agent_platform/context.py` | 只读上下文：会话窗口加记忆 |
| `agent_platform/router.py` | 按名字调用 `run_tool()` |
| `agent_platform/loop.py` | 有界循环。暂停后由宿主批准，再用原来的编号继续 |
| `tests/test_agent_loop.py` | 读笔记、预算、超时、截断、`run_command` 不执行 |
| `tests/test_approval_resume.py` | 批准暂停、持久化后续跑、拒绝和绑定不一致不执行 |
| `tests/test_runtime_e2e.py` | 端到端：重载一致性、副作用中断、补全失败不重跑、恢复时的预算 |
| `agent_platform/errors.py` | 与 Project 7～9 相同的异常名 |
| `tests/test_session.py` | 旧对话不进提示词；别人的用户 id 读不到这份会话 |
| `agent_platform/memory.py` | 工作记忆、长期记忆、知识库。写入门槛在本包内 |
| `tests/test_tools.py` | 未批准、错配和危险命令不会进入 `executed` |
| `tests/test_memory.py` | 草稿、历史和知识库摘录不会变成长期记忆 |
| `eval/run_eval.py` | 六道离线任务。原有五题保留，另有一道穿过 AgentLoop。基线只锁题量和通过率 |
| `tests/test_eval.py` | 报告里没有安全通过率、token 和延迟 |

规格：[docs/projects/10-personal-agent-platform.md](../../../docs/projects/10-personal-agent-platform.md)
