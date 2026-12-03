# Phase 5：Planning 与可恢复任务执行

2026-12-03 用户确认设计并授权实现、提交与推送。分支 phase-5-planning-recovery，基于 Phase 4 的 98dc6d2。复用 Pydantic、SQLAlchemy、SQLite 和原有 AgentLoop，无新增依赖。

## 问题背景与设计

消息历史无法说明外部操作是否已执行。恢复必须同时知道依赖图、执行位置、预算、待处理工具和已确认结果。采用单 Agent、串行 DAG 调度，每个计划独立保存原子快照；不增加 Multi-Agent、分布式调度或研究搜索应用。

```mermaid
flowchart TD
    Goal[用户目标] --> Planner[TaskPlanner / 校验 DAG]
    Planner --> Scheduler[TaskScheduler]
    Session[Session 历史 / 目标 / 约束 / Memory] --> Scheduler
    Scheduler --> Loop[AgentLoop / ContextManager]
    Loop --> Executor[ToolExecutor 准入校验]
    Executor --> Journal[DurableJournal 执行意图与结果]
    Journal --> Tool[工具 handler]
    Scheduler --> DB[(CheckpointStore SQLite)]
    Journal --> DB
    Recovery[RecoveryManager 人工核对 / 取消] --> DB
    DB --> Scheduler
```

## 数据结构与文件

- planning/task.py：Plan、Task、TaskProgress、Checkpoint、JournalEntry 和六种 Status。Plan 限制 1–64 个节点，拒绝重复 ID、未知依赖、重复依赖和循环依赖。任务支持 PENDING / RUNNING / COMPLETED / FAILED / INTERRUPTED / CANCELLED。
- planning/planner.py：TaskPlanner 使用已有 LLMClient 输出 JSON；输入至多 8000 字符 / 16000 字节，输出接收后检查 128000 字节，默认 30 秒协作超时。模型只提出计划，目标由宿主原输入覆盖，权限不从模型输出获取。
- planning/scheduler.py：从依赖已完成的任务中按声明顺序选择一个，传入依赖结果，调用原 AgentLoop。已完成任务直接跳过。一个计划的运行只允许一个持有者。
- core/state.py：LoopCheckpoint 保存完整消息、累计模型调用次数、max_steps 和剩余工具批次。完成最终回答后崩溃，也能直接返回保存的答案。
- recovery/checkpoint.py：单独 planning_checkpoints 表存最新完整 JSON 快照，含 schema_version、plan/session/user ID、任务状态、工具记录、历史/记忆/目标/约束、version、owner。每次短事务提交，不跨模型或工具 await 持有数据库事务。
- recovery/journal.py：工具执行意图与结果持久化；指纹包含参数、工具名、稳定 revision、Schema、策略及必需权限。恢复时重新执行工具准入校验后才可复用结果。
- recovery/recovery_manager.py：宿主确认不确定工具的结果、取消空闲计划；操作必须携带当前版本。
- session/manager.py：planning(store) 复用会话仓库、Loop、Memory 和预算配置，返回调度器。

## 提交顺序与恢复

1. 创建计划时校验 Session 所属用户，固定当时的成功历史、目标、约束和相关记忆。
2. CAS 抢占计划 owner，模型请求前保存累计预算；响应后保存消息及工具批次。
3. 工具通过注册、权限、参数校验后，先保存执行意图，再调用 handler。
4. 工具成功后先保存结果，再保存对应 tool 消息和缩短后的待执行批次。
5. 完成节点时把输出和 COMPLETED 状态放进同一快照，再执行依赖它的节点。

| 中断位置 | 恢复行为 |
|---|---|
| 模型请求前或响应未落盘 | 可再次请求模型，已消耗预算保留 |
| 工具执行意图落盘前 | 工具尚未执行，继续执行 |
| 意图落盘后、结果未落盘 | 结果不确定：retry_safe 才能自动重试，否则暂停核对 |
| 结果已落盘、tool 消息未落盘 | 复用结果并补上消息，不再调用 handler |
| 节点已完成 | 直接跳过，使用保存的依赖结果 |

普通 run 返回后释放 owner。协作取消保存 INTERRUPTED 并继续抛出 CancelledError。强制进程退出会保留 owner，默认恢复拒绝接管；宿主必须先确认原进程已结束，再传入观察到的精确 abandoned_owner。版本与 owner 联合校验阻止旧持有者继续写入，但无法停止外部已发出的副作用，不提供自动租约超时接管。

工具调用失败也可能已经产生副作用。对于未声明 retry_safe 的已进入 handler 的失败，保留未确认记录并暂停，而不是盲目重跑。宿主检查外部系统后可调用 resolve_tool，传入确切 call_id、确认结果和 expected_version；随后继续 run。权限撤销、工具消失、参数契约或 revision 改变时暂停，不能通过旧缓存绕过准入。

## 使用入口与预算

```python
scheduler = session_manager.planning(checkpoint_store)
plan = await TaskPlanner(llm_client).plan(question)
checkpoint = scheduler.create(plan, session_id, user_id)
paused = await scheduler.run(checkpoint.plan_id, user_id, interrupt_after="read")
done = await scheduler.run(checkpoint.plan_id, user_id)
# 明确失败后的重试：retry_failed=True；不重置已有工具记录或模型预算。
# 强制退出后：先确认旧进程停止，再传 abandoned_owner=observed.owner。
```

每节点最多 3 次首次执行/失败重试；正常中断恢复及待核对探测不消耗该次数。每个不确定安全工具最多 3 次恢复层执行，每次仍受原工具 max_attempts / timeout 控制，最坏实际 handler 次数为 3 × max_attempts。模型 max_steps 是节点累计请求上限，恢复使用相同配置，不因重启而重置。预算耗尽不能通过 retry_failed 自动增加。

interrupt_after 在指定节点完成并提交后停止；所有节点已完成则返回 COMPLETED。运行中的外部取消使用 asyncio Task.cancel；RecoveryManager.cancel 只终结无活动 owner 的计划，不杀死正在运行的工具，也不回滚副作用。

## Session 与 Context 边界

计划以 Session 身份和创建时历史为输入，计划执行事实以 Checkpoint 为唯一依据，不把工具事件镜像写入另一数据库，从而避免假称两份数据库具有原子提交。计划结果不会自动追加为普通会话成功轮次，也不会自动学习到长期记忆。普通 SessionManager.run 保持原行为；Session 与计划各自拥有运行锁，同会话不同计划可独立运行，宿主需决定是否允许并发业务操作。

每个节点只带创建时历史、当前任务和直接依赖输出，ContextManager 固定目标/约束并执行统一预算。大依赖结果无法装入当前上下文时明确失败；不默默截断证据。检查点保存原始状态，压缩的请求视图不覆盖它。

## 测试与工程限制

运行 `.venv/Scripts/python.exe examples/planning_recovery.py`；离线模型脚本，工具与数据库真实执行。加 `--live` 才调用配置的真实模型。本次未执行真实模型。

tests/integration/test_planning_recovery.py 及 tests/recovery_worker.py 验证 DAG、规划协议、超时/失败、预算、依赖传递、取消、CAS 抢占、事务失败、权限重查、工具版本变化和三种硬退出路径。子进程在工具产生副作用后 os._exit，父进程检查持久化记录，再启动新进程继续；另一故障点位于结果提交后、Loop 推进前。

快照为可信宿主 API，非认证或防篡改边界；无自动数据库迁移。SQLite 同步 IO、全量 JSON 重写和明文历史适合当前学习规模，不提供快照历史、磁盘配额、加密或高吞吐保证。工具 revision 由作者维护，无法自动发现任意代码语义变化。外部工具不具备事务幂等支持时，不能承诺 exactly-once。具体证据见 current_status.md、自审见 phase_5_review.md。
