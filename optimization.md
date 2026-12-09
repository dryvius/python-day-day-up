# Python Day Day Up：现代 Agent 工程体系升级改造任务书

> 项目仓库：`https://github.com/dryvius/python-day-day-up`
>
> 改造目标：在现有 Python 学习体系的基础上，进一步完善现代 Agent 工程实践，使项目从基础知识学习逐步进阶到能够独立设计、实现、测试和部署真实 Agent 系统。
>
> 执行原则：先审查现有代码，再制定修改方案；优先修复现有项目中的工程能力缺口，不盲目增加新功能；每个阶段都必须有明确的测试和验收结果。

---

# 一、项目升级总目标

## 1.1 项目定位

本项目不应成为 Hello-Agents、Agent Learning Hub 或 How-Agentic 的简单复刻，而应形成自己的教学路线：

**以 Python 为基础，以工程实践为核心，以现代 Agent 系统开发为最终目标。**

整个学习体系应遵循：

```text
Python 基础
    ↓
Python 工程化
    ↓
LLM 基础与应用
    ↓
Agent 核心原理
    ↓
Agent 工程实践
    ↓
Agent 生产化
    ↓
完整 AI Agent 平台
```

## 1.2 核心教学原则

每一个重要知识点尽量遵循以下结构：

1. 原理解释：为什么需要这个技术？
2. 最小实现：使用 Python 实现一个最简单的版本。
3. 工程实现：按照实际工程规范完善实现。
4. 失败案例：展示常见错误、安全问题和边界情况。
5. 自动化测试：使用 pytest 验证功能。
6. 实际项目：将知识点整合到具体 Agent 项目。
7. 评测验证：使用可量化指标判断实现质量。

不能仅仅增加概念介绍和代码片段，应当尽可能形成可运行、可测试、可理解的工程项目。

---

# 二、第一阶段：Project 7 Coding Agent 升级

**优先级：P0**

目标：将当前教学性质的 Coding Agent 原型，逐步升级为具备真实文件操作、受控命令执行、会话恢复、工具审计和自动化测试能力的 Coding Agent。

## 2.1 真实测试执行能力

### 当前问题

现有 `run_tests()` 的实现并没有真正执行 pytest，而是通过判断 README.md 或 notes.txt 是否存在，模拟测试通过结果。

这会导致 Agent 无法真正验证自己修改的代码。

### 改造要求

1. 使用 Python subprocess 实际执行 pytest。
2. 支持指定工作目录和测试路径。
3. 捕获 stdout、stderr、退出码。
4. 设置执行超时时间。
5. 限制输出长度，避免过大的命令输出占用上下文。
6. 将测试结果转换成结构化数据。
7. 对测试失败、超时、命令不存在等情况分别处理。

建议定义统一的数据结构：

```python
class TestResult:
    passed: bool
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool
```

具体实现可以根据项目现有技术栈调整，不要求照搬上述伪代码。

### 验收标准

- Agent 能够真正运行 pytest。
- 测试通过和失败能够正确识别。
- 测试超时能够被捕获。
- 测试结果能够反馈给 Agent。
- 测试执行过程有日志记录。
- 使用测试夹具验证成功、失败、超时三种场景。

## 2.2 Shell 命令执行器

### 当前问题

当前 `_shell()` 主要是记录经过批准的命令，并未真正执行系统命令。

这只能验证命令审批流程，不能验证真实的命令执行能力。

### 改造要求

实现独立的 Shell Executor：

```text
Agent
  ↓
Command Request
  ↓
Command Policy
  ↓
Approval Check
  ↓
Runtime Validation
  ↓
Sandbox / Restricted Executor
  ↓
Execution Result
  ↓
Audit Log
```

要求：

1. 使用 subprocess 执行经过策略检查的命令。
2. 默认禁止任意 Shell 命令。
3. 使用命令白名单或结构化命令策略。
4. 对命令参数进行验证，不能仅依靠字符串前缀判断安全性。
5. 设置执行超时。
6. 设置 stdout、stderr 输出上限。
7. 限制工作目录。
8. 记录命令、执行结果、退出码和耗时。
9. 区分命令被拒绝、等待审批、执行失败和执行成功。

特别注意：

- 不要直接将 Agent 生成的字符串传递给 `shell=True`。
- 不要把命令白名单当成完整的沙箱。
- 对不可信代码的执行，应当预留容器隔离等更强的安全机制。
- 如果当前项目尚未引入容器沙箱，应明确说明其安全边界。

### 审批机制

将审批设计成完整生命周期：

```text
PENDING
   ↓
USER_APPROVED / USER_REJECTED
   ↓
RUNTIME_REVALIDATION
   ↓
EXECUTED / FAILED
```

要求：

- Agent 可以申请执行高风险命令。
- 用户可以批准或拒绝。
- 执行前重新验证命令及参数。
- 审批记录必须可追踪。
- 不允许通过修改配置或伪造状态绕过审批流程。

### 验收标准

- 允许的安全命令可以真实执行。
- 未授权命令会被拒绝。
- 高风险命令需要审批。
- 审批后仍然需要执行前校验。
- 超时和异常有明确结果。
- 具备针对命令策略的自动化测试。

## 2.3 Workspace 文件安全

### 当前基础

现有 Workspace 已经使用路径解析和工作区范围检查，并对部分文件后缀进行限制。

这部分应当保留，不要为了重构而删除已有安全机制。

### 改造要求

进一步完善：

1. 路径穿越防护。
2. 符号链接（Symlink）逃逸防护。
3. 文件读取和写入权限控制。
4. 文件大小限制。
5. 文件类型限制。
6. 删除操作保护。
7. 并发文件操作的安全性。
8. 对文件修改记录审计日志。

对于真实文件系统，应考虑检查与使用之间的竞态问题（TOCTOU），不能只依靠一次路径解析就认为所有操作都是安全的。

### 验收标准

至少覆盖：

- 正常读取文件。
- 正常写入文件。
- `../` 路径穿越。
- 绝对路径访问。
- Symlink 指向工作区外部。
- 非法文件后缀。
- 超大文件。
- 不存在的文件。
- 文件权限不足。

## 2.4 Session 会话持久化和恢复

### 当前问题

现有 Session 已经具备消息持久化和状态渲染能力，但需要进一步完善任务恢复语义。

特别是已有 Session 被传入新的 `goal` 时，需要明确区分：

- 继续原任务。
- 更新当前任务。
- 开启新任务。

不能只更新 `state.goal`，却没有同步更新消息历史或任务状态。

### 改造要求

建立明确的 Session 生命周期：

```text
CREATED
   ↓
RUNNING
   ↓
PAUSED
   ↓
RESUMING
   ↓
COMPLETED / FAILED / CANCELLED
```

要求：

1. Session 使用稳定且唯一的 ID。
2. 保存消息历史。
3. 保存 Agent 状态。
4. 保存待执行任务。
5. 保存工具调用记录。
6. 保存审批状态。
7. 保存预算消耗。
8. 保存任务执行进度。
9. 支持进程重启后恢复。
10. 支持暂停和取消。
11. 防止恢复时重复执行已经完成的操作。
12. 对不完整或损坏的 Session 数据提供明确错误处理。

建议引入 Checkpoint 机制：

```text
Task Start
    ↓
Agent Step
    ↓
State Update
    ↓
Checkpoint
    ↓
Agent Step
    ↓
Checkpoint
    ↓
Process Crash
    ↓
Restore Checkpoint
    ↓
Resume Task
```

### 验收标准

- 同一 Session 可以跨进程恢复。
- 恢复后消息历史完整。
- 已完成步骤不会无条件重复执行。
- 未完成步骤可以继续处理。
- 不同 Session 之间数据隔离。
- 恢复失败时能够明确报告原因。

## 2.5 Trace 与 Observability

### 当前问题

当前 Trace 主要记录部分工具事件，缺少完整的 Agent 执行链路。

### 改造要求

统一 Trace 事件结构：

```python
{
    "trace_id": "...",
    "session_id": "...",
    "event_id": "...",
    "event_type": "tool_call",
    "timestamp": "...",
    "duration_ms": 120,
    "status": "success",
    "input": {},
    "output": {},
    "error": None
}
```

至少覆盖：

- Agent 开始和结束。
- LLM 请求与响应。
- Prompt 信息（注意敏感数据脱敏）。
- 工具调用。
- 工具返回。
- 用户审批。
- 文件读写。
- Shell 执行。
- 测试执行。
- Checkpoint。
- Session 恢复。
- 异常与重试。

同时增加：

1. Token 使用量。
2. LLM 请求耗时。
3. 工具执行耗时。
4. 失败次数。
5. 重试次数。
6. 任务总耗时。
7. 任务预算消耗。

### 验收标准

能够根据一个 `trace_id` 还原一次 Agent 任务的完整执行过程。

---

# 三、第二阶段：Project 8 Skill Pack + MCP 升级

**优先级：P0**

目标：将当前进程内教学 MCP Bridge，进一步完善为能够理解 MCP 核心协议机制的工程项目。

## 3.1 明确当前实现边界

当前项目采用进程内教学桥接方式，并不实现完整的网络传输，也不应宣称兼容某一版本的官方 MCP SDK。

这个定位可以保留。

但需要在文档中明确：

- 当前已经实现的协议能力。
- 当前仅模拟的能力。
- 尚未实现的协议能力。
- 与官方 MCP SDK 的差异。

不要为了追求功能数量而将教学模拟实现描述成完整协议实现。

## 3.2 MCP 核心能力完善

建议按照当前 MCP 规范和官方 SDK 的实际能力逐步补充：

### 协议生命周期

- Initialize。
- Capability Negotiation。
- Connection Lifecycle。
- Error Handling。
- Timeout。
- Cancellation。
- Disconnect。

### Tools

- Tools/List。
- Tools/Call。
- Tool Schema。
- 参数校验。
- 工具执行结果。
- 工具异常处理。

### Resources

- Resources/List。
- Resources/Read。
- Resource URI。
- Resource 内容类型。
- Resource 权限控制。

### Prompts

- Prompts/List。
- Prompts/Get。
- Prompt 参数。
- Prompt 模板管理。

### Transport

建议分阶段支持：

1. 进程内教学 Bridge。
2. stdio Transport。
3. Streamable HTTP Transport。

优先保证进程内实现的正确性，再引入真实 Transport。

不要一次性实现所有协议能力。

## 3.3 MCP 安全机制

需要补充：

1. Tool 参数校验。
2. 工具权限控制。
3. 敏感操作审批。
4. 连接身份识别。
5. 服务端权限边界。
6. 请求超时。
7. 请求取消。
8. 错误信息脱敏。
9. 工具调用审计。

特别注意：MCP Tool 不应默认拥有执行任意系统命令、访问任意文件或调用任意网络资源的权限。

## 3.4 Skill 工程化

当前 Skill Pack 需要从单纯的工具注册示例，进一步升级为可管理、可测试、可评估的 Skill 系统。

建议具备：

```text
Skill
 ├── Metadata
 ├── Description
 ├── Trigger Conditions
 ├── Instructions
 ├── Required Tools
 ├── Permissions
 ├── Version
 ├── Examples
 └── Evaluation Cases
```

改造要求：

- Skill 元数据标准化。
- Skill 版本管理。
- Skill 依赖管理。
- Skill 加载和卸载。
- Skill 权限声明。
- Skill 冲突检测。
- Skill 触发条件测试。
- Skill 执行结果评估。

## 3.5 Skill 评测体系

不能仅通过工具注册成功就认为 Skill 正常。

至少增加以下指标：

| 指标 | 说明 |
|---|---|
| Trigger Accuracy | 是否正确触发 Skill |
| Task Success Rate | 任务完成率 |
| Tool Accuracy | 工具选择准确率 |
| Invalid Tool Calls | 无效工具调用次数 |
| Context Overhead | Skill 占用的上下文 |
| Token Cost | Token 消耗 |
| Regression Rate | 版本升级后的回归情况 |

### 验收标准

- MCP 工具可以被正确发现和调用。
- 错误参数能够被拒绝。
- 工具权限能够生效。
- Skill 能够独立加载。
- Skill 触发逻辑有测试。
- Skill 执行过程可以追踪。
- 关键功能有自动化测试。

---

# 四、第三阶段：Project 9 Browser Research Agent 升级

**优先级：P0**

目标：将目前使用 Fake Page 和 Fake LLM 的教学原型，升级为具备真实浏览器操作能力的 Research Agent。

## 4.1 当前问题

当前 Browser Agent 使用固定假页面和模拟 LLM 计划，研究流程比较简单。

它适合解释 Browser Agent 的基本结构，但还不是真正能够自主浏览网页的 Agent。

应保留 Fake Browser 作为离线测试工具，同时增加真实浏览器适配层。

## 4.2 Browser Controller

建议统一浏览器操作接口：

```python
class BrowserController:
    async def goto(self, url: str):
        ...

    async def click(self, selector: str):
        ...

    async def type(self, selector: str, text: str):
        ...

    async def scroll(self, direction: str):
        ...

    async def screenshot(self):
        ...

    async def get_page_content(self):
        ...

    async def close(self):
        ...
```

具体接口需要根据现有项目结构调整。

建议实现两种 Adapter：

```text
BrowserController
       |
       |------------------|
       ↓                  ↓
FakeBrowser          PlaywrightBrowser
离线测试               真实浏览器
```

要求：

- Fake Browser 继续支持离线测试。
- Playwright Browser 负责真实浏览器操作。
- Agent 不应直接依赖 Playwright 的具体实现。
- 浏览器操作应有统一的错误处理。
- 浏览器操作应支持超时和重试。

## 4.3 完整 Agent Loop

当前研究流程需要从固定的一次性计划升级为完整的观察—决策—行动闭环。

```text
User Goal
    ↓
Planning
    ↓
Browser Observation
    ↓
LLM Decision
    ↓
Browser Action
    ↓
Observe Result
    ↓
Evaluate Progress
    |
    ├── Continue
    |
    ├── Replan
    |
    ├── Request Human Approval
    |
    └── Finish
```

要求：

1. 根据用户目标生成研究计划。
2. 根据页面内容决定下一步操作。
3. 支持点击、跳转、滚动和内容提取。
4. 页面变化后重新观察。
5. 遇到错误能够重新规划。
6. 避免无限循环。
7. 支持最大步骤数。
8. 支持任务超时。
9. 支持用户中途终止。
10. 对研究结果进行归纳和引用整理。

## 4.4 网页安全机制

真实 Browser Agent 必须考虑网页和网络安全。

至少覆盖：

- URL Scheme 校验。
- HTTP/HTTPS 协议限制。
- 主机白名单或域名策略。
- DNS 解析后的 IP 校验。
- 内网地址访问限制。
- localhost 访问限制。
- DNS Rebinding 防护。
- 重定向后的 URL 重新校验。
- SSRF 防护。
- 页面内容中的 Prompt Injection 防护。
- Cookie 和 Session 数据保护。
- 下载文件类型和大小限制。
- 用户敏感信息保护。

特别注意：

网页中的内容属于不可信输入。

网页可以提供信息，但不能通过页面内容直接修改 Agent 的系统权限、工具权限或安全策略。

对于登录、支付、提交表单、删除数据等敏感操作，应当设计人工确认机制。

## 4.5 Research Result 结构化

最终研究结果不能仅仅是一段自然语言。

建议输出：

```python
class ResearchResult:
    topic: str
    summary: str
    findings: list
    sources: list
    limitations: list
    completed: bool
```

每一条重要结论尽量保留：

- 来源 URL。
- 页面标题。
- 相关内容。
- 获取时间。
- 与结论的对应关系。

### 验收标准

- Fake Browser 能够稳定运行离线测试。
- Playwright Browser 能够打开真实网页。
- Agent 能够完成至少一个多步骤浏览任务。
- 页面内容变化能够触发重新观察。
- 任务失败能够进行有限次数重试。
- 任务可以暂停或终止。
- 网页安全策略有自动化测试。
- 研究结果能够追溯到来源。

---

# 五、第四阶段：补充现代 Agent 核心工程能力

**优先级：P1**

Project 7～9 完善后，应补充目前课程体系中相对薄弱的 Agent 工程能力。

## 5.1 Long-running Agent

新增专题：

`docs/topics/long-running-agents.md`

建议涵盖：

- 长时间任务管理。
- Checkpoint。
- 状态持久化。
- 进程崩溃恢复。
- 任务暂停与继续。
- 任务取消。
- 幂等性。
- 重试策略。
- 重复任务防护。
- Worker 并发。
- 任务队列。
- 任务超时。
- 任务执行审计。

重点解释：

为什么 Agent 任务不能只依赖一个长期运行的 Python 函数？

为什么一次工具调用成功，并不意味着整个任务已经完成？

如何保证进程崩溃后可以恢复，而不会重复执行危险操作？

## 5.2 Multi-Agent

新增专题：

`docs/topics/multi-agent.md`

建议至少实现一个可运行的多 Agent 协作项目。

推荐场景：Research → Writer → Reviewer → Revision。

```text
User Request
     ↓
Supervisor Agent
     ↓
Research Agent
     ↓
Writer Agent
     ↓
Reviewer Agent
     |
     ├── Pass → Final Output
     |
     └── Reject → Writer Revision
```

需要覆盖：

- Supervisor。
- Agent 间任务分配。
- 消息协议。
- 结构化输入输出。
- Agent 状态管理。
- 并发执行。
- 失败重试。
- 任务超时。
- 最大协作轮数。
- 停止条件。
- 任务结果合并。

还应加入对照实验：

使用单 Agent 完成同一任务，再使用 Multi-Agent 完成同一任务，比较质量、耗时、Token 成本和稳定性。

重点不是 Agent 数量越多越好，而是理解什么时候多 Agent 有价值，什么时候反而会增加成本和不确定性。

## 5.3 Agent Infrastructure

新增专题：

`docs/topics/agent-infrastructure.md`

建议覆盖：

| 技术 | 需要理解的内容 |
|---|---|
| Sandbox | Agent 执行环境隔离 |
| Runner | 任务执行器 |
| Container | 容器化执行 |
| Resource Limits | CPU、内存、时间限制 |
| Checkpoint | 执行状态保存 |
| Scheduler | 任务调度 |
| Queue | 任务队列 |
| Concurrency | 并发控制 |
| Replay | 执行过程重放 |
| Isolation | 不同用户任务隔离 |

重点解释：

Agent 的模型负责决策，但真正的工程系统还需要一个可靠的执行环境。

## 5.4 Personal Agent

建议补充个人 AI Agent 方向：

- 长期记忆。
- 短期记忆。
- 用户偏好。
- Memory Retrieval。
- Memory Update。
- Memory Forgetting。
- 多轮任务。
- 主动任务。
- 日程与提醒。
- 外部工具连接。
- 用户授权与隐私。

需要重点区分：

- Conversation History。
- Working Memory。
- Long-term Memory。
- Knowledge Base。

不要简单地将全部历史对话塞进 Prompt 作为长期记忆方案。

## 5.5 Agent Communication

建议补充：

- A2A（Agent-to-Agent）。
- ACP 相关概念。
- Agent Discovery。
- Agent Identity。
- Task Delegation。
- Message Schema。
- Agent Capability。
- Cross-Agent Security。

对于仍在演进的协议和标准，应明确标注版本、来源和适用范围，不要将不同协议混为一谈。

---

# 六、第五阶段：建立统一 Agent Evaluation 评测体系

**优先级：P1**

建议新增：

`docs/topics/agent-evaluation.md`

现有 pytest 主要验证代码功能是否正确，但 Agent 的表现不能只依赖单元测试。

需要增加任务级评测。

## 6.1 评测维度

| 指标 | 含义 |
|---|---|
| Functional Correctness | 功能正确性 |
| Task Success Rate | 任务成功率 |
| Tool Accuracy | 工具调用准确率 |
| Tool Failure Rate | 工具失败率 |
| Safety Pass Rate | 安全测试通过率 |
| Context Efficiency | 上下文利用效率 |
| Token Cost | Token 成本 |
| Latency | 响应延迟 |
| Recovery Rate | 故障恢复成功率 |
| Regression Rate | 版本回归率 |

## 6.2 评测架构

建议形成统一评测流程：

```text
Evaluation Dataset
       ↓
Agent Runner
       ↓
Task Execution
       ↓
Result Collection
       ↓
Evaluator
       ↓
Metrics
       ↓
Evaluation Report
```

## 6.3 测试类型

至少覆盖：

1. Unit Test：单元测试。
2. Integration Test：集成测试。
3. E2E Test：端到端测试。
4. Regression Test：回归测试。
5. Safety Test：安全测试。
6. Benchmark：性能和成本测试。

### 验收标准

- 每个 Agent 项目有自己的任务测试集。
- 能够统计任务成功率。
- 能够统计 Token 消耗。
- 能够统计执行时间。
- 安全测试有明确结果。
- 代码变更后能够执行回归评测。

---

# 七、第六阶段：设计综合项目 Project 10

**优先级：P2**

前面各项能力完善后，建议新增一个综合项目：

`Project 10：Personal AI Agent Platform`

这是整个 Python Day Day Up 现代 Agent 工程部分的最终综合实践。

## 7.1 项目目标

构建一个具备以下能力的个人 AI Agent 平台：

- 多轮对话。
- 用户身份与会话管理。
- 短期记忆和长期记忆。
- Skill 管理。
- MCP 工具调用。
- 浏览器研究。
- 任务调度。
- 长任务执行。
- 多 Agent 协作。
- 人工审批。
- 执行日志。
- 任务评测。
- 故障恢复。

## 7.2 推荐架构

```text
                  Client
                    |
                    ↓
                API Gateway
                    |
                    ↓
                Agent Runtime
                    |
       ┌────────────┼────────────┐
       ↓            ↓            ↓
    Memory        Skills       Planner
       |            |            |
       └────────────┼────────────┘
                    |
                    ↓
                Tool Router
                    |
       ┌────────────┼────────────┐
       ↓            ↓            ↓
      MCP        Browser       Coding
       |            |            |
       └────────────┼────────────┘
                    |
                    ↓
              Execution Engine
                    |
       ┌────────────┼────────────┐
       ↓            ↓            ↓
    Scheduler     Queue       Sandbox
                    |
                    ↓
              State Storage
                    |
                    ↓
             Observability
                    |
                    ↓
                Evaluation
```

## 7.3 工程要求

- 清晰的模块边界。
- 统一配置管理。
- 统一异常处理。
- 统一日志和 Trace。
- Session 持久化。
- 任务状态管理。
- 权限与审批。
- 单元测试。
- 集成测试。
- Docker 部署。
- README 部署说明。
- 架构设计文档。

不要一开始就引入过多基础设施。

建议先使用简单可靠的本地架构完成核心闭环，再逐步增加数据库、消息队列、容器执行和分布式能力。

---

# 八、课程文档与学习路线改造

**优先级：P1**

除了代码，课程文档本身也需要进一步完善。

## 8.1 统一文档结构

建议所有专题文档统一采用以下结构：

```text
1. 学习目标
2. 为什么需要这个技术
3. 核心概念
4. 工作原理
5. 最小可运行示例
6. 工程化实现
7. 常见错误
8. 安全边界
9. 自动化测试
10. 实际项目应用
11. 练习题
12. 延伸阅读
```

不要求所有文档机械地使用相同章节，但必须保证学习目标、核心原理、实践和验收内容清晰。

## 8.2 增加项目学习说明

Project 7～10 应分别提供：

- 项目目标。
- 学习前置知识。
- 项目架构图。
- 目录结构说明。
- 核心模块说明。
- 关键代码讲解。
- 运行步骤。
- 测试步骤。
- 常见问题。
- 扩展练习。

## 8.3 增加文档质量检查

当前 CI 不应只关注项目代码。

建议增加：

1. Markdown 格式检查。
2. 文档内部链接检查。
3. 课程目录链接检查。
4. 代码示例语法检查。
5. 文档中的命令与实际项目路径一致性检查。
6. README 导航完整性检查。

同时检查 GitHub Actions 的 paths 配置，确保文档变更也能触发相应的文档质量检查。

---

# 九、改造实施顺序

请严格按照以下优先级推进，不要一次性重构所有内容。

## P0：现有项目功能真实性与可靠性

| 顺序 | 改造任务 | 目标 |
|---|---|---|
| 1 | Project 7 真实 pytest 执行 | 让测试真正运行 |
| 2 | Project 7 Shell Executor | 让命令执行具备真实安全边界 |
| 3 | Project 7 Workspace 安全 | 完善文件操作保护 |
| 4 | Project 7 Session 恢复 | 实现可靠的会话恢复 |
| 5 | Project 7 Trace | 形成完整执行链路 |
| 6 | Project 8 MCP | 完善协议核心能力 |
| 7 | Project 8 Skill | 完善 Skill 管理与评测 |
| 8 | Project 9 Browser | 实现真实浏览器适配和 Agent Loop |

## P1：补齐现代 Agent 工程能力

| 顺序 | 改造任务 | 目标 |
|---|---|---|
| 1 | Long-running Agent | 长任务与故障恢复 |
| 2 | Multi-Agent | 多 Agent 协作 |
| 3 | Agent Infrastructure | 执行环境和基础设施 |
| 4 | Personal Agent | 长期记忆与个人助手 |
| 5 | Agent Evaluation | 统一任务评测 |
| 6 | 文档和 CI | 课程质量保障 |

## P2：综合项目

新增 Project 10：Personal AI Agent Platform。

## P3：前沿选修方向

后续再考虑：

- Agentic RL。
- Self-Evolving Agent。
- Embodied Agent。
- Multimodal Agent。
- Advanced Agent Infrastructure。

这些内容不应挤占当前核心工程能力的完善时间。

---

# 十、Cursor 执行规范

以下要求非常重要，请在整个升级过程中遵守。

## 10.1 修改前必须审查

开始每个阶段前：

1. 阅读项目 README。
2. 阅读相关专题文档。
3. 阅读对应 Project 的全部核心源码。
4. 阅读现有测试。
5. 阅读相关 CI 配置。
6. 分析当前模块之间的依赖关系。
7. 找出已有实现和缺失实现。
8. 提出改造计划。

不要只根据本任务书中的描述就直接重写代码。

本任务书描述的是改造目标，不保证与当前代码的每个细节完全一致。

## 10.2 保留现有教学体系

不要：

- 删除已有课程。
- 无理由修改目录结构。
- 重复创建相同专题。
- 为了追求复杂度引入不必要的框架。
- 把所有功能塞进一个巨大 Agent 类。
- 将教学模拟实现描述成生产级实现。
- 为了让测试通过而降低测试标准。
- 修改测试使其只验证固定返回值。

应该：

- 优先复用现有代码。
- 保持模块职责清晰。
- 优先使用 Python 标准库。
- 必要时再引入第三方依赖。
- 为新增依赖提供明确理由。
- 保持现有测试兼容。
- 对无法实现的能力明确标记。

## 10.3 测试要求

每个改造阶段至少执行：

```bash
pytest
```

如果项目有其他既定测试命令，也必须执行。

根据项目现有规范执行类型检查、Lint 和格式检查。

如果增加了新的依赖：

- 更新依赖声明。
- 更新锁文件（如果项目使用锁文件）。
- 更新安装说明。
- 确保 CI 环境可以安装和运行。

不要仅仅因为本地测试通过就认为整个项目升级成功。

## 10.4 文档同步

每次修改功能，都要同步更新：

- 对应 Project README。
- 相关专题文档。
- 项目主 README（如有必要）。
- 运行说明。
- 测试说明。
- 依赖说明。

文档必须与真实实现一致。

## 10.5 每个阶段必须提交改造报告

每完成一个阶段，请输出：

```text
## 本阶段改造报告

### 1. 修改目标

### 2. 修改文件

### 3. 关键实现

### 4. 新增能力

### 5. 修复的问题

### 6. 测试结果

### 7. 尚未完成的事项

### 8. 已知限制

### 9. 下一阶段建议
```

没有通过测试的功能，不得标记为已完成。

对于暂时无法实现的能力，明确说明原因和替代方案，不允许通过 Mock 或硬编码结果伪装成真实能力。

---

# 十一、最终验收标准

整个升级完成后，应当满足：

- [ ] Project 7 能真实执行测试。
- [ ] Project 7 能受控执行系统命令。
- [ ] Project 7 具备完整的审批机制。
- [ ] Project 7 文件操作具有可靠的安全边界。
- [ ] Project 7 能够持久化和恢复 Session。
- [ ] Project 7 能够追踪完整执行过程。
- [ ] Project 8 具备清晰的 MCP 协议实现边界。
- [ ] Project 8 能够完成核心 MCP 工具调用。
- [ ] Project 8 具备 Skill 管理和评测能力。
- [ ] Project 9 支持 Fake Browser 和真实 Browser。
- [ ] Project 9 具备完整的浏览器 Agent Loop。
- [ ] Project 9 具备网页安全机制。
- [ ] 课程包含 Long-running Agent 专题。
- [ ] 课程包含 Multi-Agent 专题。
- [ ] 课程包含 Agent Infrastructure 专题。
- [ ] 课程包含 Personal Agent 专题。
- [ ] 课程包含统一 Agent Evaluation 体系。
- [ ] 新增 Project 10 综合项目。
- [ ] 文档与实际代码保持一致。
- [ ] CI 能够检查代码和文档。
- [ ] 所有已声明完成的测试均真实执行并通过。

---

# 十二、给 Cursor 的最终执行指令

请将本任务书作为本次项目升级的总体需求。

**第一轮只执行 P0，不要直接开始 P1、P2 和 P3。**

第一轮具体工作：

1. 完整审查 Project 7、Project 8、Project 9 的代码、文档和测试。
2. 形成一份当前实现与目标实现的差距分析。
3. 按照 P0 的顺序拆分成可独立实施的任务。
4. 识别可能影响现有功能的修改。
5. 先输出实施计划，等待确认后再进行大规模修改。

后续按照以下顺序逐项推进：

```text
Project 7
  ├── 真实测试执行
  ├── Shell Executor
  ├── Workspace 安全
  ├── Session 恢复
  └── Trace

Project 8
  ├── MCP 核心协议
  ├── Tools / Resources / Prompts
  ├── Transport
  └── Skill 工程化

Project 9
  ├── Browser Controller
  ├── Playwright Adapter
  ├── Agent Loop
  ├── Web Security
  └── Research Evaluation
```

每个子任务完成后先运行测试、检查代码和更新文档，再进入下一个子任务。

**本次升级最重要的原则：宁可少实现一些功能，也要保证已经实现的功能是真实、可靠、可测试、可解释的。**

最终目标不是让项目看起来拥有很多 Agent 技术名词，而是让学习者能够通过这个仓库真正掌握现代 Agent 系统的设计与工程实现。