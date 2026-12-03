# 当前项目状态

更新时间：2026-12-03（Asia/Shanghai）。

## 当前阶段与分支

- Phase 6 Observability / Evaluation：实现、离线评测、自审与文档完成，保留 Phase 1–5。
- 分支 phase-6-observability-evaluation，基于 Phase 5 的 02d3ca7。
- 独立 worktree：../Recoverable-DeepResearch-phase6；原仓库保留第五阶段工作目录。
- 用户已确认方案并授权开发、提交和推送；不合并主分支或创建 Tag。最终同步状态以 git log / git status 为准。

## 已完成

- ContextVar 关联 Trace/Session/Task/Step，父子 span、模型/工具请求与结果、错误、重试、Checkpoint 和恢复事件。
- 默认元数据采集、可选限长正文、JSONL sink 异常隔离、有界内存和完整性统计。
- 实际请求/派发/缓存/重试/恢复、延迟、供应商 usage、Decimal 估算费用；未知项保留 null。
- 六类共 36 条离线评测、统一 CLI、结构化报告与失败案例、新进程恢复及 Trace 关联。
- 离线及显式 --live 观测示例，设计/指标口径/学习文档、Harness 实际源码对照。

## 最近测试证据

2026-12-03，Windows / 项目 Python 3.12 环境，PYTHONPATH 指向本 worktree/src。

| 检查 | 结果 |
|---|---|
| 全量 pytest | 175 passed, 1 skipped（21.53 秒） |
| 独立评测 CLI | 36/36，失败列表为空 |
| Ruff check / format --check | 通过，108 文件 |
| mypy strict | 通过，81 文件 |
| build | sdist 和 wheel 成功，包含 observability/evaluation |
| 离线观测示例 | completed，2 次模型请求，1 次工具调用 |
| git diff --check | 通过 |

真实模型测试跳过，--live 未执行；脚本模型不代表模型语义质量。测试覆盖详见 phase_6_review.md，评测结果见 phase_6_evaluation_report.md。

## 已知问题

无本次范围内未解决的 Critical/High。Medium：同步日志/数据库、日志磁盘容量治理、正文权限与脱敏、真实模型质量待验证。TTFT 为 null，价格表不覆盖复杂供应商计费。观测不是恢复依据或完整审计保证。详见 known_issues.md。

## 下一步

1. 阅读 phase_6_observability_evaluation.md 并运行统一评测和观测示例。
2. 按需显式运行 --live 检查目标模型用量及工具遵从性。
3. Phase 7 Research Agent 先提出设计、确认后开发。
