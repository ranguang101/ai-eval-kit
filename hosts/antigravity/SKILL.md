---
name: evalkit-antigravity
description: 在 antigravity 宿主中用项目 CLI 采集、评估和复核冻结样本。
---

仅在获准实跑后，从仓根使用项目环境，按[共用步骤](../../README.md#跨宿主对比)逐题调用。以下为参数模板，替换尖括号后执行。

```text
evalkit run --spec <spec> --case <id> --run-dir <空目录> --host antigravity --host-version <版本> --model <模型> --session-id <会话> --identity-source <来源> --isolation-mode <隔离方式> --session-reset <布尔> --environment-reset <布尔> --cache-used <布尔> --execution-mode fresh
evalkit evaluate --spec <spec> --run <目录>/run.json
evalkit report --records <目录>/eval.json --output <新文件>.html
```

逐项核实上述十个宿主参数。宿主直接观测用 `host_observed`，仅申报用 `self_reported`，无依据用 `missing`。未知文本填 `unknown`。布尔值仅在有据时传 `true` 或 `false`，未知时省略对应开关以保留 null，并在交接注明。复放标 `replay`。新目录本身无法证明会话或环境已重置。

run 返回 0 表示记录已写，另查 target_exit_code。evaluate 返回 1 表示必需项失败，0 仍须读 overall_status。report 返回 0 表示生成成功。任一命令返回 2 时保留现场并排查。

只能记录当前宿主的真实运行。禁止代跑改标、覆盖旧产物、导入或改写旧仓、全局安装本指引及调用付费模型。
