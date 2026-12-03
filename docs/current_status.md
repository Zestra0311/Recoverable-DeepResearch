# 当前项目状态

更新时间：2026-12-03（Asia/Shanghai）。

## 当前阶段与分支

- Phase 7 Research Agent：实现、离线测试、自审和文档完成；真实联网模型质量验收待配置执行。
- 分支 phase-7-research-agent，基于 Phase 6 的 36c2f70。
- 独立 worktree：../Recoverable-DeepResearch-phase7，保留既有 Phase 5/6 工作目录。
- 用户已确认设计并授权完成后提交推送，不合并或创建 Tag。最终同步状态以 git log / git status 为准。

## 已完成

- SearchProvider 与 Brave Search 适配器；公网 HTTP(S) 抓取、固定 DNS 地址连接、重定向/大小/超时控制。
- HTML、TXT、Markdown、文本 PDF 提取，受控本地文件根目录和分页阅读。
- 按 run/user 隔离的不可变来源、内容哈希、获取时间、证据定位和读取记录。
- 多步研究规划与调度、既有检查点/恢复复用、offline/live 模式校验。
- 报告引用校验、Markdown 导出、无效报告状态、研究历史和 CLI。
- 离线示例、新进程续跑测试、设计/学习、自审及真实 Harness 源码对照。

## 最近测试证据

2026-12-03，Windows / Python 3.12，PYTHONPATH 指向本 worktree/src。

| 检查 | 结果 |
|---|---|
| 全量 pytest | 209 passed, 1 skipped（25.81 秒） |
| 新增研究测试 | 34 项通过 |
| 原有统一评测 CLI | 36/36，data/phase7-regression/report.json |
| Ruff check / format --check | 通过，128 文件 |
| mypy strict | 通过，96 文件 |
| build | sdist 和 wheel 成功，包含 research 与 applications |
| 离线研究 CLI | COMPLETED，生成引用报告，保留来源/检查点/Trace |
| git diff --check | 通过 |

未检测到 OPENAI_MODEL、OPENAI_API_KEY、BRAVE_SEARCH_API_KEY 配置，未执行真实 Brave/模型端到端验收。测试通过不代表真实研究质量通过。新增研究子进程测试为正常中断后的新解释器续跑；原有 Runtime 测试继续覆盖硬退出窗口。

## 已知问题

本阶段受信任本地应用范围内无已知未解决 Critical/High。Medium：PDF/DNS 线程无强制取消和资源沙箱；语义与真实研究质量未验收；分库写入与总容量治理；INVALID_REPORT 无专用修订；初始 Planner 请求未并入运行 Trace。Low：HTML/编码/布局能力有限，历史无时间分页。详见 known_issues.md、phase_7_review.md。

## 下一步

1. 配置真实模型与 Brave Search，以规范中的复杂技术问题运行 --live，检查来源覆盖、结论准确性和引用蕴含。
2. 阅读 phase_7_research_agent.md，对照来源入库与 journal 的故障窗口。
3. Phase 8 服务化未开始，先设计与确认；公开上传前补充解析进程隔离。
