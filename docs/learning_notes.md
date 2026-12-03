# 技术学习记录

本文记录设计原理与学习过程，不复制代码注释，也不把尚未实现的方案写成实测结论。每个模块采用下列模板，顺序为：问题背景 → 设计思路 → 架构图 → 数据结构 → 流程 → 代码 → 测试 → 工程实践。

## 核心模块章节模板（复制后填写）

### 模块名称 / 所属 Phase / 状态 / 日期

1. **模块解决的问题**：具体场景、输入输出；缺少模块会出现什么故障。
2. **核心概念**：术语、职责与不变量；区分相似概念。
3. **整体架构**：模块依赖图、调用方与被调用方、责任边界。
4. **关键数据结构**：字段语义、生命周期、谁拥有状态、什么需要持久化。
5. **核心执行流程**：正常路径、状态转换、结束条件；必要时画时序图。
6. **关键代码解释**：引用真实文件与符号，解释为什么这样写、数据如何流动；未实现时标明待补充。
7. **设计方案及取舍**：至少比较一个替代方案，说明复杂度、性能、可测试性与当前选择。
8. **异常场景**：错误、超时、取消、重复调用、并发、重启等适用场景，区分已处理与待实现。
9. **测试方法**：输入、预期、验证的不变量、实际命令与结果；避免只说“测试通过”。
10. **DeepSeek Harness 对照**：仓库/commit、真实文件/符号、证据、差异、可借鉴与过度复杂部分；未阅读时明确待分析。
11. **待深入学习的问题**：生产环境限制、未解决问题、下一步实验。

## Phase 0：工程边界与可重复验证（2026-12-01）

### 问题与概念

“源码能运行”不等于“安装后的包可运行”。src 布局把导入包与仓库根目录分离，要求先安装包；虚拟环境隔离依赖，pyproject 描述包和工具配置。开发依赖版本快照帮助重建本次环境，但不保证所有平台解析一致。

### 架构、数据与流程

```text
pyproject → pip editable install → agent_runtime.__main__.main
                                      ↑ AGENT_LOG_LEVEL
                                      ↓ logging + 离线启动消息
pytest / ruff / mypy → 验证行为 / 风格 / 静态类型
```

当前没有业务数据模型。唯一配置是日志级别字符串，必须属于允许集合。入口先校验，再配置日志，最后输出脚手架状态；导入包不启动任务。

### 关键代码及取舍

`src/agent_runtime/__main__.py:main` 在调用时读取环境变量，便于 pytest 使用 monkeypatch 隔离配置。非法值不回显，避免将配置原文泄露到异常信息。使用标准库 logging 的好处是无运行时依赖；尚不提供结构化 Trace。`.env` 不自动加载，使实际配置来源明确；后续若引入配置库，应记录优先级和校验规则。

### 异常与测试

`tests/unit/test_startup.py` 覆盖默认启动、日志级别和非法配置；`tests/integration/test_cli.py` 在子进程验证模块入口。测试不需要模型密钥。实际执行结果集中记录于 current_status.md，避免多个文档复制数字后失去同步。

### Harness 与后续问题

Phase 0 工程脚手架不需要移植 Harness 插件体系。初步参考范围见 deepseek_harness_comparison.md。后续需学习异步取消、消息与事件的区别、进程崩溃时执行结果的不确定性；这些问题不能靠增加日志自动解决。

## 2026-12-01：Phase 1 最小执行闭环

问题：模型输出 Tool Call 后并不会自行运行 Python。Runtime 必须执行调用并把结果关联回原 ID，否则模型没有继续回答所需的事实。

设计：Message 保留 assistant 请求和 tool 结果，Loop 调度，Registry 找处理器，Executor 隔离参数/业务失败，LLM Client 负责协议转换。具体架构图、数据结构、流程见 phase_1_agent_loop.md 与 data_model.md。

关键路径：run 创建独立 messages → complete → 追加 assistant → execute 每个 call → 追加 tool → 再次 complete。三个模型请求可以完成两轮连续工具调用和最终回答。max_steps 在请求前计数，最后一轮工具可执行但不能伪造后续回答。

测试：固定时间的 HTTP 假传输集成测试逐轮读取真实工具结果，确认 calculator 使用 datetime 返回的年份，再验证最终 24312。异常工具不会丢掉同批其他工具的结果；非法调用 ID 在执行前拒绝。

取舍：串行执行便于理解顺序与异常边界，牺牲工具并行吞吐。无自动重试避免混淆执行次数。消息列表可以描述本次对话，但没有执行位置持久化、幂等记录和恢复协议，不能宣称可恢复。

真实模型仍需显式验证；本次未复制相邻项目实现，也未将 Harness README 初读升级为源码审计结论，REF-001 保留。

## Phase 2（2026-12-01）

问题：自动重试可能把一次失败放大成多次副作用；取消也不证明操作没有发生。

实现：Executor 把授权和参数校验放在执行之前，用宿主 scope/key 识别业务操作，以 Future 合并同一进程中的并发重复。工具显式声明 retry_safe，并仅对临时异常和超时重试。失败/中断记录仍保留，避免重放重新消耗重试预算。

关键阅读顺序：phase_2_tool_runtime.md 的流程图 → schemas.py 的策略和上下文 → records.py 的无 await 预留 → executor.py 的 shield/取消处理 → test_tool_runtime.py 的并发与取消测试。

替代方案：仅用 call_id 无法识别不同模型调用 ID 对应的同一业务操作；按参数自动去重会错误缓存 datetime 等新查询；简单 TTL 缓存淘汰后会重新执行旧操作；直接取消共享 Future 会误伤其他等待者。当前方案以显式业务键和有界、拒绝驱逐的 Store 换取清晰语义。

生产实践：外部服务最好也支持同一业务幂等键；进程内记录不能代替持久化执行日志。模型只提出工具调用，权限、重试安全性和幂等身份必须由宿主或工具作者决定。

## Phase 3（2026-12-01）

Session 是事实日志，Context 是一次请求视图。创建会话 → 取得运行所有权 → 回放完成轮次 → 预算 → 模型/工具事件落盘 → 结束运行。关键入口是 repository.start、record 和 ContextManager.assemble。新进程读取不代表工具执行恢复。固定前缀可能帮助 Prefix Cache，但未实现 KV Cache。

## Phase 4（2026-12-02）

问题：保留聊天历史不能保证新会话找得到长期偏好；把所有聊天提取进记忆又会污染上下文。
设计：提取候选 → 持久性/重要性/来源过滤 → 唯一事实键存储 → 相关检索 → Context 预算。架构图见 phase_4_memory_system.md。
阅读顺序：models.py 数据契约 → manager.learn 来源与状态边界 → store.add/update/delete 事务与版本 → retriever.retrieve 排序 → ContextManager.assemble 预算。
测试关注：test_crud_conflict_isolation_restart、test_concurrent_insert_and_compare_swap、test_update_transaction_rollback 和跨会话集成。版本相同还可能对应删除重建后的不同对象，所以写入同时检查 memory_id。
替代方案：自动最后写入覆盖容易被模型误提取污染；向量召回改善语义匹配，但增加嵌入依赖和评测工作；全量记忆注入浪费上下文。当前用显式冲突、词项匹配和预算控制换取可解释性，生产仍需语义评测、容量治理与认证。


## Phase 5：从消息历史到可恢复执行

问题是进程可能在“外部动作完成”与“记录结果”之间退出。设计采用先记录意图、后记录结果；架构与数据结构见 phase_5_planning_recovery.md。关键执行路径为 Scheduler.run → AgentLoop.run → ToolExecutor.execute → DurableJournal.execute → CheckpointStore.save。

重点阅读两个故障测试：test_real_process_crash_and_recovery 在 handler 副作用后硬退出；test_result_saved_before_loop_advance 在结果保存后、推进 Loop 前硬退出。前者揭示不确定窗口，后者证明结果缓存可以免去重复执行。真实子进程验证比单纯重新创建 Python 对象更贴近进程恢复。

CAS 同时比较 owner 和 version：前者表示本次运行所有权，后者阻止陈旧快照覆盖新状态；外部工具不受 SQLite 事务控制，所以这不等于 exactly-once。生产系统可进一步用外部服务业务幂等键、事务 outbox 或可查询操作 ID 缩小人工核对范围，但本阶段不虚构这些保证。


## Phase 6（2026-12-03）

先读 phase_6_observability_evaluation.md，沿 examples/observability.py → Tracer.trace → AgentLoop.run → traced_complete / ToolExecutor → summarize 追踪。观察 JSONL 的父子 span 和工具 call_id，解释缓存调用为何增加派发数但不增加重试。运行 evaluation.runner，检查预期错误场景通过与工具成功率低于 100% 的区别。练习给缺失 usage 场景补断言，避免把未知成本写成零。最后读 phase_6_harness_comparison.md 比较同步日志与非阻塞后端。
