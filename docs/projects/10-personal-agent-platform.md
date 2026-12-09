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

学习者包名可自定。参考实现包名是 `agent_platform`。目录里目前有会话、工具表、记忆分层、任务评测和检查点。`run_command` 不启动进程。长期记忆的写入门槛在本包内，不导入课程里的 Memory Store。任务报告只有题量和通过率，对照卡用家族 `platform` 来读。已完成的步骤可以重放；打开的意图恢复时停下。`waiting_approval` 要用原来的 `tool_call_id` 和 `approval_id` 继续，不能换成新的调用编号来跳过等待。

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
