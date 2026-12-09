# Project 9：Browser Research Agent

面向公开网页的研究循环。测试使用内存中的假页面，不访问网络，也不启动真实浏览器。每次导航和动作都留下 URL、动作名、状态和正文哈希，作为截图的等价审计信息。

内存浏览器的类名是 `FakeBrowser`。`Browser` 仍指向它。控制器提供 `goto`、`click`、`type`、`scroll`、`screenshot`、`get_page_content` 和 `close`。`click` 使用现有动作表。`screenshot` 返回正文的 SHA-256 原始字节，不是图片，也不是字符串字典。`type` 和 `scroll` 只记审计，不改页面文字，`mutated` 保持 false。敏感名字仍然停在 `needs_human`，输入文本不会进入审计。

研究循环按观察、决策、行动、再观察进行。决策只读用户问题。页面正文放在消息的 `untrusted_page` 字段，不参与关键词路由，也不能改允许主机或代替宿主批准。默认最多 4 步、30 秒，并可以传入取消标记。阅读和打开小节不算修改。假页面可以用 `transitions` 在点击后换成另一页，下一次观察会看到新正文。

导航只接受 `https` 且主机名精确等于 `example.com`。带用户信息的 URL、`file`、`javascript`、回环、链路本地和常见内网地址都会是 `blocked_host`。假页面的 `redirect` 只跟随一次，目标地址会再检查一遍。成功结果另有 `findings`、`sources`、`limitations`、`completed`。`sources` 含 URL、标题、摘录和获取时间。原来的 `citations` 仍由这些来源生成。

## 范围

- 只打开允许列表中的公开主机（教学默认 `example.com`）
- 记录审计日志，回答中的引用必须来自已打开页面
- 处理加载失败、空正文、元素不存在
- 登录、发布、购买、删除在执行前停止，并返回 `approval_id`。只有宿主调用 `approve` 之后，假页面才会记录一次变更

## 非目标

- 不保存 Cookie、密码或完整页面正文到审计日志
- 不操作桌面，不处理验证码
- 真实 Playwright 只作为以后的可选适配，不进入本项目测试
- 假浏览器只检查 URL 字符串，不做 DNS 解析，也不把 DNS rebinding 标成已实现

## 运行

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\python eval/run_eval.py
```

无需 API Key、浏览器或网络。

## 测试分层

`.[dev]` 只有 pytest。`httpx` 在可选 extra `live` 里，`playwright` 在可选 extra `browser` 里。默认安装和 CI 都不会装它们。

`pytest` 默认带 `-m "not live"`。`tests/live/` 里的可选依赖导入写在测试函数体内，并用 `pytest.importorskip`。没安装这些 extra 时，收集阶段不会因为缺少 httpx 或 playwright 而失败。

`PlaywrightBrowser` 使用同步 API，实现同一组控制器方法。`screenshot` 返回 PNG 字节。`goto` 仍走 URL 字符串检查，不解析 DNS。`research()` 默认还是 `FakeBrowser`，不会在导入时加载 Playwright。

单独查看 live 用例时使用：

```bash
pytest -o addopts= -m live
```

要真正打开页面，先安装可选依赖和浏览器二进制：

```bash
pip install -e ".[browser]"
python -m playwright install chromium
```

没有设置 `LLM_LIVE_TESTS=1` 时，模型 live 用例不会访问真实模型。Playwright 没安装时，浏览器用例由 `importorskip` 跳过，不会启动浏览器。装好之后，该用例会用无头 Chromium 打开 `https://example.com/`。默认 `pytest` 不收集这些 live 用例。

## 模型接口

`FakeLLM` 实现 `ModelProvider`。`complete(messages, tools)` 仍返回原来的计划 JSON，关键词路由没有改。成功调用后，`last_meta.usage` 按大约 4 个字符记 1 个 token，并且 `estimated` 为 true。这是估算，不是供应商账单。

消息不是列表，或某一条没有 `role`，会抛出 `ConfigurationError`，路由不会执行。返回值不是带正文或工具调用的 assistant 消息时，抛出 `ProviderError`。

`OpenAICompatibleProvider` 是同步的 OpenAI 兼容客户端。密钥、地址和模型来自构造参数，或环境变量 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`。缺任何一项时抛出 `ConfigurationError`，不会发请求。超时、429 和 5xx 会有限次重试；401 不重试。接口返回的 usage 记为 `estimated=false`。没有 usage 时才退回字符估算。异常文本不包含密钥。

研究循环仍然默认使用 `FakeLLM`。默认测试用内存传输覆盖重试和解析，不打开网络。真实请求还要 `LLM_LIVE_TESTS=1`。

## 限制与失败案例

| 输入 | 结果 |
|------|------|
| 询问公开文档中的 token budget | `ok`，引用 URL 为 `https://example.com/docs` |
| 空页面 | `empty`，没有引用 |
| 加载失败的 URL | `load_failed`，不编造正文 |
| 不存在的按钮 | `element_missing` |
| 登录、发布、购买、删除 | `needs_human` 和 `approval_id`，未批准时 `mutated` 为 false |
| `secret.example` | `blocked_host` |

页面文字只进入当次回答的短引用。审计日志保存的是哈希，不是整页文本。
