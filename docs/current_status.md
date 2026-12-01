# 当前项目状态

更新时间：2026-12-01（Asia/Shanghai）。

## 当前阶段与分支

- Phase 1：六个目标模块与 calculator/datetime 已实现，离线验证、代码审查和文档更新完成；真实模型验收尚未执行。
- 当前独立分支：phase-1-agent-loop。
- Phase 0 基线提交：70d4341，保留在 phase-0-initialization。Phase 1 从该基线创建，代码及文档保存为独立提交；具体交付提交见本分支 git log。
- 初始仓库 commit：ce08faa5963eb44d6a3dc763d67b64fb21c7f615。
- 已按用户指令推送到 origin/phase-1-agent-loop，并设置远端跟踪；Phase 1 实现提交为 386b957。未合并、未创建 Tag。

## 已完成

- Message/ToolCall：角色约束、原始参数、调用 ID 关联与重复检查。
- LLMClient Protocol / OpenAICompatibleClient：非流式工具协议、异常转换、显式网络超时、无自动重试、调用方关闭 SDK。
- ToolRegistry：实例级注册、重复名称拒绝、Schema 隔离。
- 基础 ToolExecutor：JSON object 参数解析、工具调用、错误结果回传、取消传播。
- calculator：有限浮点四则运算；datetime：UTC 时间、注入时钟。
- AgentLoop：单次独立消息、串行工具、多轮模型请求、completed/max_steps/failed。
- 离线脚本演示、真实模型入口、假 HTTP 的实际 SDK 集成测试、显式启用的真实模型验收测试。
- 按模块测试后完成严格检查与审查，更新 README/roadmap/architecture/data_model/设计决策/学习记录/已知问题。
- MANIFEST.in 将示例、测试和文档纳入 sdist；独立 wheel 环境完成导入、启动及两工具演示。

## 实际测试证据

日期：2026-12-01；Windows / Python 3.12.14。使用项目 .venv/Scripts/python.exe。

| 检查 | 实际结果 |
|---|---|
| Phase 0 开工基线 pytest | 10 passed |
| Message 模块单测 | 10 passed |
| LLM Client 初版模块单测 | 10 passed；后续补充 4 个畸形调用用例 |
| Registry 模块单测 | 2 passed |
| Executor / 内置工具单测 | 22 passed |
| Loop 初版模块单测 | 15 passed；后续补充批内失败继续执行 |
| SDK + Loop + 两工具集成 | 1 passed；datetime → calculator → 最终 24312，3 次请求 |
| 全量 pytest | 76 passed, 1 skipped；跳过显式真实模型验收 |
| ruff check / format --check | 通过 |
| mypy（strict） | 通过，29 个源码/测试/示例文件 |
| pip install -e ".[dev]" / pip check | 安装成功，无依赖冲突 |
| build | sdist 与 wheel 构建成功 |
| 独立 .venv/phase1-wheel-smoke 安装 wheel | 成功 |
| 独立环境 python -I examples/basic_agent.py --offline | completed，3 次请求，2026 × 12 = 24312 |
| 独立环境 python -I -m agent_runtime | 启动成功 |
| git diff --check / project_spec 原文 | 通过 / 无变更 |

真实环境未配置 OPENAI_API_KEY、OPENAI_MODEL、OPENAI_BASE_URL（仅检查是否存在，未输出密钥）。真实模型选择工具与最终答案的验收没有执行，不能用上述离线测试代替。

## 审查与限制

见 phase_1_review.md。Critical/High/Medium 阻塞代码问题未发现。主要限制：真实模型/兼容服务未验证，仅 Windows 3.12 实测，版本快照不提供跨平台哈希锁定。calculator 使用浮点，datetime 固定 UTC。max_steps 不是硬时间预算，不限制工具总数。

Session、Memory、Context 压缩、Checkpoint、Recovery、通用工具超时/重试/权限/幂等仍未实现。本阶段无此能力声明。Harness 源码深入对照仍为 REF-001 学习待办，未将初读结论当作源码验证。

## 下一步

1. 用户查看 Phase 1 分支和设计/审查文档。
2. 配置实际模型凭据，按 README 显式运行真实模型验收。
3. 未获得新阶段设计确认前，不进入 Phase 2。
