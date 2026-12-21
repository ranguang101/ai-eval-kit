# 用例生成与导出工具（公开示例项目）

仅使用 Python 3.11+ 标准库，无外部依赖、无网络调用。

## 模块说明

1. **`prompt_builder.py`**：读取业务需求文档与已有用例 JSON，生成提交给模型的结构化 Prompt。
   ```powershell
   python -X utf8 -B prompt_builder.py --requirement <需求.md> --existing <旧用例.json> [--out <prompt.txt>]
   ```
   - 不传 `--out` 时仅打印到标准输出，不写磁盘。
2. **`exporter.py`**：将模型输出的 JSON 用例与旧版用例合并，并导出最终用例文件。
   ```powershell
   python -X utf8 -B exporter.py --existing <旧用例.json> --generated <模型输出.json> [--version v2] [--out <导出.json>]
   ```
   - 参数 `--out` 可指定新输出路径；省略 `--out` 时将直接写回 `--existing` 指定的路径。
