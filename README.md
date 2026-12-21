# AI Eval Kit

面向本地源码可读自研 Agent 的日常诊断工具包。**默认只需发一次委托，带回一份 `04-report.md`。**

本仓包含三套**互相独立**的入口，请按需求选择（日常使用**不需要**实验材料、审计脚本或旧回放环境）：

1. **日常诊断版 v1.2（推荐默认）**：双宿主 Skill（[Antigravity](hosts/antigravity/SKILL.md) / [Codex](hosts/codex/SKILL.md)）+ [单次委托模板](templates/dispatch-prompt-single.md) + [业务诊断报告模板](templates/diagnostic-report.md) + [公开可运行示例](examples/testcase-delta/README.md)。
2. **旧版 P01 v2 对照实验与审计（独立入口）**：见 [experiments/README.md](experiments/README.md)（保留“复核先落盘 → 主测再写初判”旧交稿顺序、`scripts/prep_sandbox.py`、`scripts/audit_session.py` 与 [A/B 对照模板](templates/dispatch-prompt-ab.md)）。
3. **旧版离线 Spec 回放 CLI（向后兼容）**：见下文 [旧版离线回放 CLI](#旧版离线回放-cli向后兼容)。

---

## 日常诊断快速上手

### 1. 怎样带到其他电脑或项目

只拷贝以下目录/文件即可独立开测（保留相对路径，无需安装本仓 Python 包，也无需拷贝 `experiments/`、`scripts/`、`evalkit/`、`schemas/`、`specs/`）：

```text
hosts/
  README.md
  antigravity/SKILL.md
  codex/SKILL.md
templates/
  dispatch-prompt-single.md
  diagnostic-report.md
examples/
  testcase-delta/            # 可选：首次试用验证的公开示例
```

被测项目自身的运行依赖按原项目要求保留。

### 2. 怎样开测

1. 在 **Codex** 或 **Antigravity** 中打开一个干净新会话。
2. 复制 [单次委托模板](templates/dispatch-prompt-single.md)，填入：
   - **项目路径**（本地源码目录）
   - **业务问题**（你想验证的一个具体问题）
   - （可选）样本路径、输出目录
   - 对应的工作指引：`hosts/antigravity/SKILL.md` 或 `hosts/codex/SKILL.md`
3. 等待一次诊断结束。默认流程：**理解业务链 → 设计正常/反例对照 → 运行前查副作用并隔离实跑 → 主测先留初判 → 一次派发独立复核（交稿前不见初判）→ 交稿后对照并生成报告**。

想先试跑一遍？直接打开公开示例 [examples/testcase-delta/README.md](examples/testcase-delta/README.md)，按其中的委托词跑通（示例含 `dispatch-prompt.md`、可运行纯标准库 Python 项目与真实样例报告）。

### 3. 去哪里拿结果

到你指定的输出目录（未指定时默认在项目外新建独立目录，如 `.evalkit-runs/<项目>-<日期>/`）：

- **`04-report.md`**：唯一需要带回和分享的主报告（使用判断、可用/转人工边界、关键发现与首选改法、测过与漏掉的范围、复核贡献、实际耗时与人工介入），离开原电脑也能读懂。
- **`artifacts/`**：关键输入、输出、主测初判（`primary-note.md`）和复核意见（`review-note.md`）原件，报告用相对路径直链。

> 提示：日常流程**无强制**沙箱复制、JSON 计划、运行索引、全量 `SHA256SUMS.txt`、会话日志审计或分轮传话。公开示例仅用于判断工具包能否试用，不证明陌生项目收益。

---

## 旧版 P01 v2 对照实验与审计（独立保留）

需要做 A/B 同预算背靠背对照实验、生成只读沙箱副本或审计会话日志时，请走独立入口 [experiments/README.md](experiments/README.md)。

- 宿主指引：`experiments/hosts/antigravity/SKILL.md`、`experiments/hosts/codex/SKILL.md`
- 委托模板：[templates/dispatch-prompt-ab.md](templates/dispatch-prompt-ab.md)
- 沙箱与审计脚本（纯标准库）：`scripts/prep_sandbox.py`、`scripts/audit_session.py`

> **注意**：旧实验仍采用“复核先落盘 → 主测再写初判”的物理时序隔离顺序，与日常诊断版分开使用，不得混用交稿顺序。

---

## 旧版离线回放 CLI（向后兼容）

```text
Codex / Antigravity / 其他宿主
  → evalkit CLI → runner → 外部适配器 → 靶标原生 CLI（只读输入）
  → evaluate → Spec + run.json + 受评证据 → eval.json
  → report → 复核页 → 人工草稿 → replay → 新运行目录
  → judge-prepare → 外部裁判回执 → judge-finalize → judge_result.json
```

### 环境和边界

Python 3.11+，运行依赖 jsonschema，开发测试用 pytest。在仓根 PowerShell 使用已有环境。首次配置可执行以下命令。

```powershell
uv venv --python 3.11
uv pip install --python .venv/Scripts/python.exe -e ".[test]"
```

以下示例中 `evalkit` 可用 `.venv/Scripts/evalkit.exe` 或 `.venv/Scripts/python.exe -X utf8 -m evalkit`。协议文件采用 UTF-8 JSON，stdout 为单行 JSON，stderr 为诊断。输出使用新路径。禁止导入或修改两座旧仓、全局安装 hosts 指引、推送或调用付费模型。

默认靶标为 `D:/android-gerrit-stability-review`，可用 `EVALKIT_STABILITY_ROOT` 和 `EVALKIT_STABILITY_PYTHON` 指向同基线的根目录和解释器。适配器以 `-X utf8 -B` 和 `PYTHONDONTWRITEBYTECODE=1` 执行 scripts/replay_diff.py，工作目录和原生输出位于本次 control 子目录。运行前后核对源状态。

### CLI 手册

```text
evalkit run --spec SPEC --case ID --run-dir EMPTY_DIR [宿主参数]
evalkit evaluate --spec SPEC --run DIR/run.json [--out NEW_EVAL]
evalkit report --records EVAL [EVAL ...] --output NEW_HTML [--seed INT] [--spec SPEC] [--judge-results RESULT ...]
evalkit replay --draft DRAFT --run-dir NEW_DIR [--spec SPEC] [宿主参数]
evalkit judge-prepare --spec SPEC --eval EVAL [--out REQUEST]
evalkit judge-finalize --request REQUEST --receipt RECEIPT --eval EVAL [--out RESULT]
```

- run 返回 0 表示 run.json 已落盘，靶标进程码见 target_exit_code。宿主参数见[旧版实验指引](experiments/hosts/codex/SKILL.md#附录旧版-evalkit-离线回放-cli-模式向后兼容)。
- evaluate 默认写同目录 eval.json。evaluate 和 replay 在必需项已证实失败时返回 1，其余有效评估返回 0。所有命令的协议或执行错误返回 2。
- report 返回 0 表示生成成功。保持 eval.json 与 run.json、证据相邻，旁证缺失或不一致时页面明示证据不可得。用 --seed 固定抽审，用可重复的 --spec 指定自定义 Spec。页面按必需项相反、缺证或无效比较、失败签名频次、通过项抽审展示。裁判分歧单列。
- 展开检查项，选择确认、异议或补证，填写理由与审阅人后下载 v2 草稿。保留原评估绝对路径及旁证。replay 校验封装摘要、原评估、证据快照和输入，按结构化字段复跑，写 parent_run_id 并强制 replay。自定义 Spec 无定位时显式传 --spec。同一 Spec ID、靶标版本及输入下判据变动会开启新评估并返回 spec_changed=true。
- 可选裁判只处理 case 的 semantic_checks，每项提供 check_id、二元条款 clause 和 evidence 数组（source 或 observation）。四样本默认未启用。prepare 默认生成 judge_request.json，外部按[回执 Schema](schemas/judge_receipt.schema.json)回填身份、关联摘要及逐项结论和理由。finalize 校验后另写 judge_result.json，保留硬 FAIL。两命令成功返回 0。报告自动读取同目录结果，额外结果用 --judge-results。

### 四态与样本

PASS 表示满足预期，FAIL 表示证实失败，INCONCLUSIVE 表示缺证，N/A 表示条件未触发。仅汇总适用 must_have，优先 FAIL，其次 INCONCLUSIVE。分母为零时输出 NO_APPLICABLE_CHECKS，至少一项适用且全部满足才为 PASS。nice_to_have 单列。

[四样本 Spec](specs/stability_mvp_4cases.json) 检查双空风险下构造行的 CR-1 候选，提前返回应使该候选消失。

| case | 采集与核验 | 整题 | evaluate 退出码 |
|---|---|---|---|
| case-1 | 新侧正例，第 35 行构造引用对齐 | PASS | 0 |
| case-2 | 新侧提前返回，第 43 行无候选，阳性引用 N/A | PASS | 0 |
| case-3 | 旧侧完整空列表，靶标退出 0 仍漏报 | FAIL | 1 |
| case-4 | 新侧部分导出，缺规则、路径、行号与引用 | INCONCLUSIVE | 0 |

### 跨宿主对比

1. 总控冻结后，各宿主独立核对 HEAD、候选清单和 Spec 字节摘要。按 [Codex](experiments/hosts/codex/SKILL.md) 或 [Antigravity](experiments/hosts/antigravity/SKILL.md) 模板运行 case-1 至 case-4。每题使用独立新目录，如 `.evalkit-runs/<批次>/<宿主>/<题号>`，逐题 evaluate 并保留完整目录。case-3 的 1 是预期业务结果。
2. 总控取得双方原件后，按下例在仓根汇入八份文件。将批次路径换成已核实的实际路径，保留每份记录的相邻证据。

```powershell
$batch = '.evalkit-runs/<批次>'
$records = foreach ($driver in 'codex','antigravity') {
    foreach ($number in 1..4) { Join-Path $batch "$driver/case-$number/eval.json" }
}
.venv/Scripts/evalkit.exe report --records @records --output "$batch/review.html" --seed 42
```

3. 按 case_id、spec_sha256、target_id、target_revision、input_sha256、check_id 对齐。键冲突标无效比较。核对 D5 排除记录，缓存命中或未知、复跑、隔离未证实、证据不可得及重复会话均须排除。核查实际隔离证明后再解释稳定性。

### 完整性与已知边界

record_sha256 覆盖除自身外的规范化运行记录。观测摘要绑定运行主体和产物索引，排除循环自引用。eval 的 run_sha256 绑定实际 run.json 字节。G1 整套重写并重算摘要需依靠外部冻结证据识别。G2 缺新版摘要的 C1 首轮记录需重跑。G3 宿主申报身份缺少独立认证。G4 当前跨宿主验证使用合成数据，真实双宿主结果待后续授权实跑。

### 开发验证

在仓根用 Node 24 与本机 Edge。每次使用新建的唯一临时根，pytest 会清理传给 --basetemp 的目录。Edge 使用回环 CDP 与独立 profile，可通过 EDGE_PATH 指定浏览器。

```powershell
$work = ".evalkit-runs/check-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $work
.venv/Scripts/python.exe -X utf8 -m pytest -q --basetemp "$work/pytest"
if ($LASTEXITCODE -ne 0) { throw 'pytest failed' }
node tests/edge_review.mjs "$work/pytest/test_report_suite0/edge-pages" $work
```

检查 edge-* 下的 edge-verification.json、截图、下载草稿及复跑记录。详见[封板清单](docs/p3-final-checklist.md)。
