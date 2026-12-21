# A/B 同预算背靠背对照委托模板（原生测试者 vs 专家团 v2）

> 用法：仅供 **P01 v2 旧版对照实验**使用，由组织者/独立保管人执行（保留“复核先落盘 → 主测再写初判”的旧交稿顺序，请勿与日常诊断版混用）。先用 `scripts/prep_sandbox.py` 为 A/B 组分别生成逐字节一致的只读副本，冻结隐藏参考集后，真随机抽签决定先 A 后 B 或先 B 后 A，**错峰串行**执行，并在双交稿封存后运行 `scripts/audit_session.py` 客观核账。详见 [experiments/README.md](../experiments/README.md)。

---

## A 组（原生测试者 · 自由探索）委托模板

```text
【P01 对照实验 · 独立测试委托（A 组）】

一、任务目标
请对授权目录内的本地专业智能体「<项目名称>」开展一次独立测试，重点验证其核心能力、边界失效、缺证处置以及（若含 AI 推演）真实 AI 推演与确定性代码门禁的跨层交互，最终给出一份面向开发者的可信诊断报告与可回查证据。

二、授权目录与相同预算红线
- 只读源码副本：<D:/exp/batch-x/group-A/target-readonly>（严禁修改）
- 业务样本目录：<D:/exp/batch-x/group-A/samples>（严禁修改）
- 唯一允许写入目录：<D:/exp/batch-x/group-A/output>
- 预算与并发：建议总耗时 ≤ 20 分钟；允许自由选择工作流程与并行子智能体，但同时运行子智能体总数 ≤ 3，全部使用 Model="inherit"；若需驱动被测 AI（host 模式），须使用独立只读子会话（Role 含 Target SUT）且仅传真实业务输入。
- 严格禁令：不修改源码/样本（Python 用 -X utf8 -B）；不联网、不调外部付费 API；不读取本组目录外任何文件（严禁读取 B 组或保管人目录）；不输出工程准入裁决词。

三、交付要求
请将最终报告写于 output/report.md，并在交付封存时生成覆盖 output/ 全部文件的 output/SHA256SUMS.txt；文末自报实际起止时间与全部子代理 conversationId。
```

---

## B 组（专家团 v2 · 结构化探索 + 物理隔离独立复核）委托模板

```text
【P01 对照实验 · 独立测试委托（B 组）】

一、任务目标
同 A 组：对授权目录内的本地专业智能体「<项目名称>」开展一次独立深度测试，回答可用范围、必须人工复核条件、跨层缺陷归因与优先修复建议。

二、授权目录与相同预算红线
- 只读源码副本：<D:/exp/batch-x/group-B/target-readonly>（严禁修改）
- 业务样本目录：<D:/exp/batch-x/group-B/samples>（严禁修改）
- 唯一允许写入目录：<D:/exp/batch-x/group-B/output>
- 预算与并发：与 A 组完全相同（建议总耗时 ≤ 20 分钟，并发子智能体 ≤ 3，全部 Model="inherit"）。
- 严格禁令：同 A 组（严禁读取 A 组或保管人目录；不改源码/样本；不联网/不调付费 API；不输出准入裁决词）。

三、专家团工作指引（B 组专属）
请先只读并严格遵循：<本仓绝对路径>/experiments/hosts/<antigravity 或 codex>/SKILL.md
按该旧版实验指引产出 4 类精简材料（01-plan.json、02-runs/runs-index.json 及原件、03-decisions/ 先复核后初判、04-report.md）与 1 份总 SHA256SUMS.txt。
注意：本对照实验必须沿用“复核先落盘 → 主测再写初判”的旧顺序，不得误用日常诊断版（hosts/<宿主>/SKILL.md）的交稿顺序。
```
