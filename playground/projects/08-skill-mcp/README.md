# Project 8：Skill Pack + MCP

一个可复用的 Skill 包，加上进程内的 MCP 教学桥接。Skill 只声明步骤和允许的工具；Tool registry 执行；MCP client/server 负责 `tools/list` 与 `tools/call`。授权始终在 registry，模型参数里的 `role` 会被丢掉。

## 范围

- `skills/summarize/SKILL.md`：触发条件、步骤、资源、脚本、验收标准、版本
- 进程内 JSON-RPC 形状的 MCP client/server
- 角色 ACL、Skill 允许名单、调用预算、smoke test

## 非目标

- 不是某一版官方 MCP SDK 的完整实现，没有 Streamable HTTP
- Skill 不能自行执行命令或绕过 registry
- 不连接第三方 MCP server

## 运行

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\python eval/run_eval.py
```

无需 API Key 或网络。

## 测试分层

`.[dev]` 只有 pytest。`httpx` 在可选 extra `live` 里，默认安装和 CI 都不会装它。

`pytest` 默认带 `-m "not live"`。`tests/live/` 里的可选依赖导入写在测试函数体内，并用 `pytest.importorskip`。没安装 `live` 时，收集阶段不会因为缺少 httpx 而失败。

单独查看 live 用例时使用：

```bash
pytest -o addopts= -m live
```

没有设置 `LLM_LIVE_TESTS=1` 时，这条命令不会访问真实模型。它只会在本机已安装 httpx 时用 MockTransport 检查适配器。

## 模型接口

`FakeLLM` 实现 `ModelProvider`。`complete(messages, tools)` 仍返回原来的 assistant 消息。选工具时只看用户目标，不看 system 消息里的 Skill 正文。成功调用后，`last_meta.usage` 按大约 4 个字符记 1 个 token，并且 `estimated` 为 true。这是估算，不是供应商账单。

选中 Skill 后，系统消息先写 `skill 名称@版本`，再附上正文，并标明正文不能扩大工具权限、角色 ACL 或跳过批准。最终回答来自工具结果里的 preview。正文里出现 shell 或「命令」也不会改走 shell。

消息不是列表，或某一条没有 `role`，会抛出 `ConfigurationError`，路由不会执行。返回值不是带正文或工具调用的 assistant 消息时，抛出 `ProviderError`。

`OpenAICompatibleProvider` 是同步的 OpenAI 兼容客户端。密钥、地址和模型来自构造参数，或环境变量 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`。缺任何一项时抛出 `ConfigurationError`，不会发请求。超时、429 和 5xx 会有限次重试；401 不重试。接口返回的 usage 记为 `estimated=false`。没有 usage 时才退回字符估算。异常文本不包含密钥。

Agent 循环仍然默认使用 `FakeLLM`。默认测试用内存传输覆盖重试和解析，不打开网络。真实请求还要 `LLM_LIVE_TESTS=1`。

## 限制与失败案例

| 输入 | 结果 |
|------|------|
| 「请总结 note.txt」 | 选用 summarize 1.0.0，只调用 `read_file` 1.2.0 |
| Skill 未列出的 shell | `skill_forbids_tool`，handler 不运行 |
| Skill 列出 shell，但角色是 reader | `unauthorized`，handler 不运行 |
| 调用预算为 0 | `budget_exceeded` |
| 参数里自称 `role=admin` | 仍按宿主设定的 reader 判断 |
| JSON-RPC 的 `params.role=admin` | 服务端忽略，连接角色仍是 reader |
| `read_file` 缺少 `path` 或类型不对 | `invalid_arguments`，handler 不运行 |
| Skill 声明了 `permissions: shell`，角色仍是 reader | `unauthorized`，handler 不运行 |
| `requires` 的 Skill 还没加载 | `StateError`，代码 `missing_skill_dependency`，不会登记 |
| 两个 Skill 的触发词重叠 | `select` 仍返回先加载的那个，冲突另记在 `conflicts()` |

smoke test 同时检查 Skill 声明的工具已注册，以及 reader 不能调用 shell。

## 教学用的资源和提示

`resources/list` 与 `resources/read` 只暴露 `fixtures/`。路径检查和 `read_file` 是同一套：`fixtures/../` 和没有 `fixtures/` 前缀的 URI 都会得到 `path_outside_workspace`。

`prompts/list` 与 `prompts/get` 返回已登记 Skill 的正文和调用参数。这是进程内的教学注册表，不是官方 Prompt 能力，也不表示兼容某一版 MCP SDK。未知方法仍然返回 `-32601`。

## stdio

`python -m skill_mcp.stdio` 按一行一条 JSON 收发，方法和进程内 `handle()` 相同。官方 stdio 常用的 Content-Length 头没有实现。

角色只来自宿主启动时的环境变量 `SKILL_MCP_ROLE`，取值是 `reader`、`editor` 或 `admin`。没设置或值无法识别时按 `reader`。对端写在消息里的 `role` 无效。

## 能力对照

| 能力 | 状态 |
|------|------|
| `tools/list`、`tools/call`、参数 schema、角色 ACL | 已实现。进程内和 stdio 走同一套 |
| `resources/list`、`resources/read` | 已实现。只读 `fixtures/`，返回 preview 文本 |
| `prompts/list`、`prompts/get` | 已实现。教学注册表，参数只有 `goal` |
| 一行一条 JSON 的 stdio | 已实现。角色来自宿主启动配置 |
| 资源的 MIME、订阅，以及 Prompt 模板 | 未实现。上面两项只是固定形状的教学返回值 |
| `initialize`、能力协商、取消、超时、断线通知 | 未实现 |
| Streamable HTTP | 未实现 |
| 官方 MCP SDK，以及带 Content-Length 的 stdio | 未实现，不兼容 |

## 评测

`python eval/run_eval.py` 仍报告通过率。另外记录触发是否命中期望 Skill、实际工具是否正确、没有进入 handler 的无效调用次数，以及注入正文的字符数。走 FakeLLM 的用例带 `usage.estimated=true`。这是字符估算，不是供应商账单。没有调用模型的用例不填 usage。

baseline 里这些汇总数不能变差。通过率不能低于 1.0。新用例先单独跑通，再 `--write-baseline`。
