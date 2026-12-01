# 当前项目状态

更新时间：2026-12-01（Asia/Shanghai）。

## 当前阶段与分支

- Phase 2 Tool Runtime：已完成实现、离线验证、自审和文档更新。用户已授权本地 Git 提交。
- 当前独立分支：phase-2-tool-runtime，从 Phase 1 的 f241c9f 创建。
- Phase 1 实现提交：386b957；其分支已推送 origin，尚未合并 main。
- Phase 0 基线：70d4341；初始规范提交：ce08faa。
- Phase 2 的最终提交见本分支 git log；本阶段仅提交本地，不推送、不合并、不创建 Tag。

## 已完成

- Registry 注册/注销、独立快照、注册代次、按宿主权限过滤可见工具。
- 参数模型统一生成 Schema 与执行前严格校验；拒绝重复 JSON 键及非有限数字。
- ExecutionPolicy 单次协作超时、有限次数重试、指数退避；只重试明确临时故障及安全工具。
- ExecutionContext 宿主权限和业务作用域；执行及缓存读取前检查权限。
- 标准 ToolResult：错误分类、尝试次数、耗时、缓存标记及当前 call_id。
- ExecutionStore：进程内同键重放、参数/工具冲突、并发合并、取消隔离、不确定中断记录与容量控制。
- Agent Loop 接入权限、宿主业务键和结果元数据；保持原有串行调用及重复 call_id 检查。
- 离线 tool_runtime.py 演示；单元及集成回归测试。
- Phase 2 模块设计、学习记录、审查、数据模型和 Harness 注册/执行入口源码对照。

## 实际测试证据

2026-12-01，Windows / Python 3.12.14，项目 .venv/Scripts/python.exe。

| 检查 | 结果 |
|---|---|
| 升级后原有 Registry/Executor/内置工具 | 24 passed |
| Runtime 与 Loop 初轮模块测试 | 44 passed |
| 最终全量 pytest（含入口校验补充） | 114 passed, 1 skipped |
| ruff check / format --check | 通过 |
| mypy strict | 通过，35 个源码/测试/示例文件 |
| tool_runtime.py 离线演示 | 重试成功、缓存复用、冲突、拒绝；handler 合计执行两次 |
| build | sdist 与 wheel 构建成功 |

入口校验补充后已完成上述最终回归。真实模型测试显式跳过；未调用真实模型。本阶段未执行跨平台、跨 Python 版本或进程重启恢复验收。

## 审查与限制

详见 phase_2_review.md 和 known_issues.md。自审未发现当前能力范围内未解决的 Critical/High/Medium 阻塞问题。

超时依赖可信工具配合取消，不能强制终止阻塞代码。权限不是沙箱。幂等仅对当前 Executor 的单事件循环有效，记录默认最多 1024 条，满后拒绝新键；单条输入输出没有字节预算。retry_safe 依赖工具作者保证外部业务语义，不能承诺 exactly-once。

Session、Memory、Context 压缩、Checkpoint、Recovery 尚未实现。Search/Web Fetch/Document Read/File Search/Code Execution 已定义分类，不代表已实现生产工具。Phase 1 Loop 的 Harness 深入对照仍待补齐，Phase 2 仅完成注册和执行入口对照，未审计完整 pipeline。

## 下一步

1. 阅读 phase_2_tool_runtime.md，运行 examples/tool_runtime.py，理解权限、重试与幂等键的边界。
2. 配置真实模型凭据后，按 README 显式执行真实模型验收。
3. Phase 3 Session 与 Context Management 先提交设计并等待确认；本次不进入下一阶段。
