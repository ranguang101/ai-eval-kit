# 宿主接入（P01 专家团 v2 + 旧版离线 CLI 兼容）

[Antigravity](antigravity/SKILL.md) 和 [Codex](codex/SKILL.md) 共享同一套 **P01 专家团 v2 任务级规范**（四类扁平交付、物理时序隔离独立复核、AI↔Code 三层归因与只读红线）及旧版 `evalkit` 离线 CLI 协议。两份指引均在仓内阅读，禁止未经授权全局安装。

## 推荐模式：P01 专家团 v2（跨项目开箱即用）

1. 用 `scripts/prep_sandbox.py` 为待测本地项目生成剥离 `.git`/`tests/` 的只读副本与初始树哈希清单；
2. 依据 `templates/dispatch-prompt-single.md`（单次深度诊断）或 `templates/dispatch-prompt-ab.md`（原生 vs 专家团同预算对照）构造委托词；
3. 在 Antigravity 或 Codex 新干净窗口中指定加载对应 `SKILL.md` 执行；亦支持**跨宿主异构盲审**（例如主测用 Antigravity，独立复核用 Codex 读取 `01-plan.json` 与 `02-runs/`，零耦合交接）；
4. 交付封存后，用 `scripts/audit_session.py` 自动核验只读副本完整性、`SHA256SUMS.txt`、越界读取、独立复核物理时序隔离与 Token 分账（支持 Antigravity `transcript.jsonl` 自动审计）。

## 接入其他宿主（DeepSeek / Claude Code 等）

在 `hosts/<宿主名>/SKILL.md` 沿用上述模板，替换宿主名、子会话隔离说明与示例。核心判断完全依托可读文件与纯标准库脚本，不绑定特定聊天窗口或桥接工具。

## 兼容模式：旧版 `evalkit` 离线回放 CLI

需要针对固定离线 Spec 做回放与 HTML 审阅时，仍按[跨宿主对比](../README.md#跨宿主对比)执行 `evalkit run / evaluate / report`，保留完整运行目录与十项宿主身份参数。
