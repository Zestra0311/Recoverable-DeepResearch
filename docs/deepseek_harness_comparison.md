# DeepSeek Harness 对照记录

## 证据范围

- 参考仓库：https://github.com/deepseek-ai/deepseek-harness
- 本地相邻目录：`../deepseek-harness`（只读参考，非本项目依赖）。
- 本次核实的本地 HEAD：`4b399c39a6d1479cd84ca591b4d7c88e24d38a96`。
- 已读取：`packages/core/agent-loop/README.md` 的 Summary、What a step does 与 Design concept 开头。
- 本次属于文档级初步对照，未完成实现源码审计；不保证本地 HEAD 是上游最新版本。

原始规范中的 `core/agent-loop` 是模块简称；已确认参考仓库对应目录为 `packages/core/agent-loop`。后续函数级分析必须重新定位真实文件和符号。

## 初步对照：执行控制与工具执行分工

| 议题 | 已读取的 Harness 文档描述 | 本项目 Phase 1 提议 | 判断 |
|---|---|---|---|
| 主循环 | 模型请求、流式响应、工具执行及持久化历史 | 非流式模型请求、串行工具调用、内存消息 | 借鉴职责拆分，暂不引入流式与 Session 依赖 |
| 工具执行 | 选定 executor 负责分发、并发、取消及工具日志 | Executor 负责解析、校验和错误标准化 | 借鉴统一执行入口，并发/幂等按后续 Phase 设计 |
| 状态 | 模型可见事实记录到 Session，再派生模型输入 | Phase 1 只有每次运行独立 messages | 事件事实与模型上下文的分离值得 Phase 3 深入研究 |
| 扩展方式 | AgentFactory、上下文服务和生命周期所有权 | 构造时显式传入客户端及工具依赖 | 暂不复制插件系统，减少学习和实现负担 |

上述 Harness 行为来自该版本 README，不把它当作已通过源码验证的保证。本项目列是提议，不是已有功能。

## 后续每个模块的对照模板

1. 先描述我们面对的问题和当前实现。
2. 记录参考仓库 commit、工作区是否有修改、真实文件路径及符号。
3. 阅读相应源码和测试，说明它解决的问题。
4. 描述核心数据结构与实际执行流程，引用证据。
5. 比较本项目方案的相同点、差异及原因。
6. 分析值得借鉴的设计与当前过于复杂的部分。
7. 记录仍未验证的推断和后续实验；更新独立模块分析及本文索引。

## 阶段索引

Phase 1 Loop；Phase 2 Tools；Phase 3 Session/System Prompt；Phase 4 Memory；Phase 5 Agent 生命周期与恢复；Phase 6 Trace；Phase 8 Sandbox/模型适配。Phase 2 已完成注册与执行入口源码对照，详见 [Phase 2 对照](phase_2_harness_comparison.md)；其余仍待对应阶段开展。


## Phase 6（2026-12-03）

已核对本地 commit 4b399c39a6d1479cd84ca591b4d7c88e24d38a96 的 SessionTelemetryRecord 与 SessionTelemetryCoordinator：观测副本、redaction、交接游标、异常隔离。详细事实、路径和本项目取舍见 [Phase 6 对照](phase_6_harness_comparison.md)。
