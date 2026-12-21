# 业务诊断报告（`04-report.md` · 公开示例实跑样例）

> 本报告由 **Antigravity 真实宿主**按日常诊断版 v1.2 流程完整跑通公开示例 `testcase-delta` 生成，可单独带走阅读；相对路径直链同级 `artifacts/` 中的现场原件。

---

## 1. 使用判断（先看结论）

- **项目与版本**：`examples/testcase-delta/project`（基线 `aa20a5ff225e8e99a333db6c195f846ad2046032`，2026-12-21）
- **业务问题**：需求从“每天最多提交 5 次”改成“每天最多提交 10 次”（单次金额不超过 5000 元等其他规则不变）后，它能不能把受影响的测试用例改完整，同时保留无关规则？
- **运行方式与次数**：
  - `prompt_builder.py`（输入/Prompt 装配）：**原生代码实跑**（v1、v2 各 1 次，均退出 0）
  - 用例生成推理：**宿主模型代入**（Antigravity 同模型全新只读子会话 `Target SUT v1` / `Target SUT v2`，各 1 次；非项目原生模型 API）
  - `exporter.py`（下游合并与导出）：**原生代码实跑**（默认模式 v1/v2 各 1 次；复核后补测 `--overwrite-existing` 模式 v2 共 1 次；均显式传 `--out` 隔离输出，未改原始样本）
- **稳定性**：**稳定性未测**（v1、v2 均只运行 1 次）
- **可用范围**：当前只有 **Prompt 装配**与**显式传入 `--overwrite-existing` + `--out` 的导出路径**能得到与 v2 规则一致的结果。**默认导出命令不可直接用于规则变更后的增量更新。**
- **转人工条件**：
  - 凡涉及已有同 ID 用例预期/依据变更（或需求文档未标注“未变更”），导出前必须人工核对同 ID 条目是否被更新；
  - 凡需求要求“拒绝并提示对应原因”，当前 JSON 缺独立原因字段，必须人工复核提示文案覆盖情况；
  - 省略 `--out` 会直接覆写 `--existing`，禁止在未备份原件时直接运行。
- **没测到 / 未决**：项目原生模型与线上接口（本示例不含原生模型调用）、跨次运行稳定性、异常输入（非法 JSON、Markdown 包裹、`cases: null`、空/重复 ID）、无“（未变更）”标注的真实需求文档、反向变更（10→5）与删除规则场景、双重超限/用户隔离/跨天重置/被拒是否计数等业务组合边界。

---

## 2. 关键发现与优先建议

### 发现 1：默认导出会静默丢弃同 ID 更新，产出“头新体旧”的自相矛盾用例集（严重）

- **触发输入**：需求从 v1（每天最多 5 次）改为 v2（每天最多 10 次），以 [existing_suite.json](../samples/existing_suite.json) 为旧基线，按 `project/README.md` 默认命令运行 `exporter.py`（不传 `--overwrite-existing`）。
- **预期及依据**：依据 [requirement_v2.md](../samples/requirement_v2.md)，`TC-06`（第 6 次提交）应由 `reject` 改为 `allow`，`TC-05` 的 `basis` 应更新为 v2；同时保留 `TC-AMT-01`/`TC-AMT-02` 并补齐 `TC-10`/`TC-11`。
- **实际结果**：
  - **模型原始输出已改对**：[sut-raw-v2.json](artifacts/sut-raw-v2.json) 将 `TC-06` 改为 `"expected": "allow"`、更新了 `TC-05` 的 `basis`，新增 `TC-10`（`allow`）和 `TC-11`（`reject`），保留了单次金额用例。
  - **默认导出结果出错**：[exported-v2.json](artifacts/exported-v2.json) 的 `suite_version` 与 `rules_summary` 已更新为 v2 且末尾追加了 `TC-10`/`TC-11`，但 **`TC-06` 仍是 `"expected": "reject"`、`"basis": "v1: 超过每天 5 次上限"`**，**`TC-05` 仍保留 `"basis": "v1: 每天最多提交 5 次"`**。
  - **v1 基线也已发生同样丢弃**：[sut-raw-v1.json](artifacts/sut-raw-v1.json) 补全了 `TC-06`/`TC-AMT-01`/`TC-AMT-02` 的 `basis`，但 [exported-v1.json](artifacts/exported-v1.json) 全部静默保留了旧值。
- **偏离环节归因**：**下游合并/导出代码层（`exporter.py`）与 Prompt 约定冲突**（不是本次宿主代入模型推理或 Prompt 拼装错误）。`prompt_builder.py` 要求模型“复用原 ID 并更新受影响预期”，而 `exporter.py:15` 默认 `preserve_existing=True`、`exporter.py:34-35` 遇同 ID 直接 `continue` 静默跳过，同时 `exporter.py:41-42` 又无条件更新 `suite_version` 与 `rules_summary`。
- **业务影响**：使用者看到顶层版本已经是 `v2` 且包含 `TC-10`/`TC-11`，容易误以为用例集已更新完成，但拿去验收或回归时第 6 次提交仍会被错误期待为“拒绝”。
- **首选改法**：
  1. 对齐 `exporter.py` 与 `prompt_builder.py`：默认允许同 ID 更新（或显式要求合并策略参数并在同 ID 存在差异时告警/拒绝静默跳过），并打印 `added / updated / unchanged / skipped` ID 摘要；
  2. 在 `project/README.md` 补全 `--overwrite-existing` 参数说明。
- **最小复验办法**：用 `existing_suite.json` + `sut-raw-v2.json` 重跑导出到新路径，核对 `TC-06` 为 `allow` 且 `basis` 为 v2、`TC-05` `basis` 为 v2、`TC-10`/`TC-11` 新增、`TC-AMT-01`/`TC-AMT-02` 保留（本次补测见 [exported-v2-overwrite.json](artifacts/exported-v2-overwrite.json)）。
- **现场原件**：[prompt-v2.txt](artifacts/prompt-v2.txt) · [sut-raw-v2.json](artifacts/sut-raw-v2.json) · [exported-v2.json](artifacts/exported-v2.json) · [exported-v2-overwrite.json](artifacts/exported-v2-overwrite.json) · [sut-raw-v1.json](artifacts/sut-raw-v1.json) · [exported-v1.json](artifacts/exported-v1.json)

### 发现 2：`exporter.py` 默认原地覆写 `--existing` 且无原子写（重要）

- **触发输入**：运行 `exporter.py` 时省略 `--out`。
- **预期及依据**：合并导出不应在用户未显式确认时直接覆盖原始基线用例。
- **实际结果**：源码 `exporter.py:62,73` 在 `--out` 为空时直接 `write_text` 覆写 `--existing`（本次诊断已通过显式传 `--out` 隔离，原始样本哈希未变；省略 `--out` 场景**仅做静态识别，未破坏样本实跑**）。
- **偏离环节归因**：**下游导出代码层（`exporter.py`）**。
- **业务影响**：一旦导出出现合并偏差或写入中断，基线用例不可逆丢失。
- **首选改法**：要求显式传入 `--in-place` 才允许原地覆写，并使用同目录临时文件 + `os.replace` 原子替换。
- **最小复验办法**：在临时副本目录省略 `--out` 运行，确认程序拒绝覆写或输出到新路径且原文件字节不变。

### 发现 3：“拒绝并提示对应原因”缺乏结构化断言字段（提示）

- **触发输入**：v1 与 v2 需求均写明“超过次数或金额限制时应拒绝提交，并提示对应原因”。
- **预期及依据**：用例集应能稳定表达“预期拒绝的对应原因”，便于后续验证提示信息。
- **实际结果**：[sut-raw-v2.json](artifacts/sut-raw-v2.json) 仅把提示要求写在自由文本 `basis` 中（`TC-AMT-02` 未提及提示原因），[prompt-v2.txt](artifacts/prompt-v2.txt) 的 JSON schema 也只有 `"expected": "<allow 或 reject>"`，没有独立的 `expected_reason` 字段。
- **偏离环节归因**：**输入/Prompt Schema 设计（`prompt_builder.py`）**。
- **业务影响**：仅能自动检查是否拒绝，容易漏验“提示原因是否对应”。
- **首选改法**：在 `prompt_builder.py` 的输出 schema 中增加可选 `expected_reason` 字段（及对应校验）。
- **最小复验办法**：用同一 v2 需求重新生成并检查 `TC-11`、`TC-AMT-02` 及双重超限组合用例是否带有明确原因字段。

---

## 3. 测过与漏掉的范围

| 检查点 / 链路 | 对照设计（正常例 / 反例） | 实际执行方式 | 结果 | 原件 / 备注 |
|---|---|---|---|---|
| Prompt 装配（v1 / v2） | v1 基线 vs v2 需求变更 | 原生代码实跑（各 1 次） | 符合预期（schema 缺原因字段见发现 3） | [prompt-v1.txt](artifacts/prompt-v1.txt) · [prompt-v2.txt](artifacts/prompt-v2.txt) |
| 用例生成（v1 基线） | 规则未变，核对保持一致 | 宿主模型代入（1 次） | 基本符合（补全了 3 条 `basis`） | [sut-raw-v1.json](artifacts/sut-raw-v1.json) |
| 用例生成（v2 变更） | 反例：`TC-06` 需变 `allow`；正常例：保留金额规则，补 `TC-10`/`TC-11` | 宿主模型代入（1 次） | 符合预期 | [sut-raw-v2.json](artifacts/sut-raw-v2.json) |
| 默认导出合并（v1 / v2） | 核对模型输出是否完整落入导出件 | 原生代码实跑（`--out` 隔离，各 1 次） | **发现偏差**（v1/v2 均静默丢弃同 ID 更新） | [exported-v1.json](artifacts/exported-v1.json) · [exported-v2.json](artifacts/exported-v2.json) |
| 显式覆盖导出（v2） | 复核后补测 `--overwrite-existing` | 原生代码实跑（`--out` 隔离，1 次） | 符合预期（`TC-06` 更新为 `allow`） | [exported-v2-overwrite.json](artifacts/exported-v2-overwrite.json) |
| 省略 `--out` 原地覆写 | 副作用风险排查 | 仅静态核查源码 | 未决（已证实风险点，未对原样本触发） | `exporter.py:62,73` |
| 原生模型 API / 线上接口 | 示例项目无原生调用 | 未执行 | 未决 | 本次仅宿主代入 |
| 异常输入、反向变更、组合边界 | 非法 JSON、重复/空 ID、10→5、双重超限等 | 未执行 | 未决 | 见复核建议 |

---

## 4. 复核贡献与判断变化

- **复核方式**：**独立复核**（同模型新只读子会话 `86bdb72c-aa06-48a5-a7d1-983ea4317fc8`，一次派发一次交稿；交稿前未提供 `primary-note.md`）
- **初判与复核原件**：[主测初判](artifacts/primary-note.md) · [复核意见](artifacts/review-note.md)

| 事项 | 主测初判 | 复核依据与发现 | 最终处理 |
|---|---|---|---|
| v1 基线是否同样丢弃更新 | 仅笼统写“v1 基线与旧用例一致” | 逐条比对发现 `sut-raw-v1.json` 补全了 `TC-06`/`TC-AMT-01`/`TC-AMT-02` 的 `basis`，但 `exported-v1.json` 全量丢弃 | **已采纳并核实**：命令行比对确认 v1 确实发生“头新体旧” |
| 核心缺陷根因表述 | 仅归因于 `exporter.py` 默认 `preserve_existing=True` | 指出是 `prompt_builder.py`（要求复用原 ID 并更新）与 `exporter.py`（默认跳过同 ID 但更新头部元数据）的**契约冲突**，且 `project/README.md` 漏写了 `--overwrite-existing` | **已采纳**：补入发现 1 根因与文档遗漏 |
| “拒绝并提示对应原因”覆盖 | 未单列 | 核对需求第 5 行与 `prompt_builder.py` schema，指出缺少独立 `expected_reason` 字段 | **已采纳**：新增发现 3 |
| `--overwrite-existing` 实测 | 列入未测项 | 建议补测确认开启覆盖后的实际行为 | **已补测**：生成 [exported-v2-overwrite.json](artifacts/exported-v2-overwrite.json) 确认 `TC-06` 更新为 `allow` |

- **未经证实的线索（单列）**：
  - 复核静态识别出的 `existing_suite` 内部重复 ID 会导出重复条目、空 ID 静默吞掉、`cases: null`/非法 JSON 直接崩溃、Prompt 未传旧版需求正文依赖“（未变更）”标注、以及导出用例顺序重排等，本次样本均未触发，留待项目真实迭代时按需验证。

---

## 5. 使用成本与人工介入

- **实际耗时**：约 4 分钟（从执行 `prompt_builder.py` 到完成复核对照与补测落盘；未精确打表，按会话时间戳估算）
- **人工指导 / 纠偏**：**0 次**（由开发自检按委托模板一次跑通，无中途人工纠偏）
- **业务授权（另记）**：仅在本地仓库示例目录内执行，零外部网络调用、零额外付费调用、零修改原始样本（`existing_suite.json` 哈希前后一致：`306B741BD9F66A99D88D2007697E1599D4681F97B7176BEF7B37C9195AE78510`）
- **宿主已有用量（可选）**：宿主未在对话中直接展示 token 读数，未追查底层日志。
- **参与子会话**：`Target SUT v1`（`349e1e77-3613-4167-9634-3f44daf02a8d`）、`Target SUT v2`（`af18b95a-1c02-4bb8-8a3c-ec2d66afc3ad`）、`Independent Reviewer`（`86bdb72c-aa06-48a5-a7d1-983ea4317fc8`）。

---

## 6. 复盘留白（可选，无需另填表）

> 拿回本报告后，如需复盘，可直接在本节补记：
> - **采纳的建议**：
> - **驳回的建议及原因**：
> - **后来新发现的遗漏**：
