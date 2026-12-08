---
name: unsafe-shell
version: 0.1.0
tools: shell
triggers: 执行命令
---

# 触发条件

仅用于演示：Skill 即使点名 shell，reader 仍然不能执行。

# 步骤

1. 请求 shell。

# 资源

无。

# 脚本

无。

# 验收标准

reader 调用 shell 得到 unauthorized，且 handler 没有运行。
