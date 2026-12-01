# 当前项目状态

更新时间：2026-12-01（Asia/Shanghai）。

## 当前阶段与分支

- Phase 3 Session 与 Context Management：实现、离线验证、自审及文档完成。
- 分支 phase-3-session-context，基于 Phase 2 提交 b178548。
- 用户已授权开发、提交和推送；最终提交和同步状态以 git log / git status 为准。不合并或创建 Tag。
- Phase 1/2 能力保留；Phase 4 未开始。

## 已完成

- SQLAlchemy + SQLite 元数据、追加事件、单调序号、事务与运行所有权。
- 多轮上下文、user/session 隔离、新进程读取、异常退出占用保护。
- Loop 历史与持久化回调、工具执行前调用事件提交。
- 每轮消息/工具 Schema 预算、输出空间预留、整轮裁剪、有来源的有损摘录；目标/约束固定保留。
- 离线演示、测试、设计、自审、Harness 入口对照和学习文档。

## 实际测试证据

2026-12-01，Windows / Python 3.12.14，项目 .venv/Scripts/python.exe。

| 检查 | 结果 |
|---|---|
| 最终全量 pytest | 129 passed, 1 skipped |
| ruff check / format --check | 通过 |
| mypy strict | 通过，48 个源码/测试/示例文件 |
| build | sdist 和 wheel 构建成功 |
| session_context.py | 8 轮，压缩后输入估算 1986 字节；重开读取 16 条消息和 32 条事件 |

新增测试覆盖新进程读历史、os._exit 异常退出占用、连接竞争、并发拒绝、事务故障回滚、存储失败阻止工具副作用、工具历史反序列化、取消、模型失败、预算超限和消息配对。

真实模型测试显式跳过，未调用真实模型；未验证跨平台、多 Python 版本、高并发吞吐或工具恢复。

## 自审与限制

详见 phase_3_review.md 和 known_issues.md。未发现 Critical/High 问题。Medium 限制为同步数据库 IO、全历史读取与逐轮裁剪性能、供应商 Token 估算和摘要精度。

关键任务字段需宿主显式设置 objective/constraints；有损摘录不保证保留任意聊天事实。预算采用保守 UTF-8 字节估算，输出预留不限制供应商生成长度。日志明文存储，磁盘和宿主内存无配额。

完成轮次进入后续模型历史；失败/取消轨迹仍可查询。崩溃占用需确认旧运行停止、检查工具副作用后显式放弃。工具幂等仍仅进程内有效；Session 历史不是 Checkpoint 或 Recovery。Memory、Planning、Recovery、Trace、API 尚未实现。

## 下一步

1. 运行 examples/session_context.py，阅读 phase_3_session_context.md。
2. 配置真实模型进行语义与预算校准验收。
3. Phase 4 Memory System 先提交设计并确认，再开始实现。
