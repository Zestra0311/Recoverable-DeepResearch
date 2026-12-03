# Phase 5 与 DeepSeek Harness 的对照

## 本项目先解决的问题

单 Agent 中断后必须知道哪个任务、哪次工具调用已经完成，避免把“加载聊天记录”当作副作用恢复。实现 DAG、原子快照、待执行工具批次和人工核对入口。

## 对照证据

只读本地 deepseek-harness，commit `4b399c39a6d1479cd84ca591b4d7c88e24d38a96`。以下为已查看的真实代码，不把规范中的泛称当作路径，也没有复制实现。

| 路径 / 符号 | 观察到的事实 |
|---|---|
| packages/core/agent-loop/src/agent.ts / buildRequest | 记录 request/header，区分 initial、resume、change、series；恢复后的首次请求也形成请求系列锚点 |
| packages/subagent/subagent/src/manager.ts / observeContinuation、restoreTarget | 读取持久化 Session 观察结果，解析 continuation descriptor；缺失、损坏或不支持继续时拒绝恢复 |
| packages/subagent/subagent/src/lifecycle.ts / epochStopReason | 根据自身事件及 foldConsumedWork 区分 error、aborted、max-tokens、refusal 和 completed，清理成功本身不等于任务成功 |
| packages/session-query/session-query-sqlite/src/query.ts / QueryLimits、SqlWhere、assertPortableBindingCount | 查询层采用显式分页限制、参数绑定和 SQLite 变量数量预算；此文件不是恢复副作用协议 |

## 数据与流程比较

Harness 所读入口以 Session 事件、continuation descriptor、Agent activation 和请求头为核心。restoreTarget 从持久化观察结果恢复受支持的目标，生命周期通过事件判断结果；这比仅凭内存对象是否已清理更准确。本项目用 Plan/TaskProgress/LoopCheckpoint/JournalEntry 和 owner/version，适合单 Agent 的可验证故障边界。

可借鉴的是：恢复前校验持久化结构、把运行身份与持久任务身份分开、明确终止原因、对输入和查询设预算。请求系列与事件投影可留待 Phase 6。

推断与限制：这些入口说明 Harness 有持续运行和生命周期协议，但不足以证明任何外部工具的 exactly-once，也未完整审计其底层 Session 存储事务。Subagent tree、激活管理和多 provider 支持对当前项目过于复杂，本阶段不引入。需要完整比较时继续沿 Agent resume 和 Session 存储路径审查。
