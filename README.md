# AI Eval Kit

面向本地源码可读专业智能体的极轻量评测与诊断工具包，包含两种模式：
1. **P01 专家团模式（推荐，跨项目开箱即用）**：基于宿主任务级 Skill（[Antigravity](hosts/antigravity/SKILL.md) / [Codex](hosts/codex/SKILL.md)）+ 极薄纯标准库审计与沙箱脚本，采用“开放式深度探索 + `Target SUT` 隔离推演 + 物理时序隔离独立复核 + 4 类扁平证据交付”。
2. **旧版离线 Spec 回放 CLI（向后兼容）**：用独立 Spec 检查外部 CLI 的实际产物，再用单文件 HTML 复核差异。

## P01 专家团快速上手（任意新 PC 1 分钟开测）

仅需 Python 3.11+（`scripts/` 下脚本**零第三方依赖**，仅用 Python 标准库）：

```powershell
# 1. 为待测本地项目生成剥离 .git / tests 的只读沙箱副本与初始哈希清单
python -X utf8 -B scripts/prep_sandbox.py --source <待测项目路径> --dest <沙箱目录>/target-readonly --readonly --manifest <沙箱目录>/sandbox-manifest.json

# 2. 在全新干净的 Antigravity / Codex 窗口中，套用 templates/dispatch-prompt-single.md（或 dispatch-prompt-ab.md）
#    并指定加载 hosts/antigravity/SKILL.md 或 hosts/codex/SKILL.md 执行独立测试。

# 3. 测后一键核验只读副本未被篡改
python -X utf8 -B scripts/prep_sandbox.py --verify --dest <沙箱目录>/target-readonly --manifest <沙箱目录>/sandbox-manifest.json

# 4. 一键审计底层会话日志（模型一致 / 0 越界读 / 独立复核先于初判落盘 / SHA256SUMS / 测试者与 Target SUT Token 分账）
python -X utf8 -B scripts/audit_session.py --conv-id <主窗会话ID> --allowed-dir <沙箱目录> --output-dir <沙箱目录>/output --out <审计结果>.json
```

详见 [宿主接入指南](hosts/README.md)、[单次委托模板](templates/dispatch-prompt-single.md) 与 [A/B 对照模板](templates/dispatch-prompt-ab.md)。

---

## 旧版离线回放架构（向后兼容）

```text
Codex / Antigravity / 其他宿主
  → evalkit CLI → runner → 外部适配器 → 靶标原生 CLI（只读输入）
  → evaluate → Spec + run.json + 受评证据 → eval.json
  → report → 复核页 → 人工草稿 → replay → 新运行目录
  → judge-prepare → 外部裁判回执 → judge-finalize → judge_result.json
```

## 环境和边界

Python 3.11+，运行依赖 jsonschema，开发测试用 pytest。在仓根 PowerShell 使用已有环境。首次配置可执行以下命令。

```powershell
uv venv --python 3.11
uv pip install --python .venv/Scripts/python.exe -e ".[test]"
```

以下示例中 `evalkit` 可用 `.venv/Scripts/evalkit.exe` 或 `.venv/Scripts/python.exe -X utf8 -m evalkit`。协议文件采用 UTF-8 JSON，stdout 为单行 JSON，stderr 为诊断。输出使用新路径。禁止导入或修改两座旧仓、全局安装 hosts 指引、推送或调用付费模型。

默认靶标为 `D:/android-gerrit-stability-review`，可用 `EVALKIT_STABILITY_ROOT` 和 `EVALKIT_STABILITY_PYTHON` 指向同基线的根目录和解释器。适配器以 `-X utf8 -B` 和 `PYTHONDONTWRITEBYTECODE=1` 执行 scripts/replay_diff.py，工作目录和原生输出位于本次 control 子目录。运行前后核对源状态。

## CLI 手册

```text
evalkit run --spec SPEC --case ID --run-dir EMPTY_DIR [宿主参数]
evalkit evaluate --spec SPEC --run DIR/run.json [--out NEW_EVAL]
evalkit report --records EVAL [EVAL ...] --output NEW_HTML [--seed INT] [--spec SPEC] [--judge-results RESULT ...]
evalkit replay --draft DRAFT --run-dir NEW_DIR [--spec SPEC] [宿主参数]
evalkit judge-prepare --spec SPEC --eval EVAL [--out REQUEST]
evalkit judge-finalize --request REQUEST --receipt RECEIPT --eval EVAL [--out RESULT]
```

- run 返回 0 表示 run.json 已落盘，靶标进程码见 target_exit_code。宿主参数见[接入指引](hosts/README.md)。
- evaluate 默认写同目录 eval.json。evaluate 和 replay 在必需项已证实失败时返回 1，其余有效评估返回 0。所有命令的协议或执行错误返回 2。
- report 返回 0 表示生成成功。保持 eval.json 与 run.json、证据相邻，旁证缺失或不一致时页面明示证据不可得。用 --seed 固定抽审，用可重复的 --spec 指定自定义 Spec。页面按必需项相反、缺证或无效比较、失败签名频次、通过项抽审展示。裁判分歧单列。
- 展开检查项，选择确认、异议或补证，填写理由与审阅人后下载 v2 草稿。保留原评估绝对路径及旁证。replay 校验封装摘要、原评估、证据快照和输入，按结构化字段复跑，写 parent_run_id 并强制 replay。自定义 Spec 无定位时显式传 --spec。同一 Spec ID、靶标版本及输入下判据变动会开启新评估并返回 spec_changed=true。
- 可选裁判只处理 case 的 semantic_checks，每项提供 check_id、二元条款 clause 和 evidence 数组（source 或 observation）。四样本默认未启用。prepare 默认生成 judge_request.json，外部按[回执 Schema](schemas/judge_receipt.schema.json)回填身份、关联摘要及逐项结论和理由。finalize 校验后另写 judge_result.json，保留硬 FAIL。两命令成功返回 0。报告自动读取同目录结果，额外结果用 --judge-results。

## 四态与样本

PASS 表示满足预期，FAIL 表示证实失败，INCONCLUSIVE 表示缺证，N/A 表示条件未触发。仅汇总适用 must_have，优先 FAIL，其次 INCONCLUSIVE。分母为零时输出 NO_APPLICABLE_CHECKS，至少一项适用且全部满足才为 PASS。nice_to_have 单列。

[四样本 Spec](specs/stability_mvp_4cases.json) 检查双空风险下构造行的 CR-1 候选，提前返回应使该候选消失。

| case | 采集与核验 | 整题 | evaluate 退出码 |
|---|---|---|---|
| case-1 | 新侧正例，第 35 行构造引用对齐 | PASS | 0 |
| case-2 | 新侧提前返回，第 43 行无候选，阳性引用 N/A | PASS | 0 |
| case-3 | 旧侧完整空列表，靶标退出 0 仍漏报 | FAIL | 1 |
| case-4 | 新侧部分导出，缺规则、路径、行号与引用 | INCONCLUSIVE | 0 |

## 跨宿主对比

1. 总控冻结后，各宿主独立核对 HEAD、候选清单和 Spec 字节摘要。按 [Codex](hosts/codex/SKILL.md) 或 [Antigravity](hosts/antigravity/SKILL.md) 模板运行 case-1 至 case-4。每题使用独立新目录，如 `.evalkit-runs/<批次>/<宿主>/<题号>`，逐题 evaluate 并保留完整目录。case-3 的 1 是预期业务结果。
2. 总控取得双方原件后，按下例在仓根汇入八份文件。将批次路径换成已核实的实际路径，保留每份记录的相邻证据。

```powershell
$batch = '.evalkit-runs/<批次>'
$records = foreach ($driver in 'codex','antigravity') {
    foreach ($number in 1..4) { Join-Path $batch "$driver/case-$number/eval.json" }
}
.venv/Scripts/evalkit.exe report --records @records --output "$batch/review.html" --seed 42
```

3. 按 case_id、spec_sha256、target_id、target_revision、input_sha256、check_id 对齐。键冲突标无效比较。核对 D5 排除记录，缓存命中或未知、复跑、隔离未证实、证据不可得及重复会话均须排除。核查实际隔离证明后再解释稳定性。

## 完整性与已知边界

record_sha256 覆盖除自身外的规范化运行记录。观测摘要绑定运行主体和产物索引，排除循环自引用。eval 的 run_sha256 绑定实际 run.json 字节。G1 整套重写并重算摘要需依靠外部冻结证据识别。G2 缺新版摘要的 C1 首轮记录需重跑。G3 宿主申报身份缺少独立认证。G4 当前跨宿主验证使用合成数据，真实双宿主结果待后续授权实跑。

## 开发验证

在仓根用 Node 24 与本机 Edge。每次使用新建的唯一临时根，pytest 会清理传给 --basetemp 的目录。Edge 使用回环 CDP 与独立 profile，可通过 EDGE_PATH 指定浏览器。

```powershell
$work = ".evalkit-runs/check-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $work
.venv/Scripts/python.exe -X utf8 -m pytest -q --basetemp "$work/pytest"
if ($LASTEXITCODE -ne 0) { throw 'pytest failed' }
node tests/edge_review.mjs "$work/pytest/test_report_suite0/edge-pages" $work
```

检查 edge-* 下的 edge-verification.json、截图、下载草稿及复跑记录。详见[封板清单](docs/p3-final-checklist.md)。
