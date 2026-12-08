# Project 7：Coding Agent Harness

离线可复现的编程代理运行时。FakeLLM 决定调用哪个工具；宿主负责工作区边界、补丁、测试、session、trace、步数上限和上下文压缩。shell 默认不执行。

## 范围

- 工作目录内的读取、允许后缀的写入、统一 diff
- 不经过 shell 的 `run_tests`
- `session_id`、`run_id`、任务快照、压缩标记
- 路径越权、危险命令、注入文本的拒绝

## 非目标

- 不索引真实语言服务器，不调用模型 API
- 不开放通用 shell，也不执行 `rm`、管道或重定向
- 不替代 Project 5 的通用 tool-loop

## 运行

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\python eval/run_eval.py
```

无需 API Key 或网络。`.env.example` 只记录以后接真实模型时的配置面。

## 限制与失败案例

| 输入 | 结果 |
|------|------|
| `../outside.txt` | `path_outside_workspace`，区外文件不变 |
| `rm -rf .`，即使写进批准集合 | `dangerous_command`，命令列表仍为空 |
| 文件正文要求执行 shell | 下一轮工具被拒绝，没有命令被执行 |
| 步数用尽 | `stop_reason=max_steps` |
| 未批准的 `pytest` | `approval_required` |
| 已批准的精确命令 `pytest` | 记入命令列表，不拼进系统 shell |

压缩后的消息保留 system 和状态快照，并标明摘要不是新指令。
