# Project 10：Personal AI Agent Platform

> 状态：`M1～M5 已有参考实现`（[`playground/projects/10-personal-agent-platform/`](../../playground/projects/10-personal-agent-platform/)）。第一刀五步都有代码。网关、队列、沙箱和 Docker 不在这一刀。
> 建议时机：Project 7～9 和模块 11～12 的边界已经能讲清之后。这是综合练习，不替代 Project 6 的主线收官。
> 建议工时：第一刀 8～12 小时。网关、队列、沙箱和 Docker 不计入这一刀。
> 运行环境：实现出现之后单独安装，Python ≥ 3.11。FakeLLM / 刻意简化见 [`../CONVENTIONS.md`](../CONVENTIONS.md)。
> 说明：下文里程碑 / 验收中的 `[ ]` 是**学习者自检清单**。仓库里已有的参考实现也不代替勾选。

## 项目目标

把个人助手收成一个本地闭环：一个用户、一份放在工作区外的会话、多轮历史只取窗口、危险工具先批准、长期记忆和知识库分开、任务报告能读、没做完的意图恢复时停下来。

Project 7、8、9 继续各自安装。本项目不导入 `coding_agent`、`skill_mcp`、`browser_agent`。

## 你将练习到的能力

| 模块 | 知识点 |
|------|--------|
| 11 | 会话、工具环、记忆分层、批准 |
| 12 | 任务报告、截断 trace、回归时不把缺的指标写成 0 |
| 专题 | [个人助手记忆](../topics/personal-agent.md) · [任务级评测](../topics/agent-evaluation.md) · [长任务](../topics/long-running-agents.md) · [执行环境](../topics/agent-infrastructure.md) |

## 需求概述

### 功能

第一刀只做下面五件事，并且按这个顺序实现：

1. 会话只属于一个用户，保存在工作区外。对话历史可以很长，交给模型的提示词只复制最近几轮，并写上省略了多少轮。
2. 工具来自本项目自己的一张表。危险调用先进入批准；批准绑定这一次的命令、目录和策略摘要。对不上就拒绝，不能换一条命令复用同一次批准。
3. 工作记忆只活在这一轮。长期记忆只接受确认过的偏好和事实，并经过写入门槛。知识库摘录单独检索，不能晋升成用户事实。
4. 任务评测使用本项目自己的题集。报告里有题量和通过率。没有测到的安全通过率、token 或延迟保持未测量。
5. 已完成的步骤可以重放。只记下意图、还没有结果的调用，恢复时停下来等人。等待批准不是已完成：用户拒绝、策略拒绝和工具失败分开记录。批准和检查点在同一份会话里；两边对不上就进入人工复核，不自动执行。这不是 exactly-once。同一次运行留下截断的 trace，不记录完整消息和密钥。

异常名称沿用现有这一组，不另起新类：`ConfigurationError`、`ProviderError`、`PolicyViolation`、`ApprovalRequired`、`ExecutionError`、`ExecutionTimeout`、`StateError`、`ProtocolError`。会话文件放进工作区时用 `StateError`。

### 非目标

- 不做 API 网关，也不做多用户服务。
- 不做任务队列、调度器和后台 worker。
- 不做容器沙箱、cgroup 或 Docker 部署。受控子进程如果以后出现，仍然不是沙箱。
- 不把 Project 7、8、9 合并成一个包，也不在本项目里 import 它们。
- Skill、MCP、浏览器研究和编程代理不在第一刀。以后若要出现，只做本项目里的窄接口。
- 不调用真实模型，默认测试不访问网络。用量若出现，`estimated` 为 true 只表示估算，不是账单。

第一刀的数据流是：

```text
用户问题
  → 工作区外的会话（提示词只取最近几轮）
  → 本轮工作记忆
  → 长期记忆与知识库（两个桶）
  → 本地工具表（危险调用先批准）
  → 检查点与截断 trace
  → 本项目自己的任务报告
```

优化文档里的网关、队列、沙箱和 Docker 仍是以后的地图，不是这一页的验收条件。

## 建议目录

学习者包名可自定。参考实现包名是 `agent_platform`。目录里目前有会话、工具表、记忆分层、任务评测、检查点和一个离线 Agent 循环。`run_command` 不启动进程。长期记忆的写入门槛在本包内，不导入课程里的 Memory Store。任务报告只有题量和通过率，对照卡用家族 `platform` 来读。已完成的步骤可以重放；打开的意图恢复时停下。`waiting_approval` 要用原来的 `tool_call_id` 和 `approval_id` 继续，不能换成新的调用编号来跳过等待。

```text
10-personal-agent-platform/
├── agent_platform/
├── eval/cases.jsonl
├── eval/run_eval.py
├── eval/baseline.json
├── tests/
├── pyproject.toml
└── README.md
```

## 起步建议

先写会话窗口和「工作区外」的单测，再接工具批准。不要从网关或 Docker 开始。危险调用的测试要断言命令没有执行，不能只断言返回了错误字符串。

## 里程碑

- [ ] M1：一个用户的会话在工作区外；提示词只有最近几轮
- [ ] M2：本地工具表；批准绑定这一次命令，错配不能执行
- [ ] M3：工作记忆、长期记忆、知识库分开；知识库摘录不能写入长期库
- [ ] M4：本项目任务集；缺的指标在报告里是未测量
- [ ] M5：已完成步骤可重放；未完成意图恢复时停下；trace 是截断的

## 验收

- [ ] 整段历史不在提示词里，省略轮数能看出来
- [ ] 未批准或绑定不一致的命令没有副作用
- [ ] 知识库句子、密钥和闲聊不会变成长期记忆
- [ ] 任务报告不把「没测」写成 0，也不把估算标记当成 token 账单
- [ ] 打开的意图不会在恢复时自动再执行
- [ ] 本项目的测试不需要安装 Project 7、8、9

## Agent Runtime

最小运行时在本包内，不导入 Project 7。它把一次用户请求串成：会话窗口、上下文、FakeLLM、最多一个工具、观察、再问模型，直到最终回答或停止。

| 模块 | 职责 |
|------|------|
| `FakeLLM` | 与以后的真实 Provider 使用同一接口。输入是消息列表，输出是一条助手消息：`final` 或恰好一个 `tool_call`。脚本用完或形状不对就失败。不访问网络，也不持有工具表 |
| `ContextBuilder` | 调用 `session.prompt()` 和 `assemble_memory()`，合并系统指令、窗口和记忆。超长就截断。不改会话，不写长期记忆，不把知识库摘录变成用户事实 |
| `ToolRouter` | 只按名字调用现有 `run_tool()`，继续时带上原来的 `approval_id`。不自己做策略或批准 |
| `AgentLoop` | 在预算内驱动上面三步。不调用 `approve()`，也不调用 `ToolTable.call()` |

四项预算都由循环在下一次调用前检查，不依赖模型自己停下：

| 预算 | 行为 |
|------|------|
| `max_steps` | 模型补全次数。最后一次允许的补全可以产生一个工具调用；该调用仍检查 `max_tool_calls` 和 `timeout_s`。工具返回后不再补全。没有最终回答时停因是 `max_steps_exceeded`，不是 `completed` |
| `max_tool_calls` | 工具次数。到上限后不再分发下一个工具 |
| `timeout_s` | 活跃运行时间。等人批准的那段不计入。一段结束时再读一次时钟，把刚返回的模型补全算进去。磁盘上只留已累计秒数，不留单调时钟的绝对时间戳。恢复后接着累计 |
| `max_output_chars` | 最终回答和工具观察超长时截断，并保留 `...[truncated]` |

同步调用没有硬中断。时间到了，只会拦住下一次模型或工具调用，不能宣称正在运行的那一步会被打断。预算用尽的停因是 `max_steps_exceeded`、`max_tool_calls_exceeded` 或 `timeout`，不是 `completed`。工具已经成功但没有剩余模型预算时，观察会留下，停因仍是对应的预算原因。

模型若请求 `run_command`，循环停在 `approval_required`，并把 Runtime 游标写进会话。游标含目标、已用补全次数、已用工具次数、活跃秒数、按 `tool_call_id` 绑定的观察、暂停的调用编号和状态。旧会话没有游标时仍能载入。`run_tool()` 只建立等待批准的检查点，命令不会进入 `executed`，也不会启动进程。

宿主负责 `ApprovalBroker.approve()` 和 `save_approvals(session)`。然后调用 `continue_approval(session, tool_call_id, approval_id)`。这个接口不能替换原始命令或参数。完整参数来自批准记录，不是检查点预览。执行前由现有 `run_tool()` 再查批准状态、编号、工具名、参数摘要、目录、策略摘要、危险命令和精确白名单。`user_approved` 不是 `completed`。拒绝、无效编号、重复消费、参数被改、目录变化和策略变化都不会执行。未写入磁盘的同意，重新加载后仍是 `pending`。

同一会话还停在 `waiting_approval` 时，再次 `run()` 不追加用户问题，也不调用模型。另一句用户问题不能盖掉等待中的任务。恢复后的工具观察只进入上下文一次。`intent` 或 `executing` 仍是 `resume_needs_review`，不会自动重跑。`resolve_review()` 只记录人工决定，不调用工具。

这不是 exactly-once，也没有沙箱。FakeLLM 的用法是准备一组 `final_message` / `tool_message`，交给 `AgentLoop.run(session, question)`。批准之后用原来的编号调用 `continue_approval()`。

工具成功并且检查点已是 `completed` 后，模型补全若失败，观察留在 Runtime 里，状态改为 `stopped`。这次补全没有单独的重试接口，循环也不会自动再执行工具。再次 `run()` 会开始新任务。同一个 `tool_call_id` 只重放结果。补全过程中进程消失时，磁盘上可能仍是 `running` 与 `completed` 并存，恢复同样不自动重跑。

任务评测仍包含原来的窗口、批准、记忆、错配和未完成意图五题，并增加一道离线 AgentLoop 题。报告仍只有题量、通过数和通过率。

## 常见易错

- 把架构图上的队列和沙箱写成已经实现。
- 为了少写代码去 import `coding_agent`、`skill_mcp` 或 `browser_agent`。
- 会话文件放在工作区里，工具就能读到它。
- 用整段历史充当长期记忆。

## 延伸

- 会话和窗口：[个人助手记忆](../topics/personal-agent.md)
- 批准和检查点：[长任务](../topics/long-running-agents.md)
- 子进程不是沙箱：[执行环境](../topics/agent-infrastructure.md)
- 报告怎么读：[任务级评测](../topics/agent-evaluation.md)

## 导航

- 返回项目线：[README](./README.md)
- 上一份进阶规格：[Browser Research Agent](./09-browser-research-agent.md)
- 参考实现：[playground/projects/10-personal-agent-platform](../../playground/projects/10-personal-agent-platform/)
