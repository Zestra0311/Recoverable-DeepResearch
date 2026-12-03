# Phase 6 离线评测结果

2026-12-03，Windows / Python 3.12；使用项目虚拟环境，PYTHONPATH 指向本工作目录 src。

命令：`python -m agent_runtime.evaluation.runner --output data/phase6-final`。

- 场景：36；通过：36；失败：0。六类各 6 条。
- 场景通过率：100%；恢复场景通过率：100%。
- 工具派发成功率：79.1667%，包含 5 个预期失败，不是评测失败。
- 平均模型请求：2.2222；平均工具派发：0.6667。
- 全部场景 telemetry_complete=true。Token/费用/TTFT 不可用，报告保留 null。
- 全量 pytest：175 passed, 1 skipped（21.53 秒）；真实模型测试未启用。
- Ruff check、format --check（108 文件）、mypy strict（81 文件）、build 均通过。

报告正文、每例 JSONL 位于本地 data/phase6-final，受 .gitignore 排除。只提交此汇总，不提交运行日志/数据库。该报告验证 Runtime 确定性行为，不表示真实模型任务成功率或生产吞吐性能。失败报告另由故意失败的单元测试验证。
