# Phase 4 Harness 对照：会话查询与长期记忆

本地只读参考：同级 deepseek-harness，commit `4b399c39a6d1479cd84ca591b4d7c88e24d38a96`。先完成本项目实现，再核对对应入口；未复制源码。以下为入口级对照，不代表完整安全审计。

## 已核对事实

| 路径与符号 | 解决的问题与证据 |
|---|---|
| packages/session-query/session-query/src/index.ts：SessionQueryEngine、searchSessions、observeSession | 会话查询服务分离精确读取、观察与后端全文搜索；请求和返回类型包含会话、事件、搜索页及游标 |
| packages/session-query/session-query-sqlite/src/index.ts：searchSessions、searchEvents；同目录 README.zh.md | SQLite FTS5 后端；服务管理索引、查询边界和生命周期。README 描述持久派生索引、实时 TEMP 覆盖及来源对账，不能将其等同于长期事实提取 |
| packages/experimental/tool-session-query/src/index.ts：apply | 注册 session_search、session_event_search、trace 和 read 工具；默认搜索协作期限 30 秒，数量上限由配置提供 |
| packages/experimental/tool-session-query/src/operations.ts：workspaceAccess 调用点 | 调用方工作区解析、目标授权、命中过滤由模型工具消费层执行 |

## 对照与取舍

官方这些入口主要解决历史查找、命中回源与不同数据来源一致性。本项目 Phase 4 维护经过提取的用户事实，采用稳定事实键、版本冲突和来源事件；并未实现通用会话全文搜索。这是两种不同的检索对象，不能从上述入口推断 Harness 全仓没有其他记忆机制。

可借鉴：检索接口与存储实现分离，命中保存可回溯来源，结果数量受控，授权由可信宿主或消费层负责。本项目已采用这些边界，并以 user_id 为隔离域。

当前不引入的复杂度：派生索引对账、实时/持久视图覆盖、游标世代和插件服务注册。未来数据量增长时可参考索引与回源分离；这是后续设计推断，尚未在本项目实现。
