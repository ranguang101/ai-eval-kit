"""Build a self-contained offline evaluation review."""

import base64
import hashlib
import html
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from .contracts import ProtocolError, decode_json, json_bytes, publish_bytes, sha256, validate
from .draft import DRAFT_KEYS
from .review_data import evidence_snapshot_digest, read_evaluation
from .runner import safe_output

ALIGN = ("case_id", "spec_sha256", "target_revision", "input_sha256", "target_id")
PALETTE = {"PASS": "pass", "FAIL": "fail", "INCONCLUSIVE": "pending", "NO_APPLICABLE_CHECKS": "neutral"}

STYLE = """
:root{color-scheme:light;--ink:#19233b;--muted:#4c5972;--border:#d8e0ec}
*{box-sizing:border-box}body{margin:0;background:#edf2f8;color:var(--ink);font:16px/1.55 system-ui,sans-serif}
header{background:#15233f;color:white;padding:1.7rem max(1rem,calc((100% - 68rem)/2));border-bottom:4px solid #7398d4}
h1,h2,h3,h4,p{margin:0 0 .55rem}h1{font-size:clamp(1.6rem,5vw,2.5rem)}h2{font-size:1.28rem}
main{max-width:70rem;margin:auto;padding:1rem;overflow-wrap:anywhere}
section,article{min-width:0}.panel,.record{background:white;border:1px solid var(--border);border-radius:12px;padding:1rem;margin-bottom:1rem}
.queue{list-style:none;padding:0;margin:0}.queue li{padding:.65rem .75rem;border-left:4px solid #91a5c2;background:#f4f7fc;margin:.45rem 0}
.queue li[data-kind=conflict]{border-color:#ab3748;background:#fff1f1}.meta{color:var(--muted)}
.pill{display:inline-block;padding:.14rem .6rem;border-radius:1rem;font-weight:700;margin-bottom:.45rem}
.pass{background:#d7f4e4;color:#155b33}.fail{background:#ffe0e2;color:#8d2335}
.pending{background:#fff0c9;color:#734600}.neutral{background:#e8edf4;color:#35445e}
.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.65rem}
.check{padding:.7rem;margin:.55rem 0;border:1px solid var(--border);border-radius:8px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:.2rem 0 .6rem;padding:.55rem;background:#f1f4fa;border-radius:5px;font-size:.83rem}
summary{cursor:pointer;font-weight:650}details>div{margin-top:.65rem}a{color:#234e8b}
label{display:block;font-weight:650;margin:.4rem 0}select,input,textarea,button{font:inherit;max-width:100%}
select,input,textarea{width:100%;border:1px solid #8795ab;border-radius:5px;padding:.3rem .45rem;background:white;color:var(--ink)}
textarea{resize:vertical;min-height:3rem}button{border:0;border-radius:6px;background:#203d71;color:white;padding:.48rem .8rem;cursor:pointer}
button:disabled{opacity:.65}p[role=status]{margin-top:.4rem}.reviewer{max-width:25rem}
@media (max-width:620px){.split{grid-template-columns:minmax(0,1fr)}.panel,.record{padding:.75rem}}
"""

SCRIPT = r"""
"use strict";
const drafts = JSON.parse(document.getElementById("draft-data").textContent);
async function digest(text) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join("");
}
for (const form of document.querySelectorAll("[data-review-form]")) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const status = form.querySelector("[role=status]");
    const reviewer = form.elements.reviewer.value.trim();
    const template = drafts[form.dataset.reviewForm];
    const reviews = [];
    for (const selection of form.querySelectorAll("[data-verdict]")) {
      if (!selection.value) continue;
      const reasonInput = form.elements.namedItem("reason-" + selection.dataset.verdict);
      const reason = reasonInput.value.trim();
      if (!reason) {
        status.textContent = "请为选中的裁决填写理由。";
        reasonInput.focus();
        return;
      }
      const check = template.checks[Number(selection.dataset.verdict)];
      const human = JSON.stringify({verdict: selection.value, reason});
      reviews.push(check.slice(0, -1) + "," + human.slice(1));
    }
    if (!reviewer || !reviews.length) {
      status.textContent = "请填写审阅人并选择至少一条裁决。";
      return;
    }
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const origin = JSON.stringify({
        ...template.origin, reviewer, reviewed_at: new Date().toISOString()
      });
      const payload_json = origin.slice(0, -1) + ',"reviews":[' + reviews.join(",") + "]}";
      const envelope = {schema_version: "2.0", payload_json, draft_sha256: await digest(payload_json)};
      const url = URL.createObjectURL(new Blob([JSON.stringify(envelope, null, 2)], {type: "application/json"}));
      const link = document.createElement("a");
      link.href = url;
      link.download = "review-draft-v2.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      status.textContent = "草稿已导出。";
    } catch (error) {
      status.textContent = "草稿导出失败：" + error.message;
    } finally {
      button.disabled = false;
    }
  });
}
"""


def _escape(value):
    return html.escape(str(value), quote=True)


def _pre(value):
    return f"<pre>{_escape(json.dumps(value, ensure_ascii=False, indent=2))}</pre>"


def _block(label, value):
    return f"<div><h4>{label}</h4>{_pre(value)}</div>"


def _spec_index(paths, records):
    source_specs = Path(__file__).resolve().parent.parent / "specs"
    candidates = [
        *paths, *(row.path.with_name("spec.json") for row in records),
        *(Path.cwd() / "specs").glob("*.json"), *source_specs.glob("*.json"),
    ]
    index = {}
    for path in candidates:
        if path.is_file():
            index.setdefault(sha256(path.read_bytes()), path.resolve().as_posix())
    return index


def _isolated(driver):
    unknown = {"", "unknown", "none", "unverified", "n/a", "missing"}
    return (
        driver["identity_source"] == "host_observed"
        and all(driver[key].strip().lower() not in unknown for key in ("host", "isolation_mode", "session_id"))
        and driver["session_reset"] is True and driver["environment_reset"] is True
    )


def _rows(records):
    rows = []
    for index, record in enumerate(records, 1):
        data = record.evaluation
        driver = next(actor for actor in data["actors"] if actor["role"] == "driver")
        try:
            evidence, error = record.evidence(), None
        except (ValueError, OSError) as exc:
            evidence, error = None, str(exc)
        reasons = []
        if evidence is None:
            reasons.append("证据不可得")
        if driver["cache_used"] is not False:
            reasons.append("命中缓存" if driver["cache_used"] is True else "缓存状态未证实")
        if driver["execution_mode"] == "replay":
            reasons.append("草稿复跑")
        if not _isolated(driver):
            reasons.append("隔离未证实")
        rows.append({
            "index": index, "record": record, "data": data, "driver": driver,
            "key": tuple(data[key] for key in ALIGN), "evidence": evidence, "error": error, "excluded": reasons,
        })
    sessions = Counter(
        (row["key"], row["driver"]["host"], row["driver"]["session_id"])
        for row in rows if not row["excluded"]
    )
    for row in rows:
        if sessions[row["key"], row["driver"]["host"], row["driver"]["session_id"]] > 1:
            row["excluded"].append("会话重复")
    return rows


def _record_link(row, check=None):
    index = row["index"]
    suffix = f"-{_escape(check['check_id'])}" if check else ""
    label = f"{row['data']['case_id']} / {row['driver']['host']} · #{index}"
    return f'<a href="#run-{index}{suffix}">{_escape(label)}</a>'


def _queue(rows, seed):
    cohorts = defaultdict(list)
    case_keys = defaultdict(set)
    check_sets = defaultdict(set)
    failures = defaultdict(list)
    audit = []
    unresolved = []
    for row in rows:
        data = row["data"]
        case_keys[data["case_id"]].add(row["key"])
        check_sets[row["key"]].add(frozenset(check["check_id"] for check in data["checks"]))
        if row["evidence"] is None:
            unresolved.append(f"证据不可得 · {_record_link(row)}")
        for check in data["checks"]:
            cohorts[(*row["key"], check["check_id"])].append((row, check))
            if check["tier"] == "must_have" and check["status"] == "INCONCLUSIVE":
                unresolved.append(f"必需项缺证 · {_escape(check['check_id'])} · {_record_link(row, check)}")
            if check["failure_signature"]:
                failures[(*row["key"], check["failure_signature"])].append((row, check))
            if data["overall_status"] == "PASS" and row["evidence"] and check["status"] == "PASS":
                audit.append((row, check))
    items = []
    for key, entries in cohorts.items():
        passes, fails = [], []
        for row, check in entries:
            if check["tier"] != "must_have" or row["evidence"] is None:
                continue
            if check["status"] == "PASS":
                passes.append((row, check))
            if check["status"] == "FAIL":
                fails.append((row, check))
        pair = next((
            (left, right) for left in passes for right in fails
            if left[0]["driver"]["host"] != right[0]["driver"]["host"]
            and all(entry[0]["driver"]["host"].lower() not in ("unknown", "n/a") for entry in (left, right))
        ), None)
        if pair:
            items.append(("conflict", f"跨宿主必需项相反 · {_escape(key[-1])} · "
                          f"PASS {_record_link(*pair[0])} / FAIL {_record_link(*pair[1])}"))
    for case, keys in case_keys.items():
        if len(keys) > 1:
            items.append(("invalid", f"无效比较 · {_escape(case)} 的 Spec、靶标或输入对齐键不一致。"))
        elif len(check_sets[next(iter(keys))]) > 1:
            items.append(("invalid", f"无效比较 · {_escape(case)} 的检查项集合不一致。"))
    items.extend(("inconclusive", message) for message in unresolved)
    for key, entries in sorted(failures.items(), key=lambda item: -len(item[1])):
        row, check = entries[0]
        refs = ", ".join(check["evidence_refs"]) or "无证据引用"
        items.append(("signature", f"{_escape(key[-1])} · {len(entries)} 次 · "
                      f"首条 {_record_link(row, check)} · {_escape(refs)}"))
    if audit:
        row, check = random.Random(seed).choice(audit)
        items.append(("audit", f"通过项抽审 · {_escape(check['check_id'])} · {_record_link(row, check)}"))
    return items


def _judge_entries(paths, rows):
    by_digest = {row["record"].eval_sha256: row for row in rows}
    groups = defaultdict(dict)
    items = []
    for path in dict.fromkeys(path.resolve() for path in paths):
        result = decode_json(path.read_bytes())
        validate("judge_result", result)
        row = by_digest.get(result["eval_sha256"])
        if row is None or any(result[key] != row["data"][key] for key in (
            "run_id", "case_id", "spec_sha256", "run_sha256", "overall_status",
        )):
            raise ProtocolError("Judge result does not match a report evaluation")
        hard = {check["check_id"]: check["status"] for check in row["data"]["checks"]}
        actor = result["judge"]
        identity = (actor["host"], actor["model_identity"], actor["session_id"])
        seen = set()
        for check in result["checks"]:
            check_id = check["check_id"]
            if check_id in seen or check["hard_status"] != hard.get(check_id):
                raise ProtocolError("Judge result check is duplicated or disagrees with the original hard judgment")
            seen.add(check_id)
            disagreement = hard.get(check_id) in ("PASS", "FAIL") and hard[check_id] != check["judge_status"]
            effective = "FAIL" if hard.get(check_id) == "FAIL" else check["judge_status"]
            if check["disagreement"] != disagreement or check["effective_status"] != effective:
                raise ProtocolError("Judge result is inconsistent with the hard judgment")
            if disagreement:
                items.append(("judge-conflict", f"{_escape(check_id)} · 硬判 {_escape(check['hard_status'])} / "
                              f"裁判 {_escape(check['judge_status'])} · {_record_link(row)} · {_escape(check['reason'])}"))
            group = groups[row["key"], result["evidence_bundle_sha256"], check_id]
            verdict = check["judge_status"]
            if identity in group and group[identity] != verdict:
                raise ProtocolError("Conflicting judge results for the same judge session and evidence")
            group[identity] = verdict
    for (_, digest, check_id), votes in groups.items():
        if len(set(votes.values())) > 1:
            detail = " / ".join(f"{host} · {model} · {session}（{vote}）"
                                for (host, model, session), vote in votes.items())
            items.append(("judge-conflict", f"同一证据包裁判分歧 · {_escape(check_id)} · {_escape(digest[:12])} · {_escape(detail)}"))
    return items


def _source_excerpt(lines, refs):
    highlights = {item["line"] for item in refs if type(item.get("line")) is int and 1 <= item["line"] <= len(lines)}
    visible = sorted({offset for line in highlights for offset in range(max(1, line-2), min(len(lines), line+2)+1)})
    if not visible:
        return "\n".join(f"{index:>4}  {line}" for index, line in enumerate(lines, 1))
    return "\n".join(f"{line:>4}  {lines[line-1]}" for line in visible)


def _candidate_references(candidates):
    if not isinstance(candidates, list):
        return []
    references = []
    for candidate in candidates:
        if isinstance(candidate, dict) and isinstance(candidate.get("references"), list):
            references.extend(
                {"rule_id": candidate.get("rule_id"), **ref} for ref in candidate["references"] if isinstance(ref, dict)
            )
    return references


def _control(index):
    return f"""
    <div class="split"><label>人工裁决<select data-verdict="{index}">
    <option value="">选择裁决</option><option value="confirm">确认</option>
    <option value="dispute">异议</option><option value="needs_more_evidence">补证</option>
    </select></label><label>裁决理由<textarea name="reason-{index}"></textarea></label></div>"""


def _checks(row):
    checks = row["data"]["checks"]
    html_parts = []
    for tier, label in (("must_have", "必需项"), ("nice_to_have", "观察项")):
        html_parts.append(f'<section class="tier"><h3>{label}</h3>')
        entries = [(index, check) for index, check in enumerate(checks) if check["tier"] == tier]
        if not entries:
            html_parts.append('<p class="meta">无检查项</p>')
        for index, check in entries:
            html_parts.append(
                f'<details class="check" id="run-{row["index"]}-{_escape(check["check_id"])}">'
                f'<summary>{_escape(check["check_id"])} · {_escape(check["status"])} · '
                f'{_escape(check["applicability"])}</summary>'
                f'<div class="split">{_block("观察", check["observed"])}{_block("预期", check["expected"])}'
                f'{_block("证据引用", check["evidence_refs"])}{_block("缺失证据", check["missing_evidence"])}</div>'
                f'{_control(index) if row["evidence"] else ""}</details>'
            )
        html_parts.append("</section>")
    return "".join(html_parts)


def _record_html(row, drafts, specs):
    data, index = row["data"], row["index"]
    required = [check for check in data["checks"] if check["tier"] == "must_have"]
    applicable = sum(check["applicability"] == "applicable" for check in required)
    status = data["overall_status"]
    palette = "neutral" if status == "PASS" and row["evidence"] is None else PALETTE[status]
    parts = [
        f'<article class="record" id="run-{index}"><h2>{_escape(data["case_id"])} · '
        f'{_escape(row["driver"]["host"])}</h2>',
        f'<span class="pill {palette}">{_escape(status)}</span>',
        f'<p>适用必需项 {applicable}/{len(required)}</p><p class="meta">运行 {_escape(data["run_id"])}</p>',
        f'<details><summary>运行身份与对齐键</summary><div class="split">'
        f'{_block("参与者", data["actors"])}{_block("对齐键", {key: data[key] for key in ALIGN})}</div></details>',
    ]
    divergence = data["first_observable_divergence"]
    if divergence:
        parts.append(
            f'<section><h3>首个可观察偏离 · {_escape(divergence["check_id"])}</h3>'
            f'<div class="split">{_block("观察位置", divergence["observed_location"])}'
            f'{_block("待核实根因", divergence["root_cause_hypothesis"])}</div></section>'
        )
    evidence = row["evidence"]
    if evidence:
        run, (_, lines, artifact, observation) = evidence
        candidates = observation.get("candidates")
        refs = _candidate_references(candidates)
        source = _source_excerpt(lines, refs)
        citation = _pre(refs) if isinstance(candidates, list) else '<p>候选明细证据不可得</p>'
        parts.append(
            f'<details><summary>原文证据 · {_escape(artifact["coverage"])}</summary><div class="split">'
            f'<div><h4>源码行</h4><pre>{_escape(source)}</pre></div><div><h4>候选引用</h4>{citation}</div>'
            f'</div></details>'
        )
        if data["checks"]:
            record = row["record"]
            drafts[index] = {
                "origin": {
                    **{key: data[key] for key in DRAFT_KEYS}, "eval_sha256": record.eval_sha256,
                    "eval_path": record.path.as_posix(), "spec_path": specs.get(data["spec_sha256"]),
                    "evidence_snapshot_sha256": evidence_snapshot_digest(run),
                },
                # Preserve expectation numbers without rounding through JavaScript.
                "checks": [json_bytes({
                    "check_id": check["check_id"], "automatic_status": check["status"], "expected": check["expected"],
                }).decode("utf-8") for check in data["checks"]],
            }
    else:
        parts.append(f'<p class="meta">证据不可得 · {_escape(row["error"])}</p>')
    if index in drafts:
        parts.append(f'<form data-review-form="{index}">')
    parts.append(_checks(row))
    if index in drafts:
        parts.append('<label class="reviewer">审阅人<input name="reviewer" required></label>'
                     '<button type="submit">导出复核草稿</button><p role="status"></p></form>')
    parts.append("</article>")
    return "".join(parts)


def _panel(title, panel_id, items, empty):
    content = "".join(f'<li data-kind="{kind}">{item}</li>' for kind, item in items)
    body = f'<ol class="queue">{content}</ol>' if content else f'<p class="meta">{empty}</p>'
    return f'<section class="panel" id="{panel_id}"><h2>{title}</h2>{body}</section>'


def report(record_paths, out, *, seed=None, spec_paths=(), judge_paths=()):
    records = [read_evaluation(path) for path in record_paths]
    if len({record.evaluation["run_id"] for record in records}) != len(records):
        raise ProtocolError("Report contains duplicate run IDs")
    rows = _rows(records)
    queue = _queue(rows, seed)
    companions = [record.path.with_name("judge_result.json") for record in records]
    verdicts = _judge_entries([*judge_paths, *(path for path in companions if path.is_file())], rows)
    excluded = [row for row in rows if row["excluded"]]
    denominator = len(rows) - len(excluded)
    drafts = {}
    specs = _spec_index(spec_paths, records)
    record_html = "".join(_record_html(row, drafts, specs) for row in rows)
    embedded = json_bytes(drafts).decode("utf-8").translate({
        ord(char): f"\\u{ord(char):04x}" for char in "<>&\u2028\u2029"
    })
    findings = _panel("被测执行差异", "execution-differences", queue, "无待复核差异")
    judge = _panel("裁判分歧", "judge-differences", verdicts, "无已记录裁判分歧")
    omissions = _panel(
        f"D5 独立重跑分母 {denominator}/{len(rows)}", "d5",
        [("excluded", f"{_record_link(row)} · {_escape('、'.join(row['excluded']))}") for row in excluded],
        "无排除记录",
    )
    script_hash = base64.b64encode(hashlib.sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii")
    document = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'">
<title>评测复核</title><style>{STYLE}</style></head>
<body><header><h1>评测复核</h1></header><main>{findings}{judge}{omissions}{record_html}</main>
<script type="application/json" id="draft-data">{embedded}</script><script>{SCRIPT}</script></body></html>
"""
    publish_bytes(safe_output(out), document.encode("utf-8"))
    return {"records": len(rows), "independent_runs": denominator, "excluded_runs": len(excluded)}
