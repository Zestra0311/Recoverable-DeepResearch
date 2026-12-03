# 当前项目状态

更新时间：2026-12-03（Asia/Shanghai）。

## 当前阶段与分支

- Phase 4 Memory System：实现、离线验证、自审和文档完成。
- 分支 phase-4-memory-system，基于 Phase 3 的 5b78df2。
- 用户已确认方案并授权开发；2026-12-03 授权提交并推送本阶段分支。最终提交与同步状态以 git log / git status 为准；不合并或创建 Tag。
- Phase 1–3 功能保留；Phase 5 未开始。

## 已完成

- 可替换 MemoryExtractor 和 LLM JSON 提取，输入/输出上限、超时、取消、候选校验。
- 从已完成轮次的用户事件显式学习；过滤临时、低重要性、来源不存在或引用不匹配的候选。
- SQLite 用户隔离、跨会话和跨进程读取；重复键值去重、显式冲突、版本与身份条件更新删除。
- 关键词相关性排序、数量/字节限制，Session 自动检索及 Context 可选记忆预算。
- 离线/真实模式演示入口、14 项新增测试用例（含参数化）、模块设计、自审、Harness 入口对照和学习文档。

## 实际测试证据

2026-12-02，Windows / Python 3.12.16，项目 .venv/Scripts/python.exe。原虚拟环境指向已失效的旧版运行时，已更新本地 pyvenv.cfg 路径；未修改依赖声明。

| 检查 | 结果 |
|---|---|
| 全量 pytest | 143 passed, 1 skipped（7.13 秒） |
| ruff check / format --check | 通过 |
| mypy strict | 通过，56 个源码/测试/示例文件 |
| build | sdist 和 wheel 构建成功，包含 memory 模块 |
| memory_system.py | 存储 1 条 → 新会话召回 → 更新 version=2 → 删除后 0 条 |
| git diff --check | 通过 |

覆盖跨会话注入、用户隔离、来源过滤、重复提取、两连接并发插入/更新、旧身份拒绝操作重建记录、新进程读取、事务故障回滚、失败轮次拒绝学习、无效 JSON、模型错误、超时、取消和预算降级。真实模型测试显式跳过，--live 演示未执行；离线响应不能替代语义验收。

## 自审与限制

见 phase_4_review.md 和 known_issues.md。未发现 Critical/High 范围内阻塞问题；Medium 限制为同步数据库与全量扫描、词项召回与模型提取质量、删除不清理源日志。记忆引用校验不证明内容正确，敏感信息过滤不是安全保证。Store 为可信宿主接口，非认证边界。

学习显式调用且默认只处理最近成功轮次；单项事务原子，批次可能部分提交。删除不撤回运行中的上下文，也不阻止宿主重学旧日志。未实现永久遗忘、向量召回、加密、容量治理和自动工具恢复。

## 下一步

1. 阅读 phase_4_memory_system.md，运行 examples/memory_system.py。
2. 使用 --live 在目标模型上验证提取准确性、冲突和召回质量。
3. Phase 5 Planning / Checkpoint / Recovery 先提交设计，确认后开发。
