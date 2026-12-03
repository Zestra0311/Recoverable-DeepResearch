# Phase 6 自审

2026-12-03。范围：观测数据结构、ContextVar 生命周期、日志出口、LLM usage、工具重试、Scheduler 集成、跨进程 Trace、36 条评测与报告。

## Critical / High

未发现本次范围内未解决的阻塞问题。这是本次实现自审，不是独立安全审计。

## 已修正

- 装饰器使用 Coroutine 返回类型，保留 asyncio.create_task 的类型兼容性。
- 缓存结果不累计历史 attempts，实际 tool.attempt 事件负责重试计数；取消中的工具也纳入派发数。
- 部分请求缺 usage 时总 Token 与成本标记未知，Decimal 避免浮点货币累计误差，混合币种拒绝汇总。
- 父子 span 跨 worker 显式关联；worker 墙钟耗时不与父 trace 重复相加。
- sink 接收深复制事件，避免修改已保留的指标数据；出口异常不会改变业务执行，计入 sink_errors。
- 新输出目录防止评测重复追加污染；单例失败保留原因且后续场景继续。

## Medium

同步 JSONL、无磁盘配额/轮转/可靠投递；显式正文采集不是脱敏；离线评测不证明真实模型语义。见 OBS-001、OBS-002、EVAL-001。

## Low

TTFT 不可用，价格表简化，观测缺失会降低统计完整性。未引入额外依赖、后台线程、模型隐式重试或新恢复权威。

## 验证

175 passed, 1 skipped；Ruff check/format、mypy、sdist/wheel build 均执行成功。独立 CLI 评测 36/36，含新进程恢复；离线观测示例完成。真实模型测试显式跳过，未调用付费模型。覆盖并发隔离、取消清理、日志异常、内存上限、内容默认关闭、缓存计数、供应商用量、部分用量、失败报告及跨进程关联。
