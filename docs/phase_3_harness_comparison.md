# Phase 3 Harness 对照

本项目先完成 Session/Context 实现，再只读核对同级 deepseek-harness 仓库。核对 commit：4b399c39a6d1479cd84ca591b4d7c88e24d38a96。未复制实现、未运行其测试；以下事实仅覆盖已阅读入口。

## Session 持久化

事实：packages/session/session-persistence-sqlite/src/persistence.ts 中 SqliteSessionPersistence 构造 SqliteStore 与 LegacySessionMigration；start() 初始化 SQLite；acquireCreationLease() 获取 SessionWriteLease 并检查旧 JSONL 身份冲突；selected() 校验路由标记与数据库身份，publish() 发布路由文件。

它解决的不只是写一张消息表，还包含旧格式迁移、存储路由和创建锁。结构包含 SessionPersistenceSnapshot、SessionHeader 及写租约。推断：这些层次适合长期升级和多存储格式共存，但会增加学习版的维护成本。

本项目使用单 SQLite 库、两张表、带运行 ID 的条件更新和单调事件序号；无格式迁移、分段压缩或路由发布。值得借鉴的是先确定持久化身份与写入所有权，再允许运行；完整路由与迁移体系暂不引入。

## System Prompt 与 Context

事实：packages/core/system-prompt/src/index.ts 定义 PromptSection、AssembleContext 和 system-prompt/assemble 事件；section 提供 name、order、text、complete 等字段，并按 scope 组合。文件明确工具声明仍由 provider 拥有。

事实：packages/core/system-prompt/src/projection.ts 定义 CommittedSection、SectionAdmissions、sectionAdmissionsDefinition。apply() 遇到 compaction/summary 标记 needsRebuild，处理 system/message 时根据 reset、retired 和 source.sections 重建有效 section 集合。

推断：事件投影可以把“当前生效的提示”从持久化事实重建，适合插件动态注入；复杂度也显著高于单 Agent 的固定 system prompt。

本项目保留固定 system 前缀，将目标、约束、Memory 输入与历史组成每轮有界视图，不维护插件 section 注册表或持久化 prompt 投影。借鉴原始事件与请求视图分离；暂不实现多 scope 插件体系。本次阅读不证明 Harness 的完整 Token Budget 或工具 Schema 执行路径，相关能力不能由入口注释推断为已审计。
