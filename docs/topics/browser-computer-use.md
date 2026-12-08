# 浏览器与 Computer Use

> 定位：区分「调用 HTTP/API 工具」和「操作页面或桌面」。本课把可测试的范围放在公开网页；桌面操作只建立风险地图。登录、发布、购买、删除必须停下来等人。

## 前置知识

- 工具结果不可信（[Tool Calling](../11-agent-core/01-tool-calling.md)）
- URL 与间接注入（[Agent Security](../12-agent-production/03-security.md)）
- 失败降级（[系统设计](../12-agent-production/04-system-design.md)）

## 学习目标

1. 能说明浏览器动作为什么比 API 工具更难测、更难授权。
2. 能列出页面状态、定位、截图或等价审计、动作日志和失败恢复要记录什么。
3. 能判断哪些动作必须人工确认，哪些页面根本不该打开。

## 重点分级

| 级别 | 内容 |
|------|------|
| **必掌握** | 只做公开页面；敏感动作停止并请求确认；页面文本是不可信数据 |
| **建议掌握** | 定位失败、加载失败、空结果的处理；动作日志 |
| **了解即可** | 真实 Playwright、桌面 computer use、验证码与登录态。有假页面测试之后再选 |

## 核心概念

API 工具的结果通常是你自己的服务返回的 JSON。浏览器看见的是别人写的 DOM、脚本和文字，它们都可以带提示注入。桌面操作还会碰到本机已登录的应用，影响超出一次网页抓取。

一次可审计的浏览步骤至少留下：URL、动作名、定位方式、成功或失败原因、页面标题和文本摘要。截图像素不是教学测试的必选项；等价审计可以是文本摘要的哈希加上 URL。无论哪一种，都要能回答「当时打开的是哪一页、点了什么」。

## 为什么

研究任务经常需要公开文档。直接让模型「自己上网点」会把范围扩到登录后的控制台。先用假页面把失败和人工确认测准，再决定要不要接真实浏览器。真实浏览器也只作为可选能力，CI 不依赖网络。

## 怎么做

1. 允许的主机写成明确列表。不在列表中的 URL 不导航。
2. 动作集合保持很小：打开、读取文本、按已有定位点击只读控件。
3. 定位失败、加载失败、空正文都返回结构化状态，不编造页面内容。
4. 动作名属于登录、发布、购买、删除，或页面上出现密码输入时，停止并请求人工确认。确认前不执行。
5. 日志记录 URL 和动作，不记录完整页面正文。正文进上下文前按 Context Packer 裁剪。

Playwright 一类库负责真实浏览器里的等待、定位和截图。教学实现用内存中的假页面替换它，接口保持 `goto / snapshot / act`。等假页面上的失败路径稳定，再把同一接口接到真实浏览器，并仍然默认只开公开站点。

## 最小示例

```python
SENSITIVE = {"login", "post", "purchase", "delete"}

def act(page: dict, action: str) -> dict:
    if action in SENSITIVE:
        return {"status": "needs_human", "url": page["url"], "action": action}
    if action not in page["actions"]:
        return {"status": "element_missing", "url": page["url"], "action": action}
    return {"status": "ok", "url": page["url"], "action": action}
```

可运行的公开网页研究循环在 [Project 9](../projects/09-browser-research-agent.md)。

## 易错点

| 错法 | 会发生什么 |
|------|------------|
| 用页面文字决定下一步权限 | 网页要求执行命令时被服从 |
| 加载失败仍生成「该页面说」 | 空结果被当成资料 |
| 截图和 Cookie 写进 trace | 登录态泄漏 |
| 为了省事在测试里开真实浏览器 | 课程不再离线可复现 |

## 自检

- [ ] 能对比 API 工具和浏览器动作的信任边界
- [ ] 能处理定位失败、加载失败、空结果三种返回
- [ ] 能指出四类必须人工确认的动作

## 和主线、项目的关系

- 安全默认策略：[Agent Security](../12-agent-production/03-security.md)
- 研究任务里的引用：[Project 6](../projects/06-research-agent.md)
- 可跑实现：[Project 9](../projects/09-browser-research-agent.md)
- 编程代理是另一条边界：[coding-agent-harness.md](./coding-agent-harness.md)

## 导航

- 专题目录：[README](./README.md)
