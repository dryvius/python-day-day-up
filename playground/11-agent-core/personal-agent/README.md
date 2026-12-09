# 个人助手上下文的最小可跑示例

对应专题：[个人助手记忆](../../../docs/topics/personal-agent.md)

四层分开：对话历史、本轮工作记忆、长期记忆、知识库。提示词只取最近几轮。长期写入仍用 [Memory Store](../memory/)。没有模型调用，也没有日程或外部工具。

## 跑起来

```bash
python -m pytest playground/11-agent-core/personal-agent/test_assistant.py -q
```

在 `playground/11-agent-core/personal-agent` 目录下也可以直接 `python -m pytest -q`。

## 文件

| 文件 | 作用 |
|------|------|
| `assistant.py` | 窗口、工作记忆、长期记忆检索和知识库匹配 |
| `test_assistant.py` | 旧对话不进提示词；草稿和资料不进长期库 |

## 对照

- 六轮对话、窗口为 2 时，提示词里有最近一轮，没有第一轮。
- 本轮目标会出现在提示词里，`retrieve` 仍是空的。
- 用户确认的偏好可以写入。知识库摘录用 `source="rag"` 再写一次会被拒绝。
- 新偏好不合法时，旧偏好还在。合法更新后，提示词只保留新的一条。
