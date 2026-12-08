# 模块 09-ai-llm：AI / LLM 基础与认知地图

> 状态：`五章正文与练习已全部完成` · 建议周期：2.5～3.5 周

## 模块目标

对现阶段 AI 发展与常用名词建立较深入认知，并能调用 LLM。

## 为什么现在学

Agent 建立在 LLM 能力之上；先统一术语与心智模型，再进入 RAG / Tool / Agent，学习效率更高。

## 章节目录

1. [AI 发展脉络与名词词典](./01-ai-landscape-glossary.md) · [练习](../../exercises/09-ai-llm/01-ai-landscape-glossary.md)
2. [LLM API 实战](./02-llm-api.md) · [练习](../../exercises/09-ai-llm/02-llm-api.md)
3. [Prompt Engineering](./03-prompt-engineering.md) · [练习](../../exercises/09-ai-llm/03-prompt-engineering.md)
4. [Structured Output](./04-structured-output.md) · [练习](../../exercises/09-ai-llm/04-structured-output.md)
5. [Context Packer：上下文工程基础](./05-context-packer.md) · [练习](../../exercises/09-ai-llm/05-context-packer.md)

## 建议学习方式

1. 第一章先建立词典，避免后面被名词淹没（每章保留知识地图骨架；知识点按「为什么 → 怎么写/理解 → 跑一下 → 易错点」推进）
2. API 章用 FakeClient / EchoLLM 也能完成主线；有 Key 再打真调用
3. 提示词请版本化进文件，不要只活在聊天记录里
4. 结构化输出是 Tool Calling 的桥，务必做通 Pydantic 校验；先自己写再对照文档
5. 用 Context Packer 把来源优先级与截断从路由/Agent 中抽成可测试契约

## 模块自检

- [ ] 能讲清 Token、上下文窗口、预训练/微调/推理
- [ ] 能封装 Chat 调用并处理重试边界
- [ ] 能写出可维护的 system/few-shot 模板
- [ ] 能把模型输出可靠解析为 Pydantic 模型
- [ ] 能按优先级和预算装配 system、历史、Memory、RAG 与工具结果
- [ ] （建议）能说明压缩触发条件，以及如何用同一题集检查压缩后有没有退化

## 导航

- 返回总览：[../../README.md](../../README.md)
- 上一模块：[部署、运维与软件架构](../08-devops-architecture/README.md)
- 下一模块：[Embedding 与 RAG](../10-rag/README.md)
