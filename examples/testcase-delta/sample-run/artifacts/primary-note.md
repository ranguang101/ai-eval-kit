# 主测初判（primary-note.md）

> 留存时间：2026-12-21（派发独立复核之前）
> 本文件不提供给独立复核者。

## 初步判断

1. **业务主链（v1 → v2，每天 5 次改为 10 次）**：
   - `prompt_builder.py`（真实 Python 运行）：正确将 v2 需求和旧用例完整拼入 Prompt（无截断、无占位符残留）。
   - 用例生成（Antigravity 宿主代入，v1/v2 各 1 次）：v1 基线与旧用例一致；v2 输出正确把 `TC-06` 改为 `allow`、`TC-05` 的 `basis` 更新为 v2，补齐 `TC-10`（`allow`）和 `TC-11`（`reject`），完整保留 `TC-AMT-01`（5000 元 `allow`）与 `TC-AMT-02`（5001 元 `reject`）。
   - `exporter.py`（真实 Python 运行，传 `--out` 隔离输出）：虽然 `suite_version`、`rules_summary` 更新为 v2 且追加了 `TC-10`/`TC-11`，但 **默认 `preserve_existing=True` 导致同 ID 已存在用例被直接跳过**（`exporter.py` 第 15、34-35 行），最终 `exported-v2.json` 里 `TC-06` 仍为 `reject`（预期依据仍是 v1），`TC-05` 的 `basis` 也仍为 v1。
   - **归因**：偏差出现在**下游导出/合并代码层（`exporter.py`）**，不是 Prompt 或本次宿主代入模型输出错误。

2. **副作用观察**：
   - `exporter.py` 不传 `--out` 时默认覆写 `--existing` 文件（第 62 行），本次运行通过显式传 `--out` 避免污染样本。

3. **初判建议与未测项**：
   - 首选改法：修改 `exporter.py` 默认合并策略（当显式传 `--overwrite-existing` 时或默认允许新生成同 ID 用例覆盖旧用例，至少对已变更规则的同 ID 用例更新 `expected` 和 `basis`），并建议补充导出后自检（检查同规则前后自洽性及 `suite_version` 与用例 `basis` 版本一致）。
   - 未测项：项目原生模型 API（示例本身无内置模型调用）、跨次重复运行稳定性（仅 1 次）、异常输入（非法 JSON、缺字段、规则冲突、同时触发次数和金额超限）、省略 `--out` 与传 `--overwrite-existing` 时的实际行为。
