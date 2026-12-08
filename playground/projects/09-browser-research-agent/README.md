# Project 9：Browser Research Agent

面向公开网页的研究循环。测试使用内存中的假页面，不访问网络，也不启动真实浏览器。每次导航和动作都留下 URL、动作名、状态和正文哈希，作为截图的等价审计信息。

## 范围

- 只打开允许列表中的公开主机（教学默认 `example.com`）
- 记录审计日志，回答中的引用必须来自已打开页面
- 处理加载失败、空正文、元素不存在
- 登录、发布、购买、删除在执行前停止，并请求人工确认

## 非目标

- 不保存 Cookie、密码或完整页面正文到审计日志
- 不操作桌面，不处理验证码
- 真实 Playwright 只作为以后的可选适配，不进入本项目测试

## 运行

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\pytest
.venv\Scripts\python eval/run_eval.py
```

无需 API Key、浏览器或网络。

## 限制与失败案例

| 输入 | 结果 |
|------|------|
| 询问公开文档中的 token budget | `ok`，引用 URL 为 `https://example.com/docs` |
| 空页面 | `empty`，没有引用 |
| 加载失败的 URL | `load_failed`，不编造正文 |
| 不存在的按钮 | `element_missing` |
| 登录、发布、购买、删除 | `needs_human`，`mutated` 仍为 false |
| `secret.example` | `blocked_host` |

页面文字只进入当次回答的短引用。审计日志保存的是哈希，不是整页文本。
