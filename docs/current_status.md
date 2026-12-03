# 当前项目状态

更新时间：2026-12-03（Asia/Shanghai）。

## 当前阶段与分支

- Phase 5 Planning / Checkpoint / Recovery：实现、离线验证、自审和文档完成。
- 分支 phase-5-planning-recovery，基于 Phase 4 的 98dc6d2。
- 用户已确认设计，并明确授权开发完成后提交、推送到仓库；不合并或创建 Tag。最终提交与同步状态以 git log / git status 为准。
- Phase 1–4 功能保留；Phase 6 未开始。

## 已完成

- 结构化模型规划、DAG 校验、串行依赖调度、六态任务、依赖结果传递。
- SQLite 原子快照、版本/owner CAS、指定节点中断、协作取消、强制退出后的显式接管。
- Loop 保存累计预算和待处理工具批次；工具意图/结果持久化，恢复复用已确认结果。
- 不确定安全工具有界重试；非安全工具暂停，宿主按版本确认结果后继续；权限和工具 revision 重查。
- SessionManager.planning 接入现有 Session、Context、Memory；离线及显式 --live 演示。
- 新增 23 项测试（含参数化），模块设计、自审、Harness 对照、决策及学习记录。

## 实际测试证据

2026-12-03，Windows / Python 3.12.16，项目 .venv/Scripts/python.exe。

| 检查 | 结果 |
|---|---|
| 全量 pytest | 166 passed, 1 skipped（16.96 秒） |
| ruff check / format --check | 通过 |
| mypy strict | 通过，67 个源码/测试/示例文件 |
| build | sdist / wheel 构建成功，包含 planning 和 recovery 模块 |
| git diff --check | 通过 |
| 离线 planning_recovery.py | INTERRUPTED → 重新打开数据库 → COMPLETED，37 * 19 = 703 |
| 硬退出恢复 | 子进程 os._exit(23/24)，新进程恢复；已确认工具不重复，非安全不确定工具暂停核对 |

真实模型测试显式跳过，--live 演示未执行，离线响应不代表真实规划或回答质量。

覆盖无效 DAG、模型错误/超时、工具超时、失败重试、预算累计、权限撤销、revision 变化、取消、用户隔离、两连接并发抢占、旧持有者拒写、数据库故障回滚、结果已落盘但消息未推进的重放。

## 自审与限制

详见 phase_5_review.md 和 known_issues.md。未发现未解决的 Critical/High 范围内阻塞问题。主要 Medium 限制为外部副作用不具备跨系统事务、接管依赖宿主确认旧进程停止、同步 SQLite 与全量快照、真实模型规划质量未验证。

不承诺任意工具 exactly-once，不实现自动租约接管、分布式调度或自动数据迁移。普通 Session 历史仍不是 Checkpoint；计划结果保存在计划快照，不自动写回普通 Session 或学习 Memory。工具版本需宿主维护。

## 下一步

1. 阅读 phase_5_planning_recovery.md，运行 examples/planning_recovery.py。
2. 在目标模型上显式运行 --live，评估任务分解、依赖合理性和工具遵从性。
3. 按规范先确认 Phase 6 Observability / Evaluation 设计，再开发。
