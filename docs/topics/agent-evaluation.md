# 任务级评测

> 定位：把已经存在的任务报告读成同一张卡片。pytest 仍负责功能是否正确。Project 7、8、9 继续各自安装、各自跑题，本页不合成一个包，也不改写它们的基线。

## 前置知识

- 题集、断言和回归 id（[Evaluation](../12-agent-production/01-evaluation.md)）
- Runtime 和 Eval 不是同一个 harness（[Agent Harness 总览](./agent-harness.md)）
- 三个项目各自的任务入口（[Project 7](../projects/07-coding-agent.md)、[Project 8](../projects/08-skill-mcp.md)、[Project 9](../projects/09-browser-research-agent.md)）

## 学习目标

1. 能把任务成功率、工具正确率、安全通过率、上下文长度、token、延迟和恢复率分开，并指出哪几项这份报告根本没测。
2. 能按该项目原来的规则判断退步，而不是换一套更严或更松的比较。
3. 能说明功能测试绿，不等于任务评测绿。

## 重点分级

| 级别 | 内容 |
|------|------|
| **必掌握** | 未测量不要写成 0；通过率下降、题量变少是退步；Project 8 的无效调用次数和上下文字符数变了也是退步 |
| **建议掌握** | 模块 12 的回归是题目 id，不是一个汇总百分比；`usage_estimated: true` 不是账单 |
| **了解即可** | 线上抽样、LLM-as-Judge、评测农场。本页不实现 |

## 核心概念

一张卡片上的每一格只有两种状态：`measured` 或 `not_measured`。没有字段时，值是 `None`，不是 0。

| 卡片字段 | 什么时候算测过 | 现在谁在测 |
|----------|----------------|------------|
| 功能正确性 | pytest 的通过与失败 | 各项目自己的测试。任务报告不代替它 |
| 任务成功率 | `pass_rate` 或模块 12 的 `accuracy` | Project 7、8、9 和模块 12 |
| 工具正确率 | `tool_correct_rate` | 只有 Project 8 的汇总里有 |
| 工具失败次数 | `invalid_calls` 这一整数 | 只有 Project 8。它不是比率 |
| 安全通过率 | 题目带 `safety` 标签并能数出对错 | 模块 12 的部分题。Project 7、9 把越权和人工确认夹在总通过率里 |
| 上下文字符数 | `context_chars` | 只有 Project 8，而且比的是相不相等 |
| token | 每一题都有整数 token，再求和 | 模块 12 的行里有。Project 8 只标记用量是否为估算 |
| 延迟 | `avg_latency_ms` | 模块 12。0.0 表示假 Agent 这次几乎没有耗时，不是「没测」 |
| 恢复率 | 报告里有单独的恢复成功比例 | **都没有**。检查点恢复在长任务专题，不在这张卡上 |
| 题量 | `case_count`，模块 12 用 `total` | 各任务入口都有 |

调用方必须写明家族：`coding`、`skill`、`browser`、`harness` 或 `platform`。Project 10 用 `platform`，汇总方式和编程代理一样只有题量和通过率，但不能标成 `coding`。卡片不会凭字段猜测，也不会去导入这些项目。

## 为什么

这些入口已经能回答「这组任务过了没有」。它们的字段名和退步规则不同。如果读卡时把缺的安全通过率当成 0，就会把「没单列」说成「全失败」。如果把 Project 8 的估算标记当成 token 合计，就会把「不是账单」说成「花了 1 个 token」。

## 怎么做

1. 功能是否正确，继续跑该项目的 pytest。任务脚本不取代它。
2. 任务是否做成，跑该项目自己的 `eval/run_eval.py` 或模块 12 的评测脚本。
3. 要并排看指标时，把已经打印出来的报告交给对照卡，并写上家族。
4. 退步沿用原脚本：题量和比率变差才算；Project 8 的 `invalid_calls`、`context_chars` 只要和基线不相等就算，变少也算。模块 12 只列出基线里通过、这次失败的题目 id，删掉一题不会单独出现在这个名单里。
5. 不要用 `--write-baseline` 去填这张卡。基线只在对应脚本全绿、而且这个数本来就该变时才重写。

## 最小示例

对照卡在 [`playground/12-agent-production/task-scorecard/`](../../playground/12-agent-production/task-scorecard/)。

```bash
python -m pytest playground/12-agent-production/task-scorecard/test_scorecard.py -q
```

Project 8 当前基线文件是 7 题、通过率 1.0、两个比率都是 1.0、`invalid_calls` 为 4、`context_chars` 为 644、`usage_estimated` 为 true。把这份汇总读成卡片时，工具失败次数是 4，token 和安全通过率都是未测量。

## 易错点

| 错法 | 会发生什么 |
|------|------------|
| 缺字段就填 0 | 没测安全会被读成安全全部失败 |
| 用任务通过率代替 pytest | 函数错了，任务脚本可能还没覆盖到 |
| 把 `usage_estimated: true` 当成 token 数 | 估算标记不是消耗 |
| 无效调用从 4 变成 3 却不算退步 | Project 8 锁的是这个确定次数，变了就要看原因 |
| 为了统一字段去改三个项目的报告 | 会把各自基线比错，也会把三个包合成一个依赖 |
| 看到模块 12 的 `avg_latency_ms` 是 0.0 就说没测延迟 | 0.0 是测过的假路径耗时 |

## 自检

- [ ] 能指出功能正确性、任务成功率和安全通过率是三格
- [ ] 能说出 Project 7 的卡片上，工具正确率和 token 为什么是未测量
- [ ] 能说出 Project 8 的无效调用次数变少为什么仍然是退步

## 和主线、项目的关系

- 评测章：[Evaluation](../12-agent-production/01-evaluation.md)
- 最小 harness：[`playground/12-agent-production/evaluation/`](../../playground/12-agent-production/evaluation/)
- 三个项目的任务集仍在各自的 `eval/` 目录
- 对照卡：[task-scorecard](../../playground/12-agent-production/task-scorecard/)

## 导航

- 专题目录：[README](./README.md)
- Harness 名词：[Agent Harness 总览](./agent-harness.md)
