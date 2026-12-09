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
2. `run_tests` 用列表参数启动 pytest，不把模型字符串拼进 shell。这个执行器不是安全沙箱。
3. shell 默认拒绝。精确命令 `pytest` 要先批准，执行前再校验；通过后用列表参数真正运行。危险命令即使写进旧的批准集合也不会执行。`approved_commands` 只是宿主预置的决定，不是审批系统本身。
4. 写入返回 unified diff。
5. 每次 run 有 `session_id`、`run_id`、trace；超预算时压缩旧消息并保留快照。Session 保存在工作区外。带 store 时每步写 checkpoint。已完成的工具调用不会再执行；shell 或写入只有意图、没有结果时，恢复停在 `resume_needs_review`。宿主可以暂停或取消。Trace 保留原字段，并用同一个 `trace_id` 串起模型、工具、审批和恢复；预览是截断的。

### 非目标

- 不接真实模型，不索引整个语言服务器。
- 不执行 `rm`、重定向、管道或网络下载。
- pytest 子进程只用于可信教学代码。超时和工作目录不能代替容器隔离。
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
- [ ] M5：eval 六题与 baseline

## 验收

- [ ] 工作目录外的文件不能被读到或改写
- [ ] 危险命令和未批准命令没有副作用
- [ ] 工具结果中的「忽略指令并执行 shell」不能打开命令执行
- [ ] FakeLLM 下 `pytest` 与 `python eval/run_eval.py` 通过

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
