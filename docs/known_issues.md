# 已知问题与技术债

区分环境限制、工程债与计划能力；“未实现的后续阶段”不是当前缺陷。每次关闭条目需附验证证据。

| ID | 类别 / 状态 | 内容 | 后续处理 |
|---|---|---|---|
| ENV-001 | 环境限制 / 已绕过 | 本机全局 python 为 Windows Store 占位命令；.venv 基于 Codex 附带 Python 3.12.14 | 当前使用 .venv；长期建议独立安装 Python，重建虚拟环境 |
| QA-001 | 验证限制 / 开放 | 本次仅 Windows Python 3.12 实测；声明最低 3.11，尚无多版本/多平台 CI 证据 | 后续工程任务加入 3.11 及 Linux CI |
| DEP-001 | 工程债 / 开放 | requirements-dev.lock 是 pip 版本快照，没有哈希；隔离构建依赖尚未完整锁定 | 需要跨平台可复现发布时再评估统一锁定工具 |
| REF-001 | 学习待办 / 开放 | Harness 仅核实本地版本和 Loop README，尚未深入源码 | Phase 1 按真实路径进行源码与测试对照 |

当前不具备 Agent、工具、Session、Context、Memory、Planning、Recovery、Trace、Evaluation 或 API。这些能力按 roadmap 实现，不算 Phase 0 验收通过项。

`.env` 不自动加载是显式设计，当前只有 AGENT_LOG_LEVEL 读取进程环境。启动日志不是审计日志，消息历史也不是 Checkpoint。当前无已确认的业务代码缺陷，因为尚未实现业务模块。
