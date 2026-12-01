# Phase 3：Session 与 Context Management

2026-12-01：用户确认设计并授权开发、提交和推送独立分支 phase-3-session-context。

## 问题与边界

原 Loop 每次从 system/user 开始，无法延续对话；直接无限追加历史又会超出模型窗口。本阶段将原始事件与模型输入分开：Session 保存事实，Context 每轮生成有界视图。Memory 检索、Planner、Checkpoint 和工具恢复仍属于后续阶段。

新增 SQLAlchemy（>=2,<3）处理 SQLite 连接和短事务，不引入 Agent 框架。SQLite 文件由宿主指定；构造 Repository 时才建表，导入模块不产生 IO。close() 释放连接池，宿主负责生命周期。数据库文件默认被 Git 忽略。

## 调用关系

```mermaid
flowchart TD
    Host[宿主 user_id / session_id] --> Manager[SessionManager.run]
    Manager --> Repo[Repository 原子取得运行所有权]
    Repo --> DB[(SQLite 事件日志)]
    Manager --> Loop[AgentLoop]
    Loop --> Context[ContextManager 每轮组装及预算检查]
    Context --> Model[LLMClient]
    Loop --> Record[on_message 立即提交事件]
    Record --> DB
    Loop --> Tools[ToolExecutor]
```

## 数据与实现

- Session：session_id、user_id、created_at、updated_at、objective、constraints、active_run。事件单独存储，避免在元数据中嵌入无限数组。
- SessionEvent：UUID event_id、单会话连续 sequence、run_id、kind、JSON payload、created_at、version=1。消息采用现有 Message；JSON 反序列化走 model_validate_json，兼容严格 tuple 字段。
- 事件类型：user_message、assistant_message、tool_call、tool_result、task_started、task_completed；checkpoint_created 仅保留类型，未生成 Checkpoint。
- assistant_message 与其 tool_call 事件同事务提交；工具执行前回调必须成功。tool_call 是索引事件，历史回放仅使用 message 载荷，避免重复请求工具。
- task_completed 表示一次 run 已终止，payload.status 区分 completed/failed/max_steps/cancelled/abandoned；只有 completed 的完整轮次进入后续模型历史，其余轨迹仍可通过 events() 查询。
- Repository.start 使用带 active_run IS NULL 条件的 UPDATE 竞争所有权；失败返回 SessionBusyError。所有追加先验证 user_id 和 run_id，并取得数据库写锁后读取序号；事务失败回滚序号、事件和所有权。
- 同会话并发 run 被拒绝。不同会话逻辑隔离，但 SQLite 写操作仍串行。数据库短同步操作在事件循环线程执行，锁争用可能阻塞；这是学习版边界，不能用于宣称高并发服务能力。
- 异常退出的 active_run 保留。宿主确认旧进程已停止并检查工具副作用后，可显式 finish(..., status="abandoned")；禁止当作自动解锁/自动重试机制。历史持久化不提供 exactly-once 或执行恢复。

文件：session/models.py、events.py、repository.py、manager.py；context/token_budget.py、assembler.py、compaction.py、manager.py；core/agent_loop.py 增加可选 history、context_manager、on_message。原有不带 Session 的 run 行为保留。

## Context 策略

1. 保留宿主 system prompt 前缀；objective、constraints、可选 memories 作为明确标记的数据消息加入。Memory 目前仅为输入接口，不会跨会话自动提取或检索。
2. 从完整历史按 user 消息划分轮次，验证工具调用及结果配对。每次模型请求都取得当前权限允许的工具定义。
3. TokenBudget 默认 window=16384、output_reserve=2048、framing_margin=512。使用序列化消息与工具 Schema 的 UTF-8 字节数作为保守估算，提供稳定、无需网络的可测预算，不宣称兼容任意模型的精确 tokenizer。输出预留只是输入分配，不会设置供应商输出上限。
4. 超限时整轮去掉最旧历史，保留最近完整轮次与当前轮次；尝试加入 1024/512/256/128 字节的确定性旧历史摘录，标注来源轮次范围及有损属性。摘要也计入预算，放不下时省略。
5. 目标和约束独立保留，不能只依赖有损摘要保存关键任务信息；宿主需在 create() 显式提供这些字段。聊天中任意隐含事实不保证自动保留。摘要不覆盖、不删除原始事件，不将用户文本提升为 system 权限。
6. 固定数据、工具 Schema 或当前工具轮次仍超限时抛出 ContextBudgetError，不发送超预算请求、不截断工具 JSON。RunResult 保留完整本次输入/过程，不等于实际发送的裁剪视图。

Prefix Cache 的前提是供应商对相同输入前缀复用计算。固定 system 前缀有利于这种复用，但本项目没有实现 KV Cache，也没有缓存命中率证据；动态任务数据、工具变动及摘要会影响可复用前缀。

## 测试与验收

tests/unit/test_context.py 覆盖预算配置、Schema 预算、当前轮超限、工具配对、原始历史不变、摘要和固定任务信息。tests/integration/test_session.py 覆盖多轮隔离、新 Python 进程读取、os._exit 后占用保留、连接间竞争、事务故障回滚、事件序号、工具执行前持久化、消息反序列化、模型失败、取消及输入校验。

examples/session_context.py 是离线脚本客户端演示：8 轮对话，输入估算在压缩后维持 1986 字节，重开数据库读取 16 条消息与 32 条事件；临时目录由示例自动清理。不是模型语义理解验收。

最终测试证据见 current_status.md。真实模型、跨平台、恢复工具执行、高并发吞吐均未宣称通过。

## 工程取舍

追加式日志便于排查且不会因压缩丢失事实；代价是磁盘持续增长。当前每次读取全量历史，裁剪按轮次逐个尝试，极长会话的最坏序列化工作量可达二次方。分页、持久化摘要索引、保留策略和异步数据库访问留待性能工程，不把模型输入有界等同于宿主内存/磁盘有界。
