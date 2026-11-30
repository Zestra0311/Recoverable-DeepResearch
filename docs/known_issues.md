# 已知问题与技术债

区分环境限制、工程债与计划能力；“未实现的后续阶段”不是当前缺陷。每次关闭条目需附验证证据。

| ID | 类别 / 状态 | 内容 | 后续处理 |
|---|---|---|---|
| ENV-001 | 环境限制 / 已绕过 | 本机全局 python 为 Windows Store 占位命令；.venv 基于 Codex 附带 Python 3.12.14 | 当前使用 .venv；长期建议独立安装 Python，重建虚拟环境 |
| QA-001 | 验证限制 / 开放 | 本次仅 Windows Python 3.12 实测；声明最低 3.11，尚无多版本/多平台 CI 证据 | 后续工程任务加入 3.11 及 Linux CI |
| DEP-001 | 工程债 / 开放 | requirements-dev.lock 是 pip 版本快照，没有哈希；隔离构建依赖尚未完整锁定 | 需要跨平台可复现发布时再评估统一锁定工具 |
| REF-001 | 学习待办 / 开放 | Harness 仅核实本地版本和 Loop README，尚未深入源码 | Phase 1 按真实路径进行源码与测试对照 |

Phase 1 已实现最小 Agent 与两个工具；Session、Context、Memory、Planning、Recovery、Trace、Evaluation、API 仍按后续阶段实现。

`.env` 不自动加载是显式设计，真实示例读取 OPENAI_API_KEY、OPENAI_MODEL、可选 OPENAI_BASE_URL，启动检查读取 AGENT_LOG_LEVEL。启动日志不是审计日志，消息历史也不是 Checkpoint。本阶段审查见 phase_1_review.md；没有已确认的范围内阻塞代码问题。

## Phase 1 验证限制（2026-12-01）

- LIVE-001：未配置模型凭据，真实模型冒烟未执行；离线测试不能替代模型自主调用验收。设置凭据与 AGENT_RUN_LIVE=1 后运行 pytest -m live。
- COMPAT-001：实现非流式 Chat Completions function tools；仅假 HTTP 验证协议，目标兼容服务仍需实测，不宣称支持所有推理模型扩展字段。
- calculator 使用浮点；datetime 固定 UTC；任意精度计算和时区选择不在当前目标内。
- max_steps 限制模型请求次数，不是总耗时、工具次数或 token 限制。非合作工具可能阻塞，运行期间应保持 Registry 配置不变；通用超时/并发/幂等以后实现。
