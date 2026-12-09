# 多 Agent

> 定位：用一个离线流水线看清分工、转发上限和审阅退回。主线概念仍以 [Multi-Agent](../11-agent-core/06-multi-agent.md) 为准。本页的代码不是 A2A，也不是 ACP。

## 前置知识

- 何时先不要拆 Agent（[Multi-Agent](../11-agent-core/06-multi-agent.md)）
- 协议各自解决什么（[Agent 协议](./agent-protocols.md)）
- 引用必须来自本次材料（[Project 6](../projects/06-research-agent.md)）

## 学习目标

1. 能指出这个例子里审阅者为什么没有写草稿的权限。
2. 能说明多 Agent 增加了转发和估算 token，同时去掉了一句没有来源的价格。
3. 能说出最大修改轮数、转发次数和截止时间到了会怎样停。

## 重点分级

| 级别 | 内容 |
|------|------|
| **必掌握** | 流水线有唯一监督者；审阅失败会退回；超限必须停止 |
| **建议掌握** | 消息类型和工具名单；单 Agent 与多 Agent 的对照字段 |
| **了解即可** | A2A 的任务状态和跨进程身份。本示例是进程内函数，用不上那套协议 |

## 核心概念

| 角色 | 允许的工具 | 不做什么 |
|------|------------|----------|
| 监督者 | 只转发 | 不自己编造笔记或改审阅结论 |
| 研究者 | `read_notes` | 不写最终答案 |
| 写作者 | `draft` | 不能把新句子登记成来源 |
| 审阅者 | `judge` | 不能起草，也不能扩大工具名单 |

消息只有 `task.request` 和 `task.result`。不认识的类型得到 `unknown_type`。工具不在该角色名单里得到 `unauthorized`。名单写在消息里也不等于已经授权，`deliver` 会再查一次表。

研究、写作、审阅按顺序执行。后一步要用前一步的结果，所以这里没有并发。并发 worker 不在本页。

## 为什么

单 Agent 被要求「写上价格」时，会直接写下「10 美元」，即使笔记里没有。多 Agent 的第一稿也会写下这句话，但审阅者只接受笔记原文和明确的拒绝句，于是退回修改。

代价是更多次转发，估算 token 也更多。这个例子不是在证明角色越多越好，而是把质量和成本同时摆出来。

## 怎么做

1. 研究者只返回问题里真正出现过主题的笔记。
2. 写作者第 0 次修改可以带上无来源的价格；退回后再写时必须改成拒绝句。
3. 审阅不通过且还没到 `max_revisions`，监督者再叫一次写作者。到了上限就停在 `revision_limited`。
4. 每转发一次都先看截止时间和 `max_handoffs`。`deadline_s=0` 时一次角色都不跑。
5. 研究者若返回 `transient`，同一角色只再试一次。第二次仍失败则状态为 `failed`。
6. 对照函数对同一个问题各跑一遍，保留 `handoffs`、`grounded`、`elapsed_ms` 和 `usage.estimated`。

## 最小示例

可运行代码在 [`playground/11-agent-core/multi-agent/`](../../playground/11-agent-core/multi-agent/)。

```bash
python -m pytest playground/11-agent-core/multi-agent/test_crew.py -q
```

审阅通过的条件可以收成：

```python
def accepted(sentence: str, notes: set[str], refusal: str) -> bool:
    return sentence in notes or sentence == refusal
```

## 易错点

| 错法 | 会发生什么 |
|------|------------|
| 让审阅者和写作者共用全部工具 | 审阅可以自己改稿，退回失去意义 |
| 消息里写 `tools: ["draft"]` 就放行 | 调用方给审阅者授权 |
| 退回没有次数上限 | 两个角色互相改同一句，停不下来 |
| 把进程内函数叫成 A2A | 没有独立身份和跨进程任务状态，却用了协议的名字 |
| 只比较谁写得更长 | 看不到多出来的转发和估算 token |

## 自检

- [ ] 能说出单 Agent 草稿里为什么会留下「10 美元」
- [ ] 能说出多 Agent 停在 `revision_limited` 时草稿为什么仍未通过
- [ ] 能指出本页没有实现 A2A，也没有并发执行

## 和主线、项目的关系

- 主线正文：[Multi-Agent](../11-agent-core/06-multi-agent.md)
- 协议边界：[Agent 协议](./agent-protocols.md)
- 可跑示例：[multi-agent](../../playground/11-agent-core/multi-agent/)

## 导航

- 专题目录：[README](./README.md)
- 上一篇长任务：[long-running-agents.md](./long-running-agents.md)
