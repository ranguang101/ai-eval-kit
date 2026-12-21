# 独立复核意见（review-note.md）

> 复核会话：`86bdb72c-aa06-48a5-a7d1-983ea4317fc8`（Antigravity 同模型全新只读子会话，一次派发一次交稿）
> 隔离说明：复核前未提供 `primary-note.md`，复核者未读取初判文件或无关目录，未修改任何文件。

---

已完成对 `testcase-delta` 示例项目与本次运行原件的独立复核（未读取初判文件或无关目录，未修改任何文件）。复核结论如下：

### 一、逐层核对摘要（`prompt` → `sut-raw` → `exported`）

- **v1 基线链路**：
  - `prompt-v1.txt` 正确注入 `requirement_v1.md` 与 `existing_suite.json`（4 条用例）。
  - `sut-raw-v1.json` 更新了 `rules_summary`，并在同 ID 用例的 `basis` 上做了补全：`TC-06`、`TC-AMT-02` 补充了“应拒绝提交并提示对应原因”，`TC-AMT-01`、`TC-AMT-02` 增加了 `v1: ` 前缀。
  - `exported-v1.json` 采用了新的 `rules_summary`，但 `TC-06`、`TC-AMT-01`、`TC-AMT-02` 的 `basis` 更新**全部被静默丢弃**，保留了旧文件内容（因 `expected` 未变，表面容易被忽略，但“头新体旧”的不一致已在 v1 实际发生）。
- **v2 变更链路**：
  - `prompt-v2.txt` 正确注入 `requirement_v2.md`（每天 10 次、单次 5000 元未变）与 `existing_suite.json`（v1 的 4 条用例）。
  - `sut-raw-v2.json` 基本正确完成了本次规则变更：`suite_version` 改为 `v2`、`rules_summary` 改为 10 次；`TC-05` 更新 `basis`；`TC-06` 预期由 `reject` 改为 `allow` 并更新 `basis`；新增边界用例 `TC-10`（`allow`）与 `TC-11`（`reject`）；完整保留 `TC-AMT-01`、`TC-AMT-02`（含原 `expected` 和 `basis`）。
  - `exported-v2.json` 采用了 v2 的 `suite_version` 与 `rules_summary`，新增了 `TC-10`、`TC-11`（追加在末尾，顺序与 `sut-raw-v2.json` 不同），并保留了 `TC-AMT-01`、`TC-AMT-02`；**但 `TC-06` 仍是 `expected: "reject"` / `basis: "v1: 超过每天 5 次上限"`，`TC-05` 仍是 `basis: "v1: 每天最多提交 5 次"`**，造成导出件内部版本/摘要/新增用例与已有同 ID 用例自相矛盾。

### 二、（a）主要已证实发现及精准环节归因

1. **【核心缺陷｜`exporter.py` + `prompt_builder.py` 契约冲突，非模型或 Prompt 拼装问题】同 ID 更新被静默丢弃，产出“头新体旧”的自相矛盾用例集**
   - **证据**：`sut-raw-v2.json:12-18` 已将 `TC-06` 改为 `"allow"` 并更新 `basis`，`sut-raw-v2.json:5-11` 已将 `TC-05` `basis` 改为 v2；但 `exported-v2.json:5-18` 仍保留了 v1 的 `TC-05`（旧 `basis`）和 `TC-06`（`"reject"` 与旧 `basis`），同时 `exported-v2.json:2-3` 的 `suite_version` 与 `rules_summary` 已变为 v2。v1 链路的 `exported-v1.json` 同样丢弃了 `sut-raw-v1.json` 对 `TC-06`/`TC-AMT-01`/`TC-AMT-02` 的 `basis` 修改。
   - **根因定位**：
     - `prompt_builder.py` 要求模型 `"已有场景尽量复用原ID"` 与 `"更新受需求变更影响的已有用例预期"`；
     - `exporter.py` 默认 `preserve_existing: bool = True`，遇同 ID 直接 `continue` 静默跳过，且无任何日志/告警/差异统计；CLI 需显式传 `--overwrite-existing` 才会覆盖；
     - 与此同时，`exporter.py` 无条件取新版的 `suite_version` 与 `rules_summary`，直接造成元数据与用例体错位。
2. **【文档遗漏｜`project/README.md`】未记录 `--overwrite-existing` 参数**
   - 示例命令只列出 `--existing`、`--generated`、`--version`、`--out`，漏掉 `exporter.py` 实际存在的 `--overwrite-existing`。使用者严格按文档执行必然命中静默丢弃更新的问题。
3. **【需求覆盖缺口｜`prompt_builder.py` Schema 设计 → `sut-raw-v2.json` 体现】“拒绝并提示对应原因”缺乏结构化断言字段，覆盖不完整**
   - `requirement_v1.md` 与 `requirement_v2.md` 均要求“超过次数或金额限制时应拒绝提交，并提示对应原因”。但 `sut-raw-v2.json` 仅把提示要求揉在自由文本 `basis` 中（`TC-AMT-02` 的 `basis` 甚至未提及提示原因），导出 JSON 也无独立原因字段。
   - 输出 schema 仅定义了 `"expected": "<allow 或 reject>"`，没有独立的 `expected_reason` / 错误类型字段。
4. **【导出顺序变化｜`exporter.py`】合并后用例顺序与模型输出不一致（轻微）**
   - `sut-raw-v2.json` 顺序为 `TC-05, TC-06, TC-10, TC-11, TC-AMT-01, TC-AMT-02`，而 `exported-v2.json` 为 `TC-05, TC-06, TC-AMT-01, TC-AMT-02, TC-10, TC-11`。

### 三、（b）潜在代码 / Prompt / 边界遗漏（本次样本未触发，但值得提醒）

1. **默认原地覆写且无原子写/备份（高风险数据副作用）**：省略 `--out` 时直接 `write_text` 覆写 `--existing`。
2. **`existing_suite` 内部重复 ID 会导致导出重复用例**：`merged_by_id[cid]` 覆盖但 `order.append(cid)` 重复追加。
3. **空 ID / 纯空白 ID 被静默吞掉**。
4. **无输入格式与字段校验**：`cases` 为 `null` 会抛 `TypeError`；未捕获 JSON 解析异常；未校验必填字段与 `expected` 枚举；`suite_version` 未 `.strip()`。
5. **无法处理“删除/废弃已失效用例”**。
6. **Prompt 未传旧版需求正文，依赖新版自带“（未变更）”标注**。
7. **`category` 硬编码且缺乏跨规则/业务边界引导**（双重超限、用户隔离、跨天重置、小数金额、被拒是否计数、并发）。
8. **ID 复用约束偏弱**（“尽量复用原ID”）。

### 四、（c）未测到的范围

- 未验证 `exporter.py --overwrite-existing` 开启后的实际导出结果。
- 未验证省略 `--out` 时的原地覆写与异常中断行为。
- 未测试异常/畸形输入、无“（未变更）”标注文档、反向变更（10→5）、新增/删除规则、多次采样稳定性、组合边界与运行态提示文案。
- 未验证 `prompt_builder.py` 不传 `--out` 时的标准输出及 Windows 默认编码兼容性。

### 五、（d）最小修复建议与复验办法（按优先级）

1. **【P0】对齐“复用原 ID + 更新预期”与导出合并策略**，并输出变更摘要（`added` / `updated` / `unchanged` / `skipped`），同步补全 `project/README.md` 的 `--overwrite-existing` 说明。
2. **【P0/P1】消除默认原地覆写风险**（改用显式 `--in-place` 及原子替换）。
3. **【P1】增加最小格式与字段校验及重复/空 ID 告警**。
4. **【P1/P2】补强 `prompt_builder.py` 的 `expected_reason` 字段、放宽 `category`、可选传入旧版需求正文及关键业务边界提示**。

最小复验办法：用 `existing_suite.json` + `sut-raw-v2.json` 重跑导出确认 `TC-06` 为 `allow`、v1 回归不再静默吞 `basis`、补跑 4 类最小负例（重复 ID、空 ID、`cases: null`/非法 `expected`、省略 `--out`）、补 1 次反向变更（10→5）与双重超限组合演练。
