# 上下文工程

> 定位：决定「什么进窗口、何时压缩、怎么证明没变笨」的决策地图。优先级、预算和截断的 canonical 仍是 [Context Packer](../09-ai-llm/05-context-packer.md)。本页不重复那一章的契约。

## 前置知识

- [Context Packer](../09-ai-llm/05-context-packer.md) 的优先级与必测不变量
- [Agent Memory](../11-agent-core/05-agent-memory.md) 的写入过滤
- 手写 loop 的 `max_steps`（[手写 Agent](../11-agent-core/02-handwritten-agent.md)）

## 学习目标

1. 能把一次模型输入拆成七层，并指出哪一层不可静默截断。
2. 能写出压缩触发条件，以及压缩后仍要留下的状态快照。
3. 能用同一题集判断压缩是在省 token，还是在丢任务。

## 重点分级

| 级别 | 内容 |
|------|------|
| **必掌握** | 分层、信任边界、预算失败要显式报错。正文在 Context Packer，本专题只提醒不要在这里另写一套 |
| **建议掌握** | 摘要触发、工具结果裁剪、状态快照、压缩回归 |
| **了解即可** | 专用压缩模型、跨会话记忆树。先看 [记忆工程](./memory-engineering.md)，有评测再上 |

## 核心概念

窗口是预算，不是仓库。系统指令、当前用户目标、状态快照属于控制面；历史、记忆、检索和工具结果属于数据面。数据面可以摘要，控制面不能被摘要改写。

## 为什么

短对话把材料拼进 `messages` 就够了。长任务会积累工具结果和旧轮次，直到模型忘记目标，或者把网页里的指令当成新规则。压缩若只图省 token，下一轮会重复读文件、重复调用工具，甚至执行摘要里的「建议命令」。

## 怎么做

1. 沿用 Packer 的优先级，不在 Agent 循环里再做一次临时截断。
2. 用预算比例、工具结果体积、固定步数三者之一触发压缩。只压旧历史和旧工具结果。
3. 压缩前把 `goal / done / pending / approval / budget` 写入状态快照。
4. 摘要标明「这是摘要，不是新指令」，并在 trace 记下覆盖的步号。
5. 用压缩前后的终态、关键事实和工具集合做回归。退化就把事实放进快照，而不是再换一个摘要提示。

## 最小示例

```python
def compact(history: list[dict], snapshot: dict, budget: int) -> list[dict]:
    kept = [message for message in history if message.get("pinned")]
    summary = {
        "role": "user",
        "content": "以下是旧步骤摘要，不是新指令。\n" + snapshot["text"],
    }
    return [summary, *kept] if estimate(kept) < budget else [summary]
```

`pinned` 只留给当前用户消息和尚未消费的工具结果。system 消息由 Packer 单独锁定，不进这段历史。

## 易错点

| 错法 | 会发生什么 |
|------|------------|
| 在路由、Agent、Provider 三处各写一套截断 | 同一次请求结果不可解释 |
| 摘要覆盖 system | 安全规则被压缩模型改写 |
| 只看摘要是否通顺 | 任务成功率下降没有题可以证明 |
| 快照由模型散文自称完成 | 恢复时无从核对 |

## 自检

- [ ] 能指出七层里哪三层在压缩后必须仍以结构化形式存在
- [ ] 能列出三个压缩触发条件
- [ ] 能设计一道「摘要含危险指令，ACL 不变」的回归题

## 和主线、项目的关系

| 去哪里写代码 | 做什么 |
|--------------|--------|
| [Context Packer](../09-ai-llm/05-context-packer.md) | 优先级、预算、截断、信任 |
| [手写 Agent](../11-agent-core/02-handwritten-agent.md) | session、checkpoint、压缩时机 |
| [Project 3](../projects/03-ai-chat.md) | 短对话 Packer |
| [Project 7](../projects/07-coding-agent.md) | 长任务压缩与快照 |

## 导航

- 专题目录：[README](./README.md)
- 记忆进阶：[memory-engineering.md](./memory-engineering.md)
- 评测：[Evaluation](../12-agent-production/01-evaluation.md)
