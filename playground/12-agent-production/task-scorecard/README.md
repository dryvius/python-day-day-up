# 任务级评测对照卡

对应专题：[任务级评测](../../../docs/topics/agent-evaluation.md)

这张卡片只读已经产生的报告。它不运行 Project 7、8、9，也不导入这三个包，不写它们的 `baseline.json`。

## 跑起来

```bash
python -m pytest playground/12-agent-production/task-scorecard/test_scorecard.py -q
```

各项目自己的任务集仍用原来的入口：

```bash
python playground/projects/07-coding-agent/eval/run_eval.py
python playground/projects/08-skill-mcp/eval/run_eval.py
python playground/projects/09-browser-research-agent/eval/run_eval.py
python playground/12-agent-production/evaluation/run_eval.py
```

不要为了让卡片好看而加 `--write-baseline`。基线只在对应脚本全绿、而且指标本来就该变时才重写。

## 文件

| 文件 | 作用 |
|------|------|
| `scorecard.py` | 把一份报告读成统一卡片，并按该家族原有规则列出退步 |
| `test_scorecard.py` | 缺的指标保持未测量；计数变少也算退步 |

## 对照

- Project 8 的报告有工具正确率、无效调用次数和上下文字符数。它没有单独的 token 合计，所以卡片里的 token 是未测量；`usage_estimated` 为真只说明用量是估算。
- Project 7 和 Project 9 的汇总只有题量和通过率。安全题在通过率里面，没有另一条安全通过率。
- 模块 12 的报告有延迟、按题 token，以及带 `safety` 标签的题。回归列出的是基线曾通过、这次失败的题目 id。
