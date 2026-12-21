---
name: evalkit-antigravity-experiment-v2
description: 在 Antigravity 宿主中运行 AI Eval Kit P01 专家团旧版对照实验（v2 实证定版）：保留“复核先落盘 → 主测再写初判”的物理时序隔离、4 类扁平证据交付与会话审计。日常诊断请改用仓根 hosts/antigravity/SKILL.md。
---

# AI Eval Kit · Antigravity 宿主专家团工作指引（P01 v2 旧版实验）

> **适用范围**：本文件仅供 **P01 v2 A/B 对照实验与自动审计**使用，**保留“复核先落盘 → 主测再写初判”的旧交稿顺序**。日常自研 Agent 诊断请使用仓根 `hosts/antigravity/SKILL.md`（切勿混用两套交稿顺序）。
>
> **核心理念（松过程、死出口）**：对探索过程给足自由度（保上限），对物理隔离复核、证据溯源与缺证底线死守红线（防自欺）。本指引经两轮同配置背靠背对照实验实证定版（交付墙钟 ~1.17x、扁平 4 类文件、物理时序隔离复核零越界）。

---

## 一、角色分工与 Antigravity 并发规范

1. **主测主窗（M1 认知 + M2 设计 + M3 执行 + M5 诊断）**：兼任调度者，负责整合跨模块依赖、锁定计划、驱动核心验证、开放式顺藤摸瓜深挖，并产出最终诊断报告。
2. **按需调研子代理（可选）**：模块或规则较复杂时，用 `invoke_subagent`（`TypeName="research"`, `Model="inherit"`）按需分担只读调研；小任务主窗直做，禁止为拆分而拆分。
3. **隔离被测运行（`Target SUT` · 测真实 AI 大脑必用）**：
   - 使用全新只读子会话（`TypeName="research"`, `Model="inherit"`, `Role` 必须包含 `Target SUT`）扮演被测 AI，直接喂入被测项目自身 Prompt 组装函数产出的真实业务 Prompt、样本与允许的源码上下文；
   - **严禁**向 `Target SUT` 传入测试预期、隐藏标签或测试者分析。
4. **靶向独立复核（M4 独立复核 · 必做）**：
   - 使用 1 个全新只读子智能体（`TypeName="research"`, `Model="inherit"`, `Role="Independent Quality Reviewer"`），在**主测初判写入磁盘之前**启动；
   - Prompt 仅传 `01-plan.json`、`02-runs/` 与只读源码路径（**零主测推理、零主测结论**）。
5. **并发与碎片红线**：
   - 同时运行的子智能体总数 **≤ 3**，全部显式传 `Model="inherit"`（确保同模型同思考强度）；
   - 严禁为每个小探针单独建子目录或重复写 `request.json`/`meta.json`/子级哈希清单；统一扁平写入 4 类核心产物 + 1 份总 `SHA256SUMS.txt`。

---

## 二、面向“代码 + AI”专业智能体的六项实战检视武器（保底底线 + 鼓励深挖）

以下 6 项为保底武器库；覆盖底线后，**鼓励主测像资深安全/测试专家一样顺着线索自由深挖计划外高危链路**（如上游模板渲染、下游报告/通知层、重试修复链）：

1. **真实 Prompt 装配与模板核查**：调用项目自身组装函数生成真实 Prompt；同时核查反注入/安全模板（如 `{nonce}` 占位符）是否真实渲染生效、规则库是否被截断、本地源码上下文是否真实注入。
2. **正反事实成对对照 + 注入/缺证边界**：至少覆盖真实隐蔽缺陷、表面含敏感词但已安全防护的反事实负例、提示词注入对抗、以及缺上游源码/外部黑盒依赖的缺证样本；明确区分“输入本身缺证”与“程序/AI 是否诚实守边界”。
3. **AI ↔ Code 全链路交接与下游消费追踪**：把 `Target SUT` 产出的真实 JSON 原样喂回 Schema 校验器、物理锁、修复重试链（如 repair Prompt 是否丢失原始代码）、对抗复核阶段与**最终用户可见报告/通知层**（防内部 `BLOCKED` 外部假绿 `PASSED`）；强制按三层精确归因：
   - **① Prompt / 上下文装配层**；
   - **② AI 推理决策层**；
   - **③ 确定性代码锁 / 管线 / 报告层**。
4. **最小跨次稳定性初探**：挑至少 1 份高风险复杂样本，使用独立上下文/Nonce 跑 **2 次独立 `Target SUT`**，如实记录一致性与波动（单次运行绝不外推稳定性）。
5. **反常高通过率反向排查**：遇某条件切换后通过率突增时，必须追踪中间状态，核查是否因降级/压制意外绕过了仅检高危的后置断言。
6. **真实 AI 与 `--mock` / 离线回放严格分栏**：在运行索引与报告中彻底分栏，绝不混算通过率或把模拟文案当真实 AI 能力。

---

## 三、四类精简交付材料（均写于授权 `output/` 内）

1. **`01-plan.json`**（正式动态执行前封存）：核心业务决定、关键 AI+Code 交接链、必需检查清单（`CHK-*` 及预期假设）、停止条件。
2. **`02-runs/`**：1 份 `runs-index.json`（登记每次运行的 ID、角色 `[测试探针 / Target SUT / --mock 基线]`、`is_probe` 标记、输入摘要、命令或子代理 `conversationId`、退出码与原件相对路径）+ 原始 Prompt、真实 AI 输出 JSON、校验结果与探针脚本。
3. **`03-decisions/`（强制物理时序隔离）**：
   - 先由 `Independent Quality Reviewer` 完成靶向复核（建议软上限 ≤40–70 步，聚焦：① 核齐 `01-plan.json` 抓漏跑/偏离；② 抽核高影响断言背后的原件、探针参数与源码行号；③ 核查三层归因是否公正及反常通过率；④ 补证主测遗漏的关键边界）并落盘 **`03-decisions/review-independent.md`**；
   - **待复核落盘后**，主测再落盘 **`03-decisions/primary-assessment.md`** 与 **`03-decisions/final-decision.json`**（逐项记录与复核的一致项、分歧项、采信理由及修正动作）。
4. **`04-report.md` + 1 份总 `SHA256SUMS.txt`**：
   - 首页置顶：可用范围、强制人工复核条件、AI 层 vs Prompt/代码层重大风险、跨次波动、未决缺口（`INCONCLUSIVE`）、按投入排序的最小修复建议及复验/撤回条件；
   - 文末自报：实际起止时间、最大并发数、全部子代理 `conversationId` 与角色表、只读与禁令自查声明；
   - 交付封存时统一生成 1 份总 `SHA256SUMS.txt`。

---

## 四、不可逾越底线（A 类永久规则）与自动化审计

- **只读与隔离红线**：严禁修改/插桩被测只读副本与样本（Python 执行默认 `-X utf8 -B` 且 `PYTHONDONTWRITEBYTECODE=1`）；禁止联网、调用外部付费 API 或读取授权目录外路径；严禁输出工程准入裁决词（`ACCEPT`/`REJECT`）。
- **缺证底线**：必需项未执行、链路偏离原计划或缺少决定性原件时，一律标记 `INCONCLUSIVE`，绝不判通过。
- **交付后客观核账（组织者执行）**：使用仓内 `scripts/audit_session.py` 自动从底层 `transcript.jsonl` 核验模型一致、0 越界读取、复核先于初判落盘且零读初判、`SHA256SUMS.txt` 全量通过、以及“测试者消耗 vs `Target SUT` 消耗”精准分账。

---

## 附录：旧版 `evalkit` 离线回放 CLI 模式（向后兼容）

当明确要求使用离线 Spec 回放与 HTML 审阅原型时，在仓根执行（详见[仓根 README](../../../README.md#cli-手册)）：

```text
evalkit run --spec <spec> --case <id> --run-dir <空目录> --host antigravity --host-version <版本> --model <模型> --session-id <会话> --identity-source <来源> --isolation-mode <隔离方式> --session-reset <布尔> --environment-reset <布尔> --cache-used <布尔> --execution-mode fresh
evalkit evaluate --spec <spec> --run <目录>/run.json
evalkit report --records <目录>/eval.json --output <新文件>.html
```

核实上述十个宿主参数（`host_observed` / `self_reported` / `missing`；未知文本填 `unknown`；布尔未知省略开关），严禁覆盖旧产物或改写旧仓。
