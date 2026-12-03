# 开发路线图

阶段编号严格沿用 project_spec.md。产品第一阶段的 DeepResearch 目标跨多个 Phase；Phase 1 专指最小 Agent Loop。

| Phase | 目标与主要内容 | 验收摘要 | 当前状态 |
|---|---|---|---|
| 0 | Python 工程、测试工具、日志/环境配置、文档、模块边界 | 可安装启动；基础测试执行成功；密钥不进入 Git | 基线已提交，用户已授权进入 Phase 1 |
| 1 | LLM Client、Message、Tool Call、Registry、Executor、Loop；calculator/datetime | 连续两次工具调用、结果回传、最终回答、步数限制、工具异常可处理 | 实现与离线验证完成；真实模型验收待配置 |
| 2 | Tool Runtime 校验、超时、重试、权限、幂等与执行结果 | 参数错误/失败/超时/重复调用有明确处理 | 已实现并离线验证；进程内幂等与协作超时，见 phase_2_tool_runtime.md |
| 3 | SQLite + SQLAlchemy Session、事件、Context 组装/预算/压缩 | 隔离、重启读历史、上下文有界且保留关键任务信息 | 已实现并离线验证；固定任务字段保留、有损摘要，见 phase_3_session_context.md |
| 4 | Memory 提取、存储、检索、更新、删除、冲突处理 | 跨会话检索、可更新删除、相关性控制 | 已实现并离线验证；显式学习、关键词检索，见 phase_4_memory_system.md |
| 5 | Planning、依赖调度、Checkpoint、Interrupt/Resume/Recovery | 中断后重启继续；完成步骤不无条件重做 | 已实现并离线验证；不确定副作用须核对，见 phase_5_planning_recovery.md |
| 6 | Trace、日志、Token/成本/延迟指标、30–50 条评测任务 | 统一运行评测，输出结构化结果及失败案例 | 已实现并离线验证；36/36 场景通过，见 phase_6_observability_evaluation.md |
| 7 | Research 应用、搜索、阅读、来源、引用、报告 | 复杂技术问题完成搜索到报告全链路且保留轨迹 | 实现与离线验证完成；真实联网模型质量待验收，见 phase_7_research_agent.md |
| 8 | FastAPI、Docker、并发、连接池、Metrics、Gateway、Benchmark | 服务独立启动；统计并发延迟、吞吐、Token 成本 | 未开始 |

Coding Agent、Multi-Agent 与 LLM Serving 为后续扩展，不纳入当前实现。每阶段开工前提交设计、数据结构、文件清单、测试方案，等待用户确认。详细验收条件以原始规范为准，不因本表摘要而缩减。
