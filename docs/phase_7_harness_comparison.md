# Phase 7 Harness 对照

本项目首先解决来源持久化、阅读记录与报告引用的可验证关系。独立实现后，对照本地 deepseek-harness，commit `4b399c39a6d1479cd84ca591b4d7c88e24d38a96`。未复制其实现；以下事实只针对实际阅读的文件，不推断整个产品能力。

| 本项目问题 | 已核对的 Harness 代码事实 | 本项目选择 |
|---|---|---|
| 模型工具与服务商耦合 | packages/web/tool-web/src/search.ts 注释及实现通过 ctx.web 获取结果；parseSearchArgs 检查空查询、数量并去重 | SearchProvider 协议与 BraveSearch 分开；ResearchTools 注册参数契约 |
| 搜索输出膨胀 | search.ts 定义 WEB_SEARCH_MAX_RESULTS=10、WEB_SEARCH_SUMMARY_MAX_CHARS=800，formatSearchOutput 添加 EXTERNAL_WEB_CONTENT_NOTICE | 限定搜索数量与摘要长度；摘要仅发现，不进入引用证据库 |
| 抓取与超时归属 | packages/web/tool-web/src/fetch.ts 的 parseFetchArgs 校验 URL；文件说明超时来自部署配置，检索委托 ctx.web | 超时与工具策略由宿主固定；模型不能提交超时预算 |
| 正文提取 | fetch.ts 使用 Turndown 与 GFM，移除多类不可见节点并处理表格 | 最小 HTMLParser 提取可读文本；不承诺复杂网页正文质量和表格保真 |

推断：两者均将工具契约与底层提供商分离，便于替换和测试。但本次阅读的两个文件不足以证明 Harness 的跨进程来源存储、引用语义校验或整个 Research Agent 架构，不作相等或优劣结论。
