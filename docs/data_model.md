# Phase 1 数据模型

状态：Phase 1 消息模型已实现；Phase 3 数据库扩展见文末。

| 结构 | 字段 | 不变量与用途 |
|---|---|---|
| ToolCall | call_id、name、arguments_json | 非空 ID/名称；参数保留原始字符串，由 Executor 解析 |
| Message | role、content、tool_calls、tool_call_id | 只允许 assistant 请求工具，tool 必须有 ID，其余角色不能引用 ID；无调用时正文非空 |
| ToolDefinition | name、description、parameters | 只包含可发送给模型的定义 |
| RegisteredTool | definition、handler | 本地处理器为 async(dict) -> str，不发送给模型 |
| ToolResult | call_id、ok、content、error_code | 工具成功和失败均关联原调用 |
| RunState | messages、model_calls | 单次运行独立实例，内存态 |
| RunResult | status、final_answer、messages、model_calls、error_code | Loop 只在 completed 返回最终回答；消息为 tuple 快照 |

Message/ToolCall 使用 frozen Pydantic 模型，调用集合为 tuple；模型响应内重复 ID 在构造时拒绝，跨轮重复 ID 由 Loop 拒绝。此规则仅是单次运行的协议约束，不代表幂等、去重持久化或可恢复执行。

ToolDefinition 的嵌套 Schema 为 dict，因此 Registry 在注册、查询和导出时深拷贝，Loop 在每次模型请求前也复制定义。RegisteredTool、ToolResult、RunResult 使用 frozen dataclass；RunState 使用普通 dataclass。运行结果约束由 Loop 的返回分支保证。

tool 消息正文为 JSON envelope：

```json
{"ok": true, "content": "{\"result\": 24312.0}", "error_code": null}
```

content 保持文本，工具可以返回 JSON 文本。失败代码为 unknown_tool、invalid_json、invalid_arguments、tool_error；RunResult 错误代码为 llm_error 或 llm_protocol_error。错误不回传任意异常原文。非法构造参数或空用户输入属于调用方错误，以 ValueError/ValidationError 抛出；取消信号向上传播。

## Phase 2 数据扩展

RegisteredTool 增加 arguments_model、policy、required_permissions、category 和注册 generation。ExecutionPolicy 定义协作超时和有限重试；ExecutionContext 由宿主承载权限和业务操作身份。

ExecutionRecord 保存请求指纹及 asyncio.Future[ToolResult]，以 (scope, idempotency_key) 定位。ToolResult 增加 attempts（中断未知时为 null）、elapsed_seconds 和 cached。缓存结果重新关联当前 call_id；原执行次数与当前等待耗时分开表达。

这些记录不落盘，不是 Session 或 Checkpoint。完整语义见 phase_2_tool_runtime.md。

## Phase 3 数据扩展

sessions 保存身份、时间、objective、constraints、active_run 和 sequence；session_events 以 (session_id, sequence) 为主键保存 version=1 事件，含 UUID event_id、run_id、kind、payload、created_at。task_completed 载荷区分终止状态；history 只回放 completed 轮次的 message。工具调用索引事件不重复进入模型历史。TokenBudget 预算包含消息与工具 Schema。

## Phase 4 Memory

MemoryCandidate：category、key、content、importance、durable、source_event_id、evidence。
MemoryRecord 追加 memory_id、user_id、source_session_id、version、created_at、updated_at。
SQLite memories 表以 (user_id, key) 为主键，version 参与条件写入，record 为经校验 JSON。更新/删除要求 expected_memory_id 与 expected_version；身份防止删除重建后旧版本误操作。Session 事件不因记忆更新删除而改变。


## Phase 5 持久执行数据

Plan = objective + Task DAG；Task = task_id / instruction / dependencies。TaskProgress = 六态 status / attempts / output / error / LoopCheckpoint / executions。

LoopCheckpoint = 完整 messages / model_calls / max_steps / pending ToolCalls。JournalEntry = 参数与工具契约 fingerprint / attempts / 可空 ToolResult；结果为空表示未确认，不能等价于尚未执行。

Checkpoint = schema_version / plan_id / session_id / user_id / plan / tasks / 创建时 history、session_objective、constraints、memories / status / version / owner。SQLite planning_checkpoints 以 plan_id 为主键，user_id 限定查询；owner + version 为写入条件。最新快照是恢复依据，未保存任意 Python 栈、协程或 Future。


## Phase 6（2026-12-03）

TraceContext / TraceEvent 保存上下文、父子 span、事件 ID、UTC 时间和属性。RunMetrics 按实际事件计数，重放相同 event_id 不重复计数；未知 Token/成本/TTFT 用 null。EvaluationCase / EvaluationResult 包含场景类别、断言结论、失败说明、Trace ID 与观测完整性。无需数据库迁移，事件不作为恢复状态。


## Phase 7 数据

ResearchRun 从 Checkpoint 派生，run_id=plan_id，trace_id 使用同一标识。Source 含 URI、获取时间、内容哈希、Evidence 列表；Evidence 含稳定编号、原文和页码/段落/偏移。research_sources 主键为 run_id/user_id/请求 URI，首次快照获胜；research_evidence_views 主键为 run_id/user_id/evidence_id，读取幂等。ResearchReport 包含 title、claims（text/evidence_ids）、limitations；校验失败为 INVALID_REPORT，保留原始调度事实。
