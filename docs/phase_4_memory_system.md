# Phase 4：Memory System

2026-12-02：用户确认设计并授权实现。分支 phase-4-memory-system，基于 Phase 3 的 5b78df2。复用 SQLAlchemy、Pydantic 和既有 LLMClient，无新增依赖。

## 问题与设计

Session 保存某次对话的事实；Context 是一次请求的有限视图；Memory 保存可跨会话使用的用户偏好、目标、事实和经验。临时请求应留在 Session，不应全部加入长期记忆。

本阶段采用显式学习、自动检索：宿主在完成对话后调用 `MemoryManager.learn(repository, session_id, user_id)`；默认仅提取最近一次成功运行的用户消息，也可指定已完成的 run_id。下一次 SessionManager.run 自动检索。学习失败独立抛出，不改变原会话成功状态，也不触发工具重执行。未配置 memory 时保留原行为。

```mermaid
flowchart LR
    Host[宿主显式 learn] --> Events[完成轮次的用户事件]
    Events --> Extractor[LLM 提取候选]
    Extractor --> Filter[持久性 / 重要性 / 来源引用校验]
    Filter --> Store[(SQLite memories)]
    Session[新会话 user_id + query] --> Retriever[词项相关性排序]
    Store --> Retriever
    Retriever --> Context[Context 预算与组装]
    Context --> Loop[Agent Loop]
```

## 数据与文件

- `memory/models.py`：MemoryCandidate 包含 category、key、content、importance、durable、source_event_id、evidence。MemoryRecord 增加 memory_id、user_id、source_session_id、version、created_at、updated_at。
- `memory/extractor.py`：MemoryExtractor 协议和 LLMMemoryExtractor。输出必须为受限 JSON，禁止工具调用；默认 30 秒协作超时、24,000 字节输入（包含提取提示）和 64,000 字节返回内容检查，最多 20 个候选。大输入明确失败，不静默截掉证据。返回内容限制发生在客户端接收之后，并非网络流量上限。
- `memory/store.py`：独立 memories 表，以 `(user_id, key)` 唯一定位事实；每项操作短事务，不跨模型等待持锁。宿主构造时建表，close 释放连接。支持独立数据库，未迁移或改写已有 Session 表。
- `memory/manager.py`：先确认 Session 归属，只接收成功运行的 user_message；importance 默认至少 0.6，durable 必须为真，来源 ID 和原文引用必须匹配。返回 stored、conflicts、rejected。
- `memory/retriever.py`：英文词项和中文双字匹配，查询词覆盖率作为相关分数；默认最低 0.2、最多 5 条、总内容 3000 字节。相同分数按重要性和键排序，不足预算的整条跳过。无相关结果返回空，不以近期记忆补足条数。
- `session/manager.py`：按宿主 user_id 和本轮输入检索。
- `context/manager.py`：以带来源的普通用户数据加入记忆，不提升成 system 指令；消息和 Schema 仍统一估算。必要时先裁剪旧轮次，再从末尾移除低优先级记忆；目标、约束和当前工具交换保留。移除记忆后重新组装，可重新容纳历史。

## 写入、冲突与删除

同用户、同键、同类别和同内容重复写入返回原记录，不增长版本或替换来源。不同值产生冲突，learn 返回候选，旧值保持。宿主通过 `store.update(..., expected_version=..., expected_memory_id=..., session_id=...)` 显式选择新值；版本和完整旧记录条件共同防止覆盖并发修改。memory_id 额外防止删除重建后版本从 1 开始造成误操作。

`store.delete` 同样要求版本和身份。成功后后续检索不再返回；不撤回已发送的上下文快照，不删除 Session 原始日志，不承诺磁盘安全擦除。宿主重新对旧日志显式 learn 可以再次写入；当前不提供永久遗忘或禁止重学策略。

每条记忆独立提交。一批候选中发生存储错误时，已成功条目保留；调用方可重试，相同键值去重。不是跨 Session 和 Memory 的原子事务，也不是 Phase 5 Recovery。Store 是可信宿主底层接口，允许人工纠正；事件归属与引用校验在 learn 路径，不对直接 Store 写入宣称自动校验。

## 测试与运行

运行 `.venv/Scripts/python.exe examples/memory_system.py`，离线脚本通过真实 Session、SQLite、LLM 提取协议和 Context 通路，演示跨会话召回、版本更新和删除。脚本响应不代表真实模型语义能力。

真实验收设置 OPENAI_API_KEY、OPENAI_MODEL，可选 OPENAI_BASE_URL，然后加 `--live`；会产生模型调用，本次未执行。客户端由示例关闭；超时取消要求 LLMClient 协作。

`tests/integration/test_memory.py` 覆盖跨用户隔离、跨会话 Context、来源校验、临时/低重要性过滤、重复提取、冲突、两连接并发 CAS、新进程读取、删除重建、事务故障回滚、失败轮次拒绝提取、模型错误、无效 JSON、超时、取消、中文检索、无关记忆、预算和参数边界。最终执行证据见 current_status.md。

## 工程取舍

来源引用只证明文本出现过，不能证明模型归纳正确；durable 和 importance 也依赖模型判断。提示词排除秘密并非敏感数据识别保证。记忆内容仍是不可信资料，宿主权限不能由它决定。

关键词方案易测、无网络和额外依赖，但同义词、指代和事实键归一能力有限。SQLite 同步 IO 和按用户全量扫描适合当前学习规模；未实现向量检索、全文索引、分页、总容量限制或加密。后续质量评测应检验误存、漏检、召回相关性和真实模型遵从性。
