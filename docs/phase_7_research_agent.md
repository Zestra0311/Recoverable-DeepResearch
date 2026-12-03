# Phase 7：可恢复 Research Agent

2026-12-03 用户确认方案并授权开发、完成后推送。分支 phase-7-research-agent，基于 Phase 6 的 36c2f70，独立 worktree ../Recoverable-DeepResearch-phase7。

## 问题背景

Runtime 已能规划、调用工具和恢复，但计算器演示没有资料来源，不能承担研究应用。搜索摘要、实际阅读的证据和最终结论必须分开：模型生成一个看似正确的链接，不代表它读过链接中的内容。

## 设计与调用关系

ResearchAgent 组合现有 TaskPlanner、TaskScheduler、AgentLoop、CheckpointStore、ContextManager 和 Tracer；不另写执行循环。模型生成最多 8 个研究任务，宿主增加依赖所有研究任务的 research_report 节点。工具可以在任意节点用于补充证据，串行 DAG 保留已有恢复语义。

```mermaid
flowchart TD
    Q[问题] --> P[TaskPlanner + 宿主报告节点]
    P --> S[TaskScheduler / Checkpoint]
    S --> L[AgentLoop / Context预算]
    L --> Search[search / BraveSearch]
    L --> Fetch[fetch / WebFetcher]
    L --> Doc[read_document]
    Fetch --> Store[(SourceStore)]
    Doc --> Store
    Store --> Read[read_source 分页证据]
    Read --> L
    L --> R[JSON报告]
    R --> V[引用存在及读取记录校验]
    V --> H[历史查询 / Markdown导出]
    S -.事件.-> T[JSONL Trace]
```

## 数据结构与文件

| 文件 | 责任 |
|---|---|
| applications/research_agent.py | 创建、运行、恢复、历史查询和报告导出 |
| research/models.py | SearchResult、Source、Evidence、Claim、ResearchReport、ResearchRun |
| research/search.py | SearchProvider 协议和 Brave Search 真实适配器 |
| research/fetch.py | HTTP(S) 公网抓取、DNS 地址校验与固定连接地址 |
| research/reader.py | HTML、UTF-8 文本、Markdown、文本 PDF 提取 |
| research/store.py | 按 run/user 隔离的不可变来源快照与证据读取记录 |
| research/sources.py | search/fetch/read_document/read_source 注册与参数校验 |
| research/report.py | 引用校验及安全文本渲染 |
| research/offline.py | 明确标注的确定性模型、搜索、抓取夹具 |
| research/cli.py | 命令行运行、续跑、历史和导出 |

路径均位于 src/agent_runtime 下。ResearchRun 的权威状态来自现有 Checkpoint；报告为最终节点输出，不另存容易漂移的状态副本。应用状态 INVALID_REPORT 表示调度已结束但结构或引用未通过，不能报告研究成功。

Source ID 为规范化来源地址与原始内容哈希的摘要；Evidence ID 追加块编号，保存原文、页码/段落/偏移。相同 run/user/请求地址首次快照获胜。URL 只规范化主机、默认端口与 fragment，不擅自删除查询参数。重定向地址不同仍可能产生多个来源记录。

## 执行与恢复顺序

1. 校验问题及用户，生成并校验 DAG，创建 Session 与 Checkpoint。
2. search 返回发现线索；摘要不能作为引用。fetch 或 read_document 持久化来源，再返回 source_id。
3. read_source 每次返回最多 3 个、每个最多 2000 字符的证据块，提供 next_offset；读取记录先持久化，再返回工具结果。
4. 工具结果由原 DurableJournal 保存，节点完成由 Scheduler 保存。来源入库后、工具结果入库前中断时，重试按地址复用来源；不重新覆盖快照。
5. 模型输出 JSON 报告；每个 Claim 至少关联一个本任务存在且已通过读取工具暴露的 Evidence ID。报告不接受模型提供的任意链接当作真实引用。
6. 恢复复用已完成节点和已确认工具结果。硬退出 owner 接管仍要求宿主确认旧进程已停止。CLI 持久化 offline/live 执行模式约束，禁止误用另一模式恢复。

跨 Sources 与 Checkpoint 的提交不是原子事务。先写来源再保存工具结果使中断最多遗留未使用来源；不会将缺失来源当作成功引用。读取记录表示工具已准备暴露证据，不证明模型理解过内容。

## 预算与边界

- 每计划最多 8 个研究节点加 1 个报告节点，每节点累计最多 12 次模型请求；沿用三次失败任务尝试预算。
- 每任务最多 40 个来源；文档最多 2 MB、20 万提取字符、2000 个块；PDF 最多 100 页，不支持加密 PDF 或 OCR。
- 每次搜索最多 10 条。工具 timeout 为 50 秒；WebFetcher 外层 45 秒，正文读取 40 秒总截止预算、socket 单次最多 10 秒，最多四次 HTTP 请求。
- HTTP(S) 仅默认端口；拒绝私网、回环、链路本地、组播、保留地址；每跳重新解析并检查全部 DNS 结果。连接固定到已检查 IP，HTTPS 仍使用原主机校验证书与 SNI，无隐式环境代理。
- 文档根目录由宿主提供，模型只能读取根目录下允许格式的文件；不是抵抗恶意本地进程替换文件的操作系统沙箱。
- 外部内容按不可信数据处理，报告文本转义。提示注入防护是提示与工具权限边界，不承诺模型不会受内容误导。
- Context 使用现有字节预算估计，窗口 32768、输出保留 4096；不意味着精确 tokenizer。必需依赖超限明确失败。

## 使用

在本 worktree 建立虚拟环境并安装 `pip install -e ".[dev]"`。新增依赖 httpx 为搜索 HTTP 客户端，pypdf 为文本 PDF 解析；没有引入 Agent 框架。依赖锁文件记录本机安装快照。

```powershell
python -m agent_runtime.research.cli --data data/research-offline
python -m agent_runtime.research.cli --data data/research-offline --interrupt-after gather
# 将上条输出的 run_id 替换为实际值：
python -m agent_runtime.research.cli --data data/research-offline --resume <run_id>
python -m agent_runtime.research.cli --data data/research-offline --history
python -m agent_runtime.research.cli --data data/research-offline --export <run_id>
```

离线夹具始终研究固定的 recovery 文本，不验证任意输入问题的语义。不要用更换问题文本冒充多个真实研究案例。

真实运行读取环境 OPENAI_API_KEY、OPENAI_MODEL、BRAVE_SEARCH_API_KEY，可选 OPENAI_BASE_URL；不自动读取 .env。配置后显式启用：

```powershell
python -m agent_runtime.research.cli "vLLM 的 KV Cache 管理机制是什么？" --live --data data/research-live
python -m agent_runtime.research.cli --live --data data/research-live --resume <run_id>
```

`--documents <directory>` 开启本地文档工具，`--retry-failed` 显式重试失败任务，`--abandoned-owner <owner>` 仅在确认旧进程停止后使用。INVALID_REPORT 保留原始输出供检查，当前没有自动修订报告的专用流程，需创建新研究。退出码 0 完成或按请求中断；1 任务失败/报告无效；2 配置或输入错误。

## 学习与验收

先阅读 sources.py 的 fetch_tool/read_tool，再观察 tests/integration/test_research.py 的重开数据库和子进程续跑。对比“来源已保存但 journal 未保存”与“journal 已保存但节点未完成”两种窗口：前者靠来源幂等，后者靠 Runtime journal；二者都不依赖 Trace 来决定重放。

来源和所有节点原始输出保存在 SQLite，运行/恢复事件在 trace-<run_id>.jsonl；初始 Planner 请求当前不写入这个运行 Trace，生成后的计划完整保存在 Checkpoint。日志仍为尽力写入，不是恢复或完整审计依据。

离线测试覆盖机制，真实复杂技术问题的搜索覆盖、规划质量、引用蕴含和结论准确率仍待联网模型验收。官方协议依据：[Brave Search](https://api-dashboard.search.brave.com/documentation/services/web-search)、[pypdf 提取文本](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)、[Python HTTP client](https://docs.python.org/3/library/http.client.html)。
