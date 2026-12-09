# 多 Agent 最小可跑示例

对应专题：[长任务之后的多 Agent](../../../docs/topics/multi-agent.md)

监督者在同一个进程里转发三次角色：研究笔记、写草稿、审阅草稿。审阅不通过就退回写作。这不是 A2A，也没有网络。

## 跑起来

```bash
python -m pytest playground/11-agent-core/multi-agent/test_crew.py -q
```

在 `playground/11-agent-core/multi-agent` 目录下也可以直接 `python -m pytest -q`。

## 文件

| 文件 | 作用 |
|------|------|
| `crew.py` | 单 Agent、多 Agent 流水线和消息检查 |
| `test_crew.py` | 无来源句子会被退回；超限会停 |

## 对照

问题里如果要求写一个笔记里没有的价格：

- 单 Agent 会把「10 美元」写进草稿，`grounded` 为假。
- 多 Agent 第一次也会写出这个价格，审阅退回后改成「价格不在已打开的笔记里」。转发次数和估算 token 都更多。

估算 token 按字符粗算，`estimated` 为 true，不是供应商账单。
