# 宿主接入（日常诊断版 v1.2）

[Antigravity](antigravity/SKILL.md) 与 [Codex](codex/SKILL.md) 共享同一套**日常诊断流程**（默认一次委托、带回一份 `04-report.md`；主测先留初判 → 一次派发独立复核 → 交稿后对照；无需实验材料、审计脚本或旧回放环境）。

## 如何单独带走到其他电脑或项目

只拷贝以下文件即可独立开测（保留相对目录结构，不需要 Python 包安装，也不需要 `scripts/`、`experiments/` 或 `evalkit/`）：

```text
hosts/
  README.md
  antigravity/SKILL.md
  codex/SKILL.md
templates/
  dispatch-prompt-single.md
  diagnostic-report.md
examples/
  testcase-delta/            # 可选：首次试用验证用公开示例
```

## 快速开测

1. 在 Antigravity 或 Codex 中打开**全新干净**会话。
2. 复制 [单次委托模板](../templates/dispatch-prompt-single.md)，填入待测项目路径与一个业务问题（样本可选），并指向对应的 `hosts/antigravity/SKILL.md` 或 `hosts/codex/SKILL.md`。
3. 完成后直接到指定输出目录取回 **`04-report.md`**（关键原件在同级 `artifacts/` 中，由报告用相对路径直链）。

## 接入其他宿主

新建 `hosts/<宿主名>/SKILL.md`，沿用同样的五步流程与证据红线，仅替换该宿主“新会话隔离代入 / 一次派发复核”的操作说明即可。

## 旧版实验与离线回放入口

以下入口**仅在完整仓库内可用**，与日常诊断版分开维护、不混用交稿顺序：

- 旧版 P01 v2 对照实验与审计脚本（保留“复核先落盘 → 主测再写初判”顺序）：见完整仓内 `experiments/README.md`、`templates/dispatch-prompt-ab.md`、`scripts/prep_sandbox.py`、`scripts/audit_session.py`。
- 旧版离线 Spec 回放 CLI：见完整仓内 `README.md`（“旧版离线回放 CLI”小节）与 `evalkit/`。
