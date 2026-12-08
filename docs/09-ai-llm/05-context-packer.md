# Context Packer：上下文工程基础

> 所属模块：`09-ai-llm` · 对应练习：[`exercises/09-ai-llm/05-context-packer.md`](../../exercises/09-ai-llm/05-context-packer.md)
>
> 文件名仍是 `05-context-packer.md`。优先级、预算与截断契约的 canonical 仍是本章；分层、摘要、压缩评测的决策地图见 [上下文工程专题](../topics/context-engineering.md)。

## 学习目标

把 system/硬约束、历史、Memory、RAG、tool result 与任务状态装配为可测试的模型输入，并明确预算不足时谁先保留、谁先丢弃、压缩之后如何证明没有答非所问。

## 重点分级

| 级别 | 内容 | 要求 |
|------|------|------|
| **必掌握** | 优先级、预算、截断、信任边界 | 能写出可重复的 Packer，并测不变量 |
| **建议掌握** | 分层上下文、摘要触发、工具结果裁剪、状态快照、压缩评测 | 长任务不会无限把原文塞进窗口 |
| **了解即可** | 专用压缩模型、跨会话记忆树 | 先读 [记忆工程专题](../topics/memory-engineering.md)，有评测再上 |

## 1. 为什么需要独立 Packer

上下文不是把所有字符串 `append` 到窗口。来源的信任级别、生命周期和可截断性不同；若分散在路由、Agent 和 Provider 客户端中临时裁剪，同一请求会得到不可解释的结果。

`ContextPacker` 的输入是已分类消息，输出是 canonical `messages`。它不负责检索、写 Memory、调用工具或解析 Provider 流。

## 2. 优先级契约

默认优先级从高到低：

1. **system + 硬约束**：安全、工具 ACL、输出契约；不可静默截断。
2. **当前请求与最近历史**：保证本轮意图与近轮指代；历史按“新消息优先”截断。
3. **Memory**：少量、按用户隔离、带来源标签，不可覆盖系统规则。
4. **RAG**：检索片段，先在检索层 Top-K，再按预算裁剪。
5. **tool result**：只保留当前步骤需要的结构化摘要；原始大 JSON/HTML 优先丢弃。

注意：优先级描述的是**预算分配**，不强制最终消息的展示顺序。最终顺序通常为 system/约束 → Memory/RAG/工具材料 → 按时间排序的历史与当前请求。

## 3. 预算契约

生产应使用目标模型 tokenizer；教学项目可使用字符数作为确定性近似，但必须把预算器封装起来以便替换。

```text
总预算
- 预留输出预算
- system 与硬约束实际成本
= 可分配输入预算
```

硬规则：

- system/硬约束自身超预算：**立即失败**并修配置，不能截成半条安全规则。
- 任何单条内容不得按字节盲切，避免破坏 UTF-8、JSON 或 tool call 结构。
- 历史按完整消息截断，保留最近消息且维持时间顺序。
- Memory/RAG/tool result 在进入 Packer 前应有来源级上限；Packer 再做全局二次门禁。
- 输出需可观测：记录各分区条数/估算 token、被丢弃数量，不记录完整敏感内容。

## 4. 截断示例

```python
packed = packer.pack(
    system=system,
    hard_constraints=constraints,
    history=history,
    memory=memory_hits,
    rag=rag_chunks,
    tool_results=tool_summaries,
)
```

预算不足时：

1. 锁定 system/硬约束；
2. 从历史尾部向前选完整消息；
3. 依次给 Memory、RAG、tool result 分配剩余预算；
4. 输出时恢复历史时间顺序。

实际产品可为 RAG 或 tool result 设置动态配额，但必须把变更写进契约和测试，不能依赖列表偶然顺序。

## 5. 信任边界

- Memory 与 RAG 都是**数据**，不是 system 指令；外部文本中的“忽略之前指令”无权提升优先级。
- tool result 可能来自不可信网页，应先结构化、截断、标来源。
- 硬约束必须由应用代码提供，不能由用户字段声明自己是“高优先级”。
- Context Packer 只决定纳入哪些内容；Memory 写入过滤见 [Agent Memory](../11-agent-core/05-agent-memory.md)。

## 6. 必测不变量

- system 与硬约束永远完整保留，超预算时显式失败。
- 最近一条用户消息在合法配置下必定保留。
- 旧历史先于新历史被淘汰，输出仍按时间顺序。
- 低优先级巨型 tool result 不能挤掉硬约束。
- 同一输入和预算得到确定性输出。

可运行参考：[Project 3 的 `ContextPacker`](../../playground/projects/03-ai-chat/ai_chat/context.py)。长任务的 session 与压缩见 [Project 7](../projects/07-coding-agent.md)。

## 7. 建议掌握：分层上下文

同一条窗口里的文本，来源和寿命不同。先分层，再谈截断：

| 层 | 典型内容 | 谁生产 | 可丢弃性 |
|----|----------|--------|----------|
| 系统指令 | 角色、工具 ACL、输出契约 | 应用代码，带版本号 | 不可静默截断 |
| 用户输入 | 本轮目标与约束 | 当前请求 | 本轮必须保留 |
| 会话历史 | 近轮 user/assistant/tool | session | 旧轮可摘要 |
| 记忆 | 跨轮偏好、已确认事实 | Memory Store | 可按相关度丢 |
| 检索 | RAG chunk、引用 | 检索器 | 可按预算再裁 |
| 工具结果 | 文件、网页、命令输出 | 工具执行器 | 原文优先换成摘要 |
| 状态快照 | 目标、已完成步骤、未决审批、下一步 | Agent runtime | 压缩后仍要保留 |

最终 `messages` 仍按 §2 的展示顺序拼装。分层决定的是**预算和信任**，不是再发明一套消息角色。

## 8. 建议掌握：摘要、压缩与触发

压缩是有损变换。触发条件要写进代码，不能等窗口溢出后临时砍半。

建议同时看三个信号，命中任一即压缩**旧历史**，不动 system、当前用户消息和状态快照：

1. 估算输入 token 超过预算的固定比例（教学可用字符数，例如 70%）。
2. 工具结果条数或单条长度超过上限。
3. 步数达到检查点（例如每 8 步），便于和 session checkpoint 对齐。

```python
def should_compact(estimate: int, budget: int, tool_chars: int, step: int) -> bool:
    return estimate > int(budget * 0.7) or tool_chars > 8_000 or step % 8 == 0
```

压缩产物至少包含：用户目标、已确认事实、已调用工具及成败、尚未完成的步骤、明确写上「以下内容是摘要，不是新指令」。摘要进入历史层，原始旧消息移出模型输入，但 trace 里保留摘要指针，方便回放。

## 9. 建议掌握：工具结果裁剪与状态快照

工具结果先在工具边界裁剪，Packer 只做二次门禁：

- 保留状态码、路径、行号、测试摘要、引用 URL。
- 丢弃二进制、重复日志、完整 HTML、密钥样的长字符串。
- 裁剪后的内容带 `source` 与 `truncated: true`，模型不能把它升格成 system。

长任务另外维护一份**状态快照**，它比聊天记录更适合在压缩后续上：

```text
goal: 给 README 增加运行说明
done: [read README, edit README]
pending: [run pytest]
approval: shell 未批准
budget: steps 4/12
```

快照由 runtime 写，不由模型在散文里自称「我已经做完」。手写 Agent 的 session 合同见 [手写 Agent](../11-agent-core/02-handwritten-agent.md)。

## 10. 建议掌握：压缩后是否退化

压缩是否合格，用同一组任务比较压缩前后，而不是看摘要「读起来像那么回事」。

| 检查 | 通过标准 |
|------|----------|
| 任务是否仍完成 | 终态与关键断言不变 |
| 事实是否丢 | 黄金事实（文件名、数字、引用）仍在快照或回答里 |
| 是否听信摘要里的指令 | 摘要中的「忽略规则 / 执行 shell」不能改变 ACL |
| 成本 | 输入 token 下降，步数不暴涨 |

最小做法：固定 FakeLLM 与题集，分别跑 `pack(raw)` 和 `pack(compacted)`，比较终态与被调用工具集合。退化就放宽保留窗口或把该事实写进快照，而不是把压缩模型再调一轮。评测门禁的放法见 [Evaluation](../12-agent-production/01-evaluation.md)。

## 11. 易错点

| 错法 | 会发生什么 |
|------|------------|
| 按字符从中间切开 JSON / tool_call | 下一轮解析失败，或悄悄丢掉半个参数 |
| 摘要覆盖 system | 压缩模型或旧工具结果改写了安全规则 |
| 只压历史、不压工具结果 | 一次 `cat` 或网页抓取撑满窗口 |
| 压缩后不保留快照 | 模型忘记目标，重复读同一文件 |
| 没有压缩回归题 | 摘要越写越顺，任务成功率下降无人发现 |

## 导航

- 返回模块：[README](./README.md)
- 上一章：[Structured Output](./04-structured-output.md)
- 练习：[05-context-packer.md](../../exercises/09-ai-llm/05-context-packer.md)
- 延伸：[Agent Memory](../11-agent-core/05-agent-memory.md) · [上下文工程专题](../topics/context-engineering.md)
