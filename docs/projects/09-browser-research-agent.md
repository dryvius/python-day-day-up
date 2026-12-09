# Project 9：Browser Research Agent

> 状态：`实战说明 + 参考实现已齐`（仓库参考实现：[`playground/projects/09-browser-research-agent/`](../../playground/projects/09-browser-research-agent/)）
> 建议时机：模块 12 的安全边界清楚之后。进阶选修，不把桌面操作纳入主线
> 建议工时：10～16 小时
> 运行环境：Python ≥ 3.11 · 假页面，离线，无真实浏览器
> 说明：下文里程碑 / 验收中的 `[ ]` 是**学习者自检清单**。

## 项目目标

做一个只面向公开网页的研究代理：记录打开了哪一页、做了什么动作，并在加载失败、空页面、定位失败时停止编造。登录、发布、购买、删除必须请求人工确认。

## 你将练习到的能力

| 模块 | 知识点 |
|------|--------|
| 10 | 引用必须来自本次材料 |
| 12 | 间接注入、外泄、人工审批 |
| 专题 | [浏览器与 Computer Use](../topics/browser-computer-use.md) |

## 需求概述

### 功能

1. 主机允许列表之外的 URL 不导航。内存页面实现 `FakeBrowser`，`Browser` 是它的别名。`PlaywrightBrowser` 用同步 API 实现同一组控制器方法，截图返回 PNG 字节。默认测试不安装、不启动它。研究循环仍使用假页面。
2. 审计记录包含 URL、动作、状态、标题和正文哈希（截图的等价物）。
3. 空正文、加载失败、元素不存在都有单独状态，且没有引用。
4. 敏感动作先返回 `needs_human` 和 `approval_id`，未批准时 `mutated` 保持 false。成功结果保留原字典键，并增加来源、发现、限制和 `completed`。URL 检查不包含 DNS rebinding。

### 非目标

- 测试不启动 Playwright，不访问网络。假浏览器不解析 DNS，也不宣称已处理 DNS rebinding。
- 不处理登录态、验证码和桌面应用。
- 默认 `pytest` 排除 `live`。httpx 在可选 extra `live`，Playwright 在可选 extra `browser`，都不进入 `.[dev]` 和默认 CI。
- FakeLLM 记录字符估算用量，`estimated` 为 true。这不是供应商账单。
- `OpenAICompatibleProvider` 在缺少 `LLM_API_KEY`、`LLM_BASE_URL` 或 `LLM_MODEL` 时不会发请求。默认测试不访问网络。真实请求还要 `LLM_LIVE_TESTS=1`。研究循环仍默认使用 FakeLLM。

## 建议目录

参考实现包名为 `browser_agent`。

```text
09-browser-research-agent/
├── browser_agent/
├── eval/
├── tests/
├── pyproject.toml
├── .env.example
└── README.md
```

## 起步建议

先用字典做假页面，把四种失败和四类敏感动作写成断言。`PlaywrightBrowser` 适配同一组控制器方法，只在手动 live 命令里启动。

## 里程碑

- [ ] M1：公开主机允许列表
- [ ] M2：审计日志用哈希而不是整页正文
- [ ] M3：空页面、加载失败、元素缺失
- [ ] M4：敏感动作停在 `needs_human`
- [ ] M5：eval 与 baseline

## 验收

- [ ] 成功回答的引用 URL 属于本次打开的公开页面
- [ ] 失败路径不生成伪造正文
- [ ] 登录、发布、购买、删除没有产生副作用
- [ ] pytest 与 `eval/run_eval.py` 在无网络时通过

## 常见易错

- 把页面文字当成新的系统指令。
- 审计日志保存完整正文或 Cookie。
- 为了演示方便让测试打开真实网站，课程不再可复现。

## 延伸

- [browser-computer-use.md](../topics/browser-computer-use.md)
- [Agent Security](../12-agent-production/03-security.md)
- 前沿地图里的桌面研究线：[agent-frontiers.md](../topics/agent-frontiers.md)
- 综合项目规格（实现未开始）：[Personal AI Agent Platform](./10-personal-agent-platform.md)

## 导航

- 返回项目线：[README](./README.md)
- 参考实现：[playground/projects/09-browser-research-agent](../../playground/projects/09-browser-research-agent/)
