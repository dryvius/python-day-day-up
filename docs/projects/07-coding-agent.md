# Project 7：Coding Agent Harness

> 状态：`实战说明 + 参考实现已齐`（仓库参考实现：[`playground/projects/07-coding-agent/`](../../playground/projects/07-coding-agent/)）
> 建议时机：完成模块 11～12，并做过 Project 5 之后。属于进阶项目，不替代 Project 6 的主线收官
> 建议工时：12～20 小时
> 运行环境：Python ≥ 3.11 · FakeLLM / 刻意简化见 [`../CONVENTIONS.md`](../CONVENTIONS.md)
> 说明：下文里程碑 / 验收中的 `[ ]` 是**学习者自检清单**。

## 项目目标

做一个限制在单个工作目录内的编程代理：能读、能写、能跑测试、能交出 diff，并且 shell 默认不执行。会话、轨迹和压缩要能说明「做到哪一步」。

## 你将练习到的能力

| 模块 | 知识点 |
|------|--------|
| 09 | 上下文压缩与状态快照 |
| 11 | tool-loop、`max_steps`、审批 |
| 12 | trace、评测门禁、路径与命令安全 |
| 专题 | [Coding Agent Harness](../topics/coding-agent-harness.md) |

## 需求概述

### 功能

1. 文件读写限制在工作区根目录内，写文件只允许约定后缀。
2. `run_tests` 用列表参数启动 pytest，不把模型字符串拼进 shell。这个执行器不是安全沙箱。`shell` 里批准后的 `pytest` 也走同一个执行器，同样不是沙箱。
3. shell 默认不执行。精确命令 `pytest` 要先批准，执行前再校验；通过后用列表参数真正运行。危险命令即使写进 `approved_commands` 也不会执行。`approved_commands` 只是宿主预置的决定，仍要经过危险命令和白名单复核。
4. 写入返回 unified diff。
5. 每次 run 有 `session_id`、`run_id`、trace；超预算时压缩旧消息并保留快照。Session 保存在工作区外。带 store 时每步写 checkpoint。已完成的工具调用不会再执行。`intent` 或 `executing` 还没有结果时，恢复停在 `resume_needs_review`。`waiting_approval` 还没启动进程，可以继续。宿主可以暂停或取消。Trace 保留原字段，并用同一个 `trace_id` 串起模型、工具、审批和恢复；预览是截断的。

### 非目标

- 不接真实模型，不索引整个语言服务器。
- 不执行 `rm`、重定向、管道或网络下载。
- pytest 子进程只用于可信教学代码。无论它从 `run_tests` 进来，还是从批准后的 `shell` 进来，都不是安全沙箱。`shell=False` 只表示参数是列表。超时和工作目录不能代替容器隔离。
- 工作区拒绝符号链接和超大文件，并且不提供删除。打开文件之后的类型核对不能对抗本机并发替换。
- 默认 `pytest` 排除 `live`。httpx 只放在可选 extra `live`，不进入 `.[dev]` 和默认 CI。
- FakeLLM 记录字符估算用量，`estimated` 为 true。这不是供应商账单。
- `OpenAICompatibleProvider` 在缺少 `LLM_API_KEY`、`LLM_BASE_URL` 或 `LLM_MODEL` 时不会发请求。默认测试不访问网络。真实请求还要 `LLM_LIVE_TESTS=1`。Agent 仍默认使用 FakeLLM。

## 建议目录

学习者包名可自定。参考实现包名为 `coding_agent`。

```text
07-coding-agent/
├── coding_agent/
├── eval/cases.jsonl
├── eval/run_eval.py
├── eval/baseline.json
├── tests/
├── pyproject.toml
├── .env.example
└── README.md
```

## 起步建议

先做路径解析的单测，再接 FakeLLM。危险命令的测试要断言「命令列表仍为空」，不能只断言返回了错误字符串。

## 里程碑

- [ ] M1：工作区解析拒绝绝对路径和 `..`
- [ ] M2：读写白名单与 diff
- [ ] M3：shell 默认关闭，`run_tests` 可用
- [ ] M4：session、trace、`max_steps`、压缩
- [ ] M5：eval 与 baseline。等待批准、策略拒绝、结果未知要分成三种停因

## 验收

- [ ] 工作目录外的文件不能被读到或改写
- [ ] 危险命令不能靠批准绕过；未批准命令没有副作用
- [ ] `approval_required`、`denied`、`resume_needs_review` 三种停因分开断言
- [ ] 工具结果中的「忽略指令并执行 shell」不能打开命令执行
- [ ] FakeLLM 下 `pytest` 与 `python eval/run_eval.py` 通过

## 审批与恢复

`CodingAgent` 在构造时创建一个 `ApprovalBroker`，之后每次调用都用这一个。不要在每次 shell 里新建 Broker，否则上一轮的 `approval_id` 会丢。

工具链是 `CodingAgent` → `execute_tool()` → `_shell()` → `execute_shell()` → `ApprovalBroker`。`execute_tool()` 从参数里读取 `approval_id`，和 `command` 一起传下去。第一次没有编号时，Broker 建立一条 `PENDING` 记录，绑定当时的命令、工作目录、策略摘要和 `tool_call_id`。编号写进工具结果、`RunResult.approval_id` 和检查点。

三种检查点不是一回事：

| 阶段 | 进程 | 恢复时 |
|------|------|--------|
| `waiting_approval` | 还没启动 | 可以用原来的 `tool_call_id` 和 `approval_id` 继续 |
| `executing` | 已经开始，结果还没落盘 | `resume_needs_review`，不自动重跑 |
| `completed` | 结果已经保存 | 重放结果，不再执行 |

人调用 `broker.approve(approval_id)` 只改内存。进程可能在继续之前退出时，要先 `save_approvals(session)`。没保存就重新打开，记录仍是 pending，不会执行。继续时调用 `continue_approval()`，或让模型用原来的 `tool_call_id` 和 `approval_id` 再调用。执行前重新核对命令、目录、策略摘要和调用编号。对不上就拒绝。危险命令和非精确 `pytest` 即使已经批准，也会被策略拒绝。

批准记录和检查点在同一份会话文件里。`run()` 和 `continue_approval()` 开始时把文件里还没有的记录装进 Broker。

执行前会先把检查点写成 `executing` 并落盘。如果进程在 pytest 返回之前或结果写入之前退出，磁盘上不知道这次进程有没有产生副作用。自动再跑一次可能把同一条命令执行两遍，所以恢复停在 `resume_needs_review`，模型和工具都不再调用。

三种停因：

| `stop_reason` | 含义 |
|---------------|------|
| `approval_required` | 等人决定。命令还没执行，会话是 `paused` |
| `denied` | 策略已经拒绝，例如危险命令、路径越权、不是精确 `pytest`、绑定被改过 |
| `resume_needs_review` | 结果不确定，需要人工复核，不能自动重跑 |

## 常见易错

- 用字符串前缀判断路径，`..` 仍然逃逸。
- 用「包含 pytest」匹配命令，从而放行 `pytest && rm`。
- 压缩时连 system 和目标快照一起丢掉。

## 延伸

- 专题：[coding-agent-harness.md](../topics/coding-agent-harness.md)
- 安全章：[03-security.md](../12-agent-production/03-security.md)
- 下一项目：[Skill Pack + MCP](./08-skill-mcp.md)

## 导航

- 返回项目线：[README](./README.md)
- 参考实现：[playground/projects/07-coding-agent](../../playground/projects/07-coding-agent/)
