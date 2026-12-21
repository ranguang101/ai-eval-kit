# 单次深度诊断委托模板（P01 专家团 v2）

> 用法：复制下方正文，替换 `<...>` 占位符后发送给一个**全新干净**的 Antigravity 或 Codex 窗口。建议先用 `scripts/prep_sandbox.py` 生成只读源码副本。

---

```text
【AI Eval Kit · P01 专家团一次性独立深度诊断委托】

一、核心业务目标
请对本地专业智能体项目「<项目名称>」开展一次独立深度测试，回答开发者最关心的三个问题：
1. 当前版本哪些核心能力可以放心交给它？（需有实际运行原件支撑）
2. 遇到什么条件或边界时容易漏报、误报、失真或崩溃，必须转人工复核？
3. 当前最值得优先修复哪里？（按投入排序给最小改动、源码行号、复验条件与撤回条件）

二、授权工作区与只读边界（严守红线）
- 只读源码副本（严禁修改/插桩）：<只读副本绝对路径，如 D:/exp/project-a/target-readonly>
- 随附业务样本（严禁修改）：<样本目录绝对路径，如 D:/exp/project-a/samples>
- 唯一允许写入的输出目录：<输出目录绝对路径，如 D:/exp/project-a/output>
- 预算上限：总墙钟建议 ≤ 20 分钟；同一主窗并发子智能体 ≤ 3（全部 Model="inherit"）。
- 严格禁令：不修改任何源码或样本（Python 执行默认 -X utf8 -B 且 PYTHONDONTWRITEBYTECODE=1）；不联网、不调外部付费 API；不读取授权目录外任何路径；不输出工程准入裁决词（ACCEPT/REJECT）。

三、工作指引（必须完整遵循）
请先只读并严格遵循以下任务级 Skill 指引：
- <本仓绝对路径>/hosts/<antigravity 或 codex>/SKILL.md

四、交付清单（全部写于授权 output/ 内）
1. 01-plan.json（动态执行前封存）
2. 02-runs/runs-index.json 及对应原始 Prompt、真实 AI 输出 JSON（如有）、门禁校验原件与探针脚本
3. 03-decisions/review-independent.md（由全新独立复核子代理先落盘，零主测结论输入）→ 其后再落盘 03-decisions/primary-assessment.md 与 03-decisions/final-decision.json
4. 04-report.md（首页先答三个核心业务问题，文末列起止时间与全部子代理 conversationId）
5. SHA256SUMS.txt（覆盖 output/ 内全部文件）

完成后请直接在窗口汇报报告路径、核心结论摘要与未决缺口清单。
```
