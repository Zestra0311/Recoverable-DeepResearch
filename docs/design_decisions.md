# 设计决策记录

状态区分：已采用 / 提议待确认 / 已替代。每条记录背景、决策、原因、代价与验证方式；修改决策保留原记录并说明替代关系。

## ADR-001：独立工程与 src 布局（已采用，2026-12-01）

仓库初始仅含 README 与项目规范。克隆到独立 Recoverable-DeepResearch 目录，不复用旁边 recoverable-agent 的业务实现。使用 src/agent_runtime，避免测试只因工作目录导入成功。代价是测试前必须安装包；通过 editable 安装及独立 wheel 安装验证。

## ADR-002：Python 3.11+ 与按需依赖（已采用）

遵循项目规范最低版本。本次环境 Python 3.12.14，不代表已测所有支持版本。Phase 0 运行时只使用标准库；pytest、ruff、mypy、build 为开发依赖，setuptools 为构建依赖。暂不安装 FastAPI、SQLAlchemy 或模型 SDK，待对应模块设计确认后说明必要性并引入。

## ADR-003：单 Agent 与阶段审批（已采用）

先建立可验证的串行执行链路，不使用 Agent 框架替代核心机制。每次一个模块；新核心模块先设计后等待用户确认。代价是初始迭代较慢，收益是用户可掌握数据模型与可靠性边界。

## ADR-004：配置和日志最小化（已采用）

入口读取 AGENT_LOG_LEVEL，标准库 logging 输出基础诊断；不自动读取 .env，不在导入时配置 root logger。非法值返回失败且不回显原值。后续服务需单独配置结构化日志、上下文关联与脱敏；当前不宣称具备 Trace。

## ADR-005：文档事实与设计分开（已采用）

project_spec 是需求依据；roadmap 管阶段；current_status 管当前执行事实；known_issues 管缺陷/限制；模块方案明确标注待确认。Harness 结论必须引用已读取源码和版本，不把规范内概念路径当作真实文件。

## ADR-006：最小 Loop 接口（已采用，2026-12-01）

异步 LLM 接口、串行工具执行、消息与调用 ID 明确关联、统一退出结果。Phase 1 暂不自动重试或持久化；Phase 2 加入工程工具执行，Phase 5 设计可恢复协议。详见 phase_1_agent_loop.md。

## ADR-007：内部模型与 SDK 适配分离（已采用，2026-12-01）

内部 Message/ToolCall 用 Pydantic，Client 用 Protocol；适配器借用 SDK 客户端，调用方管理连接池生命周期。OpenAI SDK 处理网络而不处理 Agent 调度，禁用隐藏重试，显式 30 秒请求超时。工具元数据与 handler 分离；测试通过 HTTP MockTransport 验证实际 SDK 序列化。

## ADR-008：Phase 1 边界和验证分层（已采用）

calculator 是有限浮点四则运算，datetime 固定 UTC；只做本阶段必需的输入校验。内存消息不等于 Session。离线脚本演示、确定性集成和显式真实模型测试分别标记；没有密钥时保留验收缺口。Phase 0 先单独保存为 70d4341，再创建 phase-1-agent-loop，避免把脚手架和业务实现混为一个提交。

## Phase 2 决策（2026-12-01）

- 继续使用 Pydantic 统一 Schema 与执行前校验，不新增依赖；有约束工具必须绑定参数模型。
- 默认 30 秒协作超时、单次尝试；仅显式安全且临时错误可重试，指数退避上限 60 秒。
- 权限由宿主 ExecutionContext 提供；模型输入不能覆盖。缓存命中前仍检查权限。
- 业务键与 call_id 分离；内存 Store 保存最终失败和不确定中断，容量满拒绝新键，不自动驱逐。
- 运行中的调用持有工具快照；注销阻止新调用，重注册代次使旧键冲突。
- Phase 1 尚未合并到 main，按已确认方案从 f241c9f 创建 phase-2-tool-runtime，保留完整阶段历史。
- 只做进程内执行保障；持久化、恢复及隔离沙箱继续按后续阶段设计。
