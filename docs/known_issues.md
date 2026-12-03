# 已知问题与技术债

区分环境限制、工程债与计划能力；“未实现的后续阶段”不是当前缺陷。每次关闭条目需附验证证据。

| ID | 类别 / 状态 | 内容 | 后续处理 |
|---|---|---|---|
| ENV-001 | 环境限制 / 已绕过 | 本机全局 python 为 Windows Store 占位命令；2026-12-02 修复运行时升级失效的 .venv 路径，当前 Python 3.12.16 | 当前使用 .venv；长期建议独立安装 Python，重建虚拟环境 |
| QA-001 | 验证限制 / 开放 | 本次仅 Windows Python 3.12 实测；声明最低 3.11，尚无多版本/多平台 CI 证据 | 后续工程任务加入 3.11 及 Linux CI |
| DEP-001 | 工程债 / 开放 | requirements-dev.lock 是 pip 版本快照，没有哈希；隔离构建依赖尚未完整锁定 | 需要跨平台可复现发布时再评估统一锁定工具 |
| REF-001 | 学习待办 / 开放 | Phase 1 Loop 仍仅初读 README；Phase 2 已对照工具注册和执行入口，未审计完整 pipeline | 继续补齐 Loop/pipeline 对照；Phase 2 证据见 phase_2_harness_comparison.md |

Phase 1 已实现最小 Agent 与两个工具；Session/Context 已在 Phase 3 实现；Memory 已在 Phase 4 实现；Planning/Recovery 已在 Phase 5 实现；Trace、Evaluation、API 仍按后续阶段实现。

`.env` 不自动加载是显式设计，真实示例读取 OPENAI_API_KEY、OPENAI_MODEL、可选 OPENAI_BASE_URL，启动检查读取 AGENT_LOG_LEVEL。启动日志不是审计日志，消息历史也不是 Checkpoint。本阶段审查见 phase_1_review.md；没有已确认的范围内阻塞代码问题。

## Phase 1 验证限制（2026-12-01）

- LIVE-001：未配置模型凭据，真实模型冒烟未执行；离线测试不能替代模型自主调用验收。设置凭据与 AGENT_RUN_LIVE=1 后运行 pytest -m live。
- COMPAT-001：实现非流式 Chat Completions function tools；仅假 HTTP 验证协议，目标兼容服务仍需实测，不宣称支持所有推理模型扩展字段。
- calculator 使用浮点；datetime 固定 UTC；任意精度计算和时区选择不在当前目标内。
- max_steps 限制模型请求次数，不是总耗时、工具次数或 token 限制。非合作工具可能阻塞。Phase 2 已增加协作超时、重复请求合并及进程内幂等；注销不终止已开始的快照调用，重注册使旧业务键冲突。

## Phase 2 限制（2026-12-01）

- TOOL-001：超时需要 async handler 配合取消；不支持强制结束阻塞代码或工具创建的后台资源。未来代码执行工具需独立隔离设计。
- IDEM-001：执行记录只在单个 Executor/事件循环中有效；进程重启和多进程无保护。Phase 5 的计划执行路径另有持久化 Journal；直接 ToolExecutor 调用仍只有进程内保护。
- LIMIT-001：记录数量默认限制为 1024，但单条参数/输出字节量尚未设预算。满后拒绝新键；不应自动更换 Executor 来绕过限制。
- AUTH-001：权限及 scope 依赖可信宿主；不是用户认证系统或 OS 沙箱。工具的 retry_safe 声明需作者确保业务正确。

以上为当前设计限制，不将后续阶段能力记为已实现。审查见 phase_2_review.md。

## Phase 3 限制（2026-12-01）

- CTX-001：字节预算非精确供应商 tokenizer，输出预留不限制实际生成长度。
- CTX-002：摘要有损，关键目标/约束需宿主显式固定；不保证自动保留任意聊天事实。
- SESSION-001：同步 SQLite、全量历史读取、逐轮预算尝试限制大规模性能；磁盘和宿主内存未设配额。
- SESSION-002：崩溃占用须确认旧进程停止、检查副作用后显式放弃；无自动工具恢复。事件明文保存，认证和文件权限依赖宿主。

Phase 3 自审见 phase_3_review.md。新进程读历史、异常退出占用保留、事务回滚已有离线测试；未验证工具跨进程恢复或高并发吞吐。

## Phase 4 限制（2026-12-02）

- MEMORY-001 / Medium：关键词和中文双字匹配不是语义检索；提取长期性与重要性由模型判断，引用校验不能证明内容正确；真实模型未验证。
- MEMORY-002 / Medium：同步 SQLite、每用户全量扫描；无总容量配额、加密和敏感信息强制过滤，身份依赖可信宿主。
- MEMORY-003 / Medium：删除仅影响后续检索，保留原始 Session 日志；显式重学可恢复同一事实，已发送上下文不会撤回。无永久遗忘和安全擦除保证。
- MEMORY-004 / Low：一批记忆逐项提交，故障时可能部分完成；同键值重试去重，跨库原子性和自动恢复未实现。无变更审计历史与自动分块。

自审与验证见 phase_4_review.md 和 current_status.md。


## Phase 5 限制（2026-12-03）

- RECOVERY-001 / Medium：工具副作用与数据库不是一个事务；不确定且非 retry_safe 的操作须核对。工具 revision 由宿主维护，不保证任意外部副作用 exactly-once。
- RECOVERY-002 / Medium：硬退出残留 owner 须宿主确认旧进程停止再接管。CAS 能阻止陈旧写入，不能停止仍在运行的外部操作。无租约自动抢占。
- RECOVERY-003 / Medium：同步 SQLite、全量快照、无磁盘配额/加密/快照历史。适合当前学习规模。
- PLAN-001 / Medium：规划 JSON 和 DAG 校验不证明语义正确；真实模型计划质量尚未验证，真实搜索/阅读属于 Phase 7。
- PLAN-002 / Low：计划结果不自动追加普通 Session 轮次或学习 Memory；同 Session 的不同计划可独立运行，业务并发由宿主管理。

Phase 3 的 SESSION-002 继续适用于普通对话 run；新的计划执行通过独立 Checkpoint 恢复。Phase 5 已验证跨进程副作用窗口与结果重放，但不宣称普通历史日志自动成为可恢复计划。


## Phase 6（2026-12-03）

- OBS-001 / Medium：同步 JSONL 增加事件循环延迟；无队列、轮转、跨进程同文件锁、磁盘配额或可靠投递。内存事件有界，丢弃/出口异常显式计数。
- OBS-002 / Medium：默认不采正文；显式采正文仅截断，不提供自动脱敏或审计保证。ID/工具名仍属元数据，权限与保留由宿主管理。
- OBS-003 / Low：非流式 TTFT=null；缺用量/价格时成本未知。简单价格表不覆盖缓存折扣及供应商复杂计费。
- EVAL-001 / Medium：36 条为确定性 Runtime 评测，真实模型语义、规划质量及高并发性能未验收。

自审见 phase_6_review.md；后续服务化阶段再处理异步导出和背压。


## Phase 7（2026-12-03）

- RESEARCH-001 / Medium：真实搜索/模型质量未验收；引用存在且已读不证明事实蕴含，外部文本仍可能诱导模型。
- RESEARCH-002 / Medium：PDF 解压/解析和 DNS 线程工作不能强杀，无 CPU/内存沙箱；不作为公开上传服务。
- RESEARCH-003 / Medium：Sources 与 Checkpoint 分库；可能遗留未使用来源，无总磁盘配额、清理、加密。改变文件根目录不撤回已保存证据。
- RESEARCH-004 / Medium：INVALID_REPORT 暂无专用自动修订流程；初始规划请求未写 run Trace，已生成计划仍保存在 Checkpoint。
- RESEARCH-005 / Low：基础 HTML/UTF-8 提取，不支持 OCR、动态页面、复杂布局保真；历史按 ID 限量查询，重定向别名可能重复。

PLAN-001 所述搜索/阅读实现已在 Phase 7 交付，真实模型质量待验收仍适用。详见 phase_7_review.md。
