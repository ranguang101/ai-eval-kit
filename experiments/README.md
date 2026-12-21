# P01 v2 对照实验与审计入口（旧版独立保留）

本目录保留 **P01 专家团 v2 对照实验模式**的宿主工作指引，仅供需要执行 A/B 同预算对照实验、只读沙箱准备、会话日志审计或历史回放核验时使用。

> **重要区分（禁止混用交稿顺序）**：
> - **日常诊断版（默认推荐）**：见仓根 [hosts/README.md](../hosts/README.md)。交稿顺序为 **主测先留初判 → 复核一次派发（交稿前不见初判）→ 交稿后再对照**，无强制沙箱复制、索引、全量哈希清单或审计脚本。
> - **本目录旧版实验模式（v2）**：仍沿用 **复核先落盘 `03-decisions/review-independent.md` → 主测再写 `03-decisions/primary-assessment.md` 与 `final-decision.json`** 的物理时序隔离顺序，并配合 `scripts/prep_sandbox.py` 与 `scripts/audit_session.py` 使用。**旧实验不得误用日常版交稿顺序。**

## 组成与入口

- 实验版宿主指引：
  - [Antigravity（P01 v2 实验版）](hosts/antigravity/SKILL.md)
  - [Codex（P01 v2 实验版）](hosts/codex/SKILL.md)
- A/B 对照委托模板：[templates/dispatch-prompt-ab.md](../templates/dispatch-prompt-ab.md)
- 沙箱与审计脚本（纯标准库，仅实验模式按需使用）：
  - `scripts/prep_sandbox.py`：生成剥离 `.git` / `tests/` 的只读副本与初始哈希清单，测后核验未篡改。
  - `scripts/audit_session.py`：核验 Antigravity 会话日志（模型一致、越界读取、复核先于初判落盘、`SHA256SUMS.txt`、测试者与 `Target SUT` Token 分账）。
- 旧版离线 Spec 回放 CLI（独立向后兼容入口）：详见仓根 [README.md](../README.md#旧版离线回放-cli向后兼容) 与 [docs/p3-final-checklist.md](../docs/p3-final-checklist.md)。

## 常用实验命令

```powershell
# 1. 生成只读沙箱副本与哈希清单
python -X utf8 -B scripts/prep_sandbox.py --source <待测项目路径> --dest <沙箱目录>/target-readonly --readonly --manifest <沙箱目录>/sandbox-manifest.json

# 2. 按 templates/dispatch-prompt-ab.md 委托执行（B 组指向 experiments/hosts/<宿主>/SKILL.md）

# 3. 测后核验只读副本未被篡改
python -X utf8 -B scripts/prep_sandbox.py --verify --dest <沙箱目录>/target-readonly --manifest <沙箱目录>/sandbox-manifest.json

# 4. 会话日志审计（Antigravity transcript.jsonl）
python -X utf8 -B scripts/audit_session.py --conv-id <主窗会话ID> --allowed-dir <沙箱目录> --output-dir <沙箱目录>/output --out <审计结果>.json
```
