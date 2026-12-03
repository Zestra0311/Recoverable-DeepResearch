# 系统架构与模块边界

状态：整体目标架构；Phase 1 core/llm/tools、Phase 2 Tool Runtime、Phase 3 Session/Context、Phase 4 Memory、Phase 5 Planning/Recovery 和 Phase 6 Observability/Evaluation 已实现；Phase 7 Research 已实现并离线验证；服务化仍为 Phase 8 目标。

## 问题背景

模型响应只是一次推断。Runtime 必须协调多轮调用、工具结果、任务终止、历史和故障。若全部写在一个函数里，模型协议、工具异常和持久化会相互耦合，难以替换模型或验证恢复语义。

## 设计思路与架构

```mermaid
flowchart TD
    App[应用层 Research / 后续 Coding] --> Loop[Agent Loop]
    API[Phase 8 FastAPI] --> App
    App --> Plan[Planning]
    Loop --> Context[Context Manager]
    Context --> Session[Session Manager]
    Context --> Memory[Memory]
    Loop --> LLM[LLM Client]
    Loop --> Tools[Tool Executor]
    Tools --> Registry[Tool Registry]
    Plan --> Recovery[Checkpoint / Recovery]
    Recovery --> Session
    Session --> DB[(SQLite)]
    Loop -.事件.-> Obs[Observability]
    Obs --> Eval[Evaluation]
```

图示依赖方向；Phase 5 的快照提交顺序与故障边界见 phase_5_planning_recovery.md。

| 模块目录 | 责任 | 边界 |
|---|---|---|
| core | 控制循环、运行状态、终止原因 | 不实现模型 HTTP、工具业务或数据库查询 |
| llm | 内部消息与供应商协议适配 | 不调度工具，不拥有 Session |
| tools / builtin | 注册、参数契约、执行、结果规范；具体工具 | 不决定继续还是终止整个任务 |
| session | 会话生命周期、事件持久化、读取 | 持久化历史不等于可恢复执行 |
| context | 模型输入组装、预算、压缩 | 不删除原始持久化事实以节省 Token |
| memory | 跨会话事实与偏好维护、检索 | 区别于当前会话消息列表 |
| planning | 任务分解、依赖和任务状态 | 不替代底层 Agent Loop |
| recovery | Checkpoint、中断、恢复和重试决策 | 不能承诺外部副作用 exactly-once |
| observability | 事件、日志、指标和成本 | 日志不作为唯一恢复依据 |
| applications | 组合 Runtime 为研究应用 | Coding 延后，不污染核心模块 |

## 当前工程结构

采用 src 布局。core/llm/tools 提供最小 Loop、适配器和两个工具；session/context 提供持久化历史和有界输入，memory 提供跨会话事实，planning/recovery 提供计划和持久化恢复；observability/evaluation 与 applications/research 已实现。`__main__.py` 是离线启动检查；examples/basic_agent.py 为可运行入口。每次 run 的状态独立，真实模式显式调用模型。

Phase 1 的数据与执行协议见 data_model.md 和 phase_1_agent_loop.md。生产演进将逐步处理取消、背压、资源关闭、权限、敏感信息脱敏和恢复一致性；按路线图实现，不提前堆叠抽象。

## Phase 2 执行边界

Loop 只提供宿主上下文与业务键并回传结果。Registry 负责工具快照与动态可见性；Executor 调用权限策略、统一校验和 ExecutionStore，再执行带超时/重试的 handler。Store 是单事件循环内存对象，保存最终结果或不确定中断，不具备恢复持久化语义。详见 phase_2_tool_runtime.md。

## Phase 3 边界

SessionManager 取得数据库运行所有权，回放完成轮次，向 Loop 注入 ContextManager 和消息回调。每次模型请求组装预算视图，新消息立即持久化，工具调用先记录再执行。失败/取消轨迹可查询，但不作为完整对话回放。详见 phase_3_session_context.md。

## Phase 4 边界

MemoryManager 从已完成的用户事件显式提取，LLMClient 只返回候选；宿主归属、重要性与来源校验通过后交给 MemoryStore。SessionManager 在运行时按用户检索，ContextManager 将命中作为有预算的可选资料。Loop 不依赖存储或提取器。详见 phase_4_memory_system.md。


## Phase 5 边界

TaskScheduler 复用 Session 创建时历史、Context、Memory 和原 AgentLoop。模型 Planner 提供经过 DAG 校验的计划，宿主控制权限和恢复策略。CheckpointStore 持有任务图、执行位置和版本/owner，DurableJournal 在 ToolExecutor 准入后保存意图和结果。恢复不依赖另一个数据库中的事件镜像；普通 Session 仍可独立使用。详细事务顺序、人工核对及不保证 exactly-once 的边界见 phase_5_planning_recovery.md。


## Phase 6（2026-12-03）

Runtime 通过 ContextVar 关联 span，宿主显式开启 Tracer。Session、Loop、工具、规划与恢复发出元数据事件；LLM 保持 Message 返回协议，用量通过观测通道传递。Tracer 输出副本并隔离 sink 异常；Checkpoint 和 Session 仍是各自的持久化依据。Evaluation 使用 36 条脚本模型场景验证实际 Runtime。详见 phase_6_observability_evaluation.md。


## Phase 7 Research

ResearchAgent 组合既有规划、调度、上下文、工具与恢复。SearchProvider 和 Fetcher 分离提供商；SourceStore 保存按 run/user 隔离的来源与读取记录。报告从 Checkpoint 最终节点输出派生，核对 Evidence ID 后导出；来源先入库、journal 后保存，首次快照语义处理重放，不宣称跨库事务。Trace 保留运行/恢复，初始 Planner 请求暂未并入 run Trace。详见 phase_7_research_agent.md。
