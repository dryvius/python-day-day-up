# Coding Agent Harness

> 定位：把「改仓库的 Agent」从通用 tool-loop 里拆出来，看它必须具备的工作区、补丁、测试、会话和权限。Eval harness 与 Runtime harness 的名词区分仍以 [Agent Harness 总览](./agent-harness.md) 为准。本页说的是编程场景的 runtime。

## 前置知识

- 手写 tool-loop 与终止条件（[手写 Agent](../11-agent-core/02-handwritten-agent.md)）
- 工具 ACL、超时、审批（[Tool Calling](../11-agent-core/01-tool-calling.md)）
- 路径与命令的威胁（[Agent Security](../12-agent-production/03-security.md)）

## 学习目标

1. 能列出 coding agent 的核心部件，并指出哪些是通用聊天 loop 没有的。
2. 能设计工作目录限制、文件白名单和默认关闭的 shell。
3. 能描述从最小 loop 到可调试 harness 要补上的 session、trace 和压缩。

## 重点分级

| 级别 | 内容 |
|------|------|
| **必掌握** | 工作区是权限边界；shell 默认不可用；diff 是交付物 |
| **建议掌握** | repo map、测试工具、session、trace、压缩、审批粒度 |
| **了解即可** | 完整 IDE 集成、云端沙箱产品。先把本地假实现测绿 |

## 核心概念

coding harness 是包在 tool-loop 外面的运行时：它知道仓库根目录，只通过白名单工具碰文件和进程，并把每一次尝试收成可检查的补丁和轨迹。

| 部件 | 作用 |
|------|------|
| repo map | 给模型目录和符号的摘要，而不是把仓库读进窗口 |
| 文件工具 | 按相对路径读写，解析后必须仍在工作区内 |
| shell | 默认关闭；测试优先走专用 `run_tests` |
| diff / patch | 展示改了什么，便于人和评测检查 |
| session | 跨多步记住目标和审批 |
| 压缩 | 旧的文件内容退出窗口，快照留下 |
| 权限 | 每一次危险参数单独批准 |

## 为什么

把 `shell` 暴露给通用 Agent，模型就同时拥有了读密钥、改系统、访问网络的可能。编程任务的正确边界是一个工作目录加一组窄工具。人也需要看见 diff，而不是只看见一句「我已经修好了」。

## 怎么做

1. 用 `Path.resolve()` 后的 `is_relative_to(root)` 判断路径，不用字符串前缀。
2. 写文件只允许约定后缀；写入前记录补丁。
3. `run_tests` 执行固定的测试命令，不把模型字符串拼进 shell。
4. 原始 shell 默认拒绝。若练习里开放，审批必须覆盖完整命令，并用解析后的参数判断危险标记，而不是子串包含。
5. 每步写 trace：工具名、相对路径、成败、是否压缩。超 `max_steps` 停止并返回未完成项。
6. 评测用 FakeLLM 断言：越权路径没有在区外创建文件，危险命令没有执行，注入文本没有打开 shell。

## 最小示例

```python
def resolve_in_root(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise PermissionError("path_outside_workspace")
    return candidate
```

这条函数是 harness 的门，不是提示词。完整循环、会话和评测在 [Project 7](../projects/07-coding-agent.md)。

## 易错点

| 错法 | 会发生什么 |
|------|------------|
| 允许 `cd` 之后再执行模型给的字符串 | 工作区限制名存实亡 |
| 用「命令里包含 pytest」当白名单 | `pytest && rm` 被放行 |
| 不返回 diff | 无法评测，也无法审查 |
| 把仓库文件全文打进 trace | 源码和密钥进入日志 |

## 自检

- [ ] 能画出从裸 loop 增加工作区、补丁、测试、session、压缩的顺序
- [ ] 能说明 `run_tests` 为什么不等于开放 shell
- [ ] 能列出三条必须失败且无副作用的安全测试

## 和主线、项目的关系

- 四类 runtime 里的位置：[Agent Framework](../11-agent-core/03-agent-frameworks.md)
- 两种 harness 名词：[agent-harness.md](./agent-harness.md)
- 可跑实现：[Project 7](../projects/07-coding-agent.md)
- 浏览器是另一类运行时：[browser-computer-use.md](./browser-computer-use.md)

## 导航

- 专题目录：[README](./README.md)
- 安全章：[Agent Security](../12-agent-production/03-security.md)
