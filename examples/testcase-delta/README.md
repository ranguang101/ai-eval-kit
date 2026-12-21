# 公开示例：`testcase-delta`（用例变更诊断）

这是一个**零第三方依赖（仅 Python 3.11+ 标准库）**的可运行公开示例，用来验证 AI Eval Kit 日常诊断版能否从一句委托跑到一份可读的 `04-report.md`。

> **定位声明**：本示例仅用于判断工具包本身能否试用、能否区分“项目代码 / 模型输出 / 最终产物”并走通一次独立复核，**不证明对陌生真实项目的收益**。示例项目内含一处已知合并偏差与默认原地覆写风险。

## 目录内容

- [dispatch-prompt.md](dispatch-prompt.md)：可直接复制到 Antigravity 或 Codex 新会话的单次委托词。
- [project/](project/README.md)：待测示例项目（`prompt_builder.py` 组装 Prompt、`exporter.py` 合并导出 JSON）。
- `samples/`：业务需求 `requirement_v1.md`（每天 5 次）、`requirement_v2.md`（每天 10 次）与旧基线 `existing_suite.json`。
- [sample-run/04-report.md](sample-run/04-report.md)：**真实宿主实跑样例报告**（现场原件位于 `sample-run/artifacts/`）。

## 各宿主实际验证范围

| 宿主 | 验证状态 | 实际走通路径 | 未验证项 |
|---|---|---|---|
| **Antigravity** | **已实跑走通** | `prompt_builder.py` 原生实跑 → 两个干净只读子会话代入 `Target SUT`（v1/v2） → `exporter.py` 原生实跑（`--out` 隔离） → 先留 `primary-note.md` → 一次派发干净只读 `Independent Reviewer` → 补测 `--overwrite-existing` → 输出 [sample-run/04-report.md](sample-run/04-report.md) | 跨次稳定性（单次）、项目原生模型 API、异常输入与未测业务边界 |
| **Codex** | **未在真实宿主实跑** | 已提供对应日常指引 `hosts/codex/SKILL.md` 与通用委托模板 [dispatch-prompt.md](dispatch-prompt.md) | 当前执行环境无可用 Codex CLI / 独立实跑授权，待后续在真实 Codex 宿主中验证 |

## 手动复现脚本链（可选）

仅验证示例项目本身的命令行行为（无需 AI 模型）：

```powershell
# 1. 组装 Prompt（不传 --out 仅打印到标准输出）
python -X utf8 -B project/prompt_builder.py --requirement samples/requirement_v2.md --existing samples/existing_suite.json

# 2. 用样例模型输出分别体验默认合并 vs 显式 --overwrite-existing（务必传 --out 避免覆写原样本）
python -X utf8 -B project/exporter.py --existing samples/existing_suite.json --generated sample-run/artifacts/sut-raw-v2.json --out <新路径>/exported-default.json
python -X utf8 -B project/exporter.py --existing samples/existing_suite.json --generated sample-run/artifacts/sut-raw-v2.json --overwrite-existing --out <新路径>/exported-overwrite.json
```
