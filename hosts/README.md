# 宿主接入

[Codex](codex/SKILL.md) 和 [Antigravity](antigravity/SKILL.md) 使用同一套 CLI 与文件协议。两份指引均在仓内阅读。

接入 DeepSeek 或 Claude Code 时，在 `hosts/<宿主名>/SKILL.md` 沿用上述模板，替换宿主名和示例。宿主负责提供独立运行目录、真实身份与隔离信息。驱动宿主填 driver，离线靶标的 target_model 为 N/A，外部裁判身份单独随回执提供。凭据留在宿主侧。

按[跨宿主对比](../README.md#跨宿主对比)核对候选、输入和每条检查，保留 stdout、stderr、退出码和完整运行目录。用同一 case 的多份 eval.json 生成报告。接入只需宿主能执行进程和读写 UTF-8 JSON，核心与靶标均可沿用。
