# Phase 6：可观测性与评测

## 问题背景

恢复需要可信的执行状态；排障需要知道一次运行为什么失败；评测需要跨运行比较。三者使用不同数据：Checkpoint 是恢复依据，Trace 是尽力记录的观测副本，Evaluation 是带判定条件的实验。日志损坏不能触发工具重放。

## 设计思路与边界

不增加运行依赖。使用 ContextVar 为每个异步任务传播 TraceContext；上下文管理器 finally 恢复调用方上下文。AgentLoop、Session、ToolExecutor 和 Scheduler 的观测入口不改变现有方法签名。LLMClient 继续返回 Message，traced_complete 包装请求，供应商适配器在请求作用域发出 usage。Planner 和 Memory 提取的模型调用也走相同入口。

```mermaid
flowchart TD
    E[评测任务] --> S[Session / Scheduler]
    S --> L[Agent Loop]
    L --> M[traced_complete / LLMClient]
    L --> T[ToolExecutor]
    S -.事件.-> O[Tracer / ContextVar]
    M -.事件.-> O
    T -.事件.-> O
    O --> J[JSONL Sink]
    O --> A[指标汇总]
    A --> R[report.json / failures]
```

## 数据结构

- TraceContext：trace_id、span_id、parent_span_id、session_id、task_id、step_id。步骤 ID 是一次模型或工具执行 span 的身份；tool.request.call_id 关联工具请求与结果。
- TraceEvent：schema version、UUID event_id、UTC 时间、上下文、事件种类和元数据。按 event_id 去重；重新执行产生新 event_id，真实请求仍计入成本。
- RunMetrics：请求、工具派发/成功、缓存、重试次数、Token、用量覆盖、费用、TTFT 和任务墙钟耗时。
- ModelPricing：宿主提供每百万输入/输出 Token 价格和币种，Decimal 运算；不同币种拒绝相加。不是自动获取的供应商报价，也不覆盖缓存折扣、阶梯价格等计费规则。
- EvaluationCase / EvaluationResult：固定场景 ID、类别、变体、验收结果、失败信息、Trace ID、指标与观测完整性。

## 执行流程与关键代码

1. 宿主 `with tracer.trace(...)` 开启观测；不开启时装饰器直接调用原函数。
2. observed 包装器建立 span，记录返回状态或异常类型；span.end.status 表示函数是否正常返回，业务状态以 run.result.status / plan.result.status / tool.result.ok 为准。
3. traced_complete 记录请求/响应元数据。完整正文默认不收集；capture_content=True 仅截断，不承诺自动脱敏。宿主必须控制输出目录权限、保留期限及内容采集授权。
4. ToolExecutor 在每次实际 handler 尝试前记录 tool.attempt；attempt>1 计一次重试。缓存命中不进入 handler，也不重复累计历史重试。
5. Scheduler 记录计划和任务作用域、Checkpoint 版本及恢复尝试。跨进程恢复使用同一宿主提供的 Trace ID；不向 Checkpoint 增加日志依赖。
6. JsonlSink 逐条追加，单实例锁保护写入；Tracer 捕获 sink 异常并累计 sink_errors。事件内存达到上限后累计 dropped_events，仍尝试输出到 sink。没有全局 logging 配置或导入时 IO。
7. summarize 聚合事件；评测逐例创建临时数据库，失败后继续下一例。report.json 保存全部结果和失败列表，失败退出码为 1。

## 指标口径

- Task Success Rate：评测场景满足预定义断言的比例。预期错误正确被拒绝也算场景通过；这是 Runtime 场景通过率，不能解读为模型任务质量。
- Tool Success Rate：成功返回的工具派发 / 所有工具派发，包含缓存命中；取消无结果的派发不算成功。cached_calls 单独报告。
- Recovery Success Rate：恢复场景通过率，断言包括最终完成、已完成结果保留以及完成节点未再次请求模型。
- Average Steps：实际发起模型请求数 / 场景数；不是 checkpoint 中跨尝试的累计计数。
- Average Tool Calls：工具派发 / 场景数。
- Total Latency：外层 trace 的墙钟耗时。不会将模型/工具子 span 再相加；跨进程 worker 的外层计时由父进程覆盖。
- Token：供应商缺失任何请求用量时总量为 null；usage_requests 表示已知用量请求数。脚本模型没有用量，因此结果为 null。
- Cost：所有请求都有用量且都有配置价格时输出估算值，否则 null。
- TTFT：非流式客户端无法测量，固定 null。完整请求延迟不冒充首 Token 延迟。
- dropped_events / sink_errors 非零时评测标记 telemetry_complete=false，指标只能作为不完整数据。

## 36 条评测

| 类别 | 6 条场景 |
|---|---|
| simple | 加、减、乘、除及不同操作数的真实 calculator 校验 |
| multi_tool | 连续两轮工具执行、结果回传与数值检查 |
| long_context | 五种历史长度的压缩/预算/目标保留，必需输入超限拒绝 |
| tool_failure | JSON 错误、Schema 错误、未知工具、除零、超时、临时错误重试 |
| recovery | 2–7 节点依赖链，中断后重开存储恢复；第六条使用新解释器 |
| memory | 相关召回、用户隔离、无关查询、重开存储、更新召回、删除后不召回 |

场景是离线脚本模型，工具/数据库/调度/恢复都实际执行。它验证机制和回归，不检验真实模型规划或语义正确性。故障场景使用明确断言，不能只依据程序没有崩溃判通过。另有故意失败的报告测试，验证失败信息和退出口径。

## 使用与学习

```powershell
python -m agent_runtime.evaluation.runner --output data/evaluation-phase6
python examples/observability.py
# 配置环境变量后显式请求真实模型：
python examples/observability.py --live
```

输出目录必须不存在，以防不同实验混合。可阅读 test_observability.py 的并发和取消案例：先预测每个事件归属哪个 Trace，再检查 finally 后的上下文。进一步练习：给一次请求缺失 usage 的两请求运行补测试，并解释为什么总成本应该未知。

## 替代方案与生产限制

显式逐层传 TraceContext 更容易静态追踪，但侵入现有接口；ContextVar 适合 asyncio，跨线程和跨进程须显式传播。当前选择同步本地 JSONL，便于学习且没有后台资源；慢磁盘会阻塞事件循环，没有异步队列、轮转、上传、跨进程文件锁、持久化投递保证或 OpenTelemetry 导出。内存有界而日志磁盘仍需宿主治理。日志不是审计保证，也不能宣称完整捕获被强制终止的最后事件。
