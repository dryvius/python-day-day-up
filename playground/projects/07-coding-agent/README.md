# Project 7：Coding Agent Harness

离线可复现的编程代理运行时。FakeLLM 决定调用哪个工具；宿主负责工作区边界、补丁、测试、session、trace、步数上限和上下文压缩。shell 默认不执行。

## 范围

- 工作目录内的读取、允许后缀的写入、统一 diff
- `run_tests` 用当前解释器执行 pytest，参数是列表，不经过 shell
- `session_id`、`run_id`、任务快照、压缩标记。Session 文件放在工作区外面
- 路径越权、危险命令、注入文本的拒绝

## 非目标

- 不索引真实语言服务器，不调用模型 API
- 不开放通用 shell，也不执行 `rm`、管道或重定向
- 不替代 Project 5 的通用 tool-loop

## 运行

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\python eval/run_eval.py
```

无需 API Key 或网络。`.env.example` 只记录以后接真实模型时的配置面。

## 测试分层

`.[dev]` 只有 pytest。`httpx` 在可选 extra `live` 里，默认安装和 CI 都不会装它。

`pytest` 默认带 `-m "not live"`。`tests/live/` 里的可选依赖导入写在测试函数体内，并用 `pytest.importorskip`。没安装 `live` 时，收集阶段不会因为缺少 httpx 而失败。

单独查看 live 用例时使用：

```bash
pytest -o addopts= -m live
```

没有设置 `LLM_LIVE_TESTS=1` 时，这条命令不会访问真实模型。它只会在本机已安装 httpx 时用 MockTransport 检查适配器。

## 模型接口

`FakeLLM` 实现 `ModelProvider`。`complete(messages, tools)` 仍返回原来的 assistant 消息，关键词路由没有改。成功调用后，`last_meta.usage` 按大约 4 个字符记 1 个 token，并且 `estimated` 为 true。这是估算，不是供应商账单。

消息不是列表，或某一条没有 `role`，会抛出 `ConfigurationError`，路由不会执行。返回值不是带正文或工具调用的 assistant 消息时，抛出 `ProviderError`。

`OpenAICompatibleProvider` 是同步的 OpenAI 兼容客户端。密钥、地址和模型来自构造参数，或环境变量 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`。缺任何一项时抛出 `ConfigurationError`，不会发请求。超时、429 和 5xx 会有限次重试；401 不重试。接口返回的 usage 记为 `estimated=false`。没有 usage 时才退回字符估算。异常文本不包含密钥。

Agent 循环仍然默认使用 `FakeLLM`。默认测试用内存传输覆盖重试和解析，不打开网络。真实请求还要 `LLM_LIVE_TESTS=1`。

## 会话

`Session.to_dict()` / `from_dict()` 使用 `schema_version`。`SessionStore` 把文件写到工作区外面，因为工作区允许写入 `.json`。目录落在工作区里面会抛出 `StateError("state_inside_workspace")`。

不传 session 时仍会新建。同一个目标用 `CONTINUE`，保留消息和已完成步骤。目标变了就用 `UPDATE_GOAL`：更新 `state.goal`，并追加一条用户消息。`NEW_TASK` 新建另一条 Session，不覆盖旧文件。损坏的 JSON、缺字段和不认识的版本都抛出 `StateError`。

带 `store` 时，每步把 checkpoint 写进工作区外的同一份 Session 文件。已经有结果的 `tool_call_id` 会直接复用，不再执行。`shell` 和 `write_file` 在产生副作用之前先记下 intent。恢复时如果停在 `intent` 或 `executing`，就停在 `resume_needs_review`，不会自动再跑。`waiting_approval` 还没启动进程，可以用原来的 `tool_call_id` 继续。`pause()` 和 `cancel()` 在步与步之间生效。取消后的 Session 不能继续。

## Shell 审批

`CodingAgent` 持有一个长期的 `ApprovalBroker`，同一次进程里的多轮调用共用它。`shell` 会把 `approval_id` 传进 `execute_shell()`。没批准时 `stop_reason` 是 `approval_required`，并带上 `approval_id`。检查点停在 `waiting_approval`，会话是 `paused`，命令不会执行。`denied` 只表示策略已经拒绝，例如危险命令、路径越权、命令不是精确的 `pytest`，或批准绑定对不上。`resume_needs_review` 表示执行结果还不确定。这三种停因不能混用。

人调用 `broker.approve(approval_id)` 之后，用原来的 `tool_call_id` 和 `approval_id` 再调用，或调用 `continue_approval()`。执行前会重新核对命令、工作目录、策略摘要和 `tool_call_id`。对不上就 `approval_mismatch`，不再执行。拒绝、不存在的编号、已经用过的批准都不能执行。`approved_commands` 仍只表示宿主预先同意；精确的 `pytest` 还要过危险命令和白名单检查。

`approve()` 先改内存。进程可能在继续之前退出时，要先 `save_approvals(session)`。没保存就重新打开会话，记录仍是 pending，不会执行。执行前会把检查点写成 `executing` 并落盘。这时崩溃，恢复进入 `resume_needs_review`，不会自动再跑。批准记录和检查点在同一份会话文件里，用一次替换写入。这不是恰好一次，也不是跨机器锁。

## 轨迹

每条 trace 仍有 `run_id`、`session_id`、`step`、`type`、`name`、`ok`、`error_class`。同一次任务共用一个 `trace_id`，每条事件另有 `event_id`、`timestamp`、`duration_ms`、`status`，以及截断后的 `input_preview` 和 `output_preview`。

事件覆盖任务起止、模型调用、工具、审批、文件、shell、pytest、checkpoint 和恢复。模型事件带 `usage`，FakeLLM 的 `estimated` 为 true。预览最长 200 个字符，不把整段 prompt 或文件正文写进日志。

## 文件安全边界

读写会拒绝路径上的符号链接，并且只打开普通文件。单文件上限是 1 MB。没有删除工具；`refuse_delete` 会拒绝删除且不改文件。写入审计记在 trace 里，包含相对路径、字节数和是否新建，不包含全文。

POSIX 用目录文件描述符和 `O_NOFOLLOW` 打开最后一段路径。Windows 没有这两项，只能在打开前做 `lstat`，打开后再核对文件类型。一次 `resolve()` 不能当作之后所有操作都安全。这些检查缩小竞态窗口，不能对抗本机上同时改目录的攻击者。

## 测试执行边界

`run_tests` 会在工作区里启动一次真实的 pytest。这是受控的本地进程执行器，不是安全沙箱。它适用于可信教学代码，不适合直接执行不可信用户代码。

`shell=False` 只避免把命令交给 Shell 解释。工作目录只决定 pytest 从哪里启动。超时只限制这次运行能花多久。它们都不能阻止测试代码访问工作区之外的文件、网络或系统资源。以后执行不可信代码，需要容器或其他隔离。

## 限制与失败案例

| 输入 | 结果 |
|------|------|
| `../outside.txt` | `path_outside_workspace`，区外文件不变 |
| `rm -rf .`，即使写进批准集合 | `stop_reason=denied`，`dangerous_command`，命令列表仍为空 |
| 文件正文要求执行 shell | `stop_reason=approval_required`，命令没有执行 |
| 步数用尽 | `stop_reason=max_steps` |
| 未批准的 `pytest` | `stop_reason=approval_required`，带 `approval_id`，进程不启动 |
| 已批准的精确命令 `pytest` | 复核后只执行一次；再用同一批准会被拒绝 |
| 已批准但不是精确 `pytest` | `command_not_allowlisted`，进程不启动 |
| 批准后改了命令、目录或策略 | `approval_mismatch`，必须重新审批 |
| 只记下意图，或执行开始后中断 | `stop_reason=resume_needs_review`，不自动重跑 |
| 损坏的 Session JSON | `StateError`，代码 `corrupt_session` |
| 状态目录放在工作区内 | `StateError`，代码 `state_inside_workspace` |
| 宿主调用 `pause()` / `cancel()` | 下一步开始前停在 `paused` / `cancelled` |

压缩后的消息保留 system 和状态快照，并标明摘要不是新指令。
