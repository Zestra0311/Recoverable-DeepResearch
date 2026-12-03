# Phase 6 Harness 对照

基于本地 deepseek-harness commit `4b399c39a6d1479cd84ca591b4d7c88e24d38a96` 实际阅读，未复制实现。

## 本项目问题

需要把任务、模型和工具轨迹关联起来，支持失败诊断和评测，同时不让日志错误改变执行和恢复语义。

## 已核实的源码事实

- `packages/session/session-telemetry/src/index.ts` 定义 SessionTelemetryRecord 与 backend 契约；ledger 与 ops 分开，sourceEvent 保存来源事件身份。
- `packages/session/session-telemetry/src/coordinator.ts` 的 captureEvent 用 structuredClone 复制 envelope 和 data，经过 redact 后由 deliver 调用 backend.emit；handoffCursor 在交接之后前进。
- 同文件 contain 捕获观测侧异常，避免传播给 Agent 或其他订阅者；hintFlush 是可选 flush 提示。
- 该包 README 说明 backend.emit 必须非阻塞入队；投递尽力而为，崩溃可能丢失队列；游标代表已交接而非已送达。默认未安装脱敏规则时数据保持原样。

## 核心流程与比较

Harness：Session 事件 → 拷贝 → redaction waterfall → backend handoff → 后端管理队列/批次/重试。
本项目：Runtime span → ContextVar 关联 → 本地 Tracer → JSONL 和指标汇总。

Harness 有完整 Session ledger 镜像、插件后端、交接游标和导出脱敏边界；本项目直接采集少量模型/工具/运行事件，默认不采正文，按 event_id 去重，仅用于本地实验。两者都把观测与恢复事实分开，并隔离观测出口错误。

可借鉴：稳定来源身份、输出副本、异常隔离、交接与送达的区别。不引入：插件 waterfall、热加载游标、OTel 队列体系。后续高并发服务阶段才评估异步导出和背压。

本项目同步 JsonlSink 会增加延迟；相较 Harness 非阻塞 backend 契约，这是明确的简化，不是同等生产能力。上述是已读源码事实；关于本项目后续采用异步导出的判断属于设计建议。
