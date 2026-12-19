//! Pure deterministic runtime `PreToolUse` guardrail & intent-outcome reconciliation kernel.
//!
//! Mirrors `policy_check.evaluate` + `guardrail.decide_pure` + `guardrail.outcomes_from_rows`
//! in Python (`tests/rust_guardrail_parity.py` checks differential parity across seeded models,
//! arguments, source-drift sets, and intent journals), while `proofs/rattle/` formally proves
//! the decision lattice and intent-outcome reconciliation invariants in `#![total]` Rattle and
//! zero-axiom dual-kernel AnTT.
//!
//! Epistemic & safety contract:
//! - Passing modeled checks NEVER emits `"allow"` — only `"deny" | "ask" | "none"`.
//! - Every response carries `"execution_authorized": false`.
//! - Pure JSON in, JSON out; no file, network, or subprocess access.

use crate::pyjson;
use serde_json::{json, Map, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeSet, HashMap, HashSet};

pub const MAX_ITEMS: usize = 256;
pub const MAX_GUARDS: usize = 200;

#[derive(Clone, Debug, PartialEq, Eq)]
enum Scalar {
    Int(i64),
    Str(String),
    Bool(bool),
}

impl Scalar {
    fn kind_name(&self) -> &'static str {
        match self {
            Self::Int(_) => "integer",
            Self::Str(_) => "string",
            Self::Bool(_) => "boolean",
        }
    }
}

fn parse_scalar(v: &Value) -> Result<Scalar, String> {
    match v {
        Value::Bool(b) => Ok(Scalar::Bool(*b)),
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                if i == i64::MIN {
                    return Err("integer outside signed 63-bit magnitude budget".into());
                }
                Ok(Scalar::Int(i))
            } else if let Some(u) = n.as_u64() {
                if u <= i64::MAX as u64 {
                    Ok(Scalar::Int(u as i64))
                } else {
                    Err("integer outside signed 63-bit magnitude budget".into())
                }
            } else {
                Err("values must be integers, strings, or booleans; no floats/null".into())
            }
        }
        Value::String(s) => {
            if s.chars().count() <= 4096 {
                Ok(Scalar::Str(s.clone()))
            } else {
                Err("string exceeds budget".into())
            }
        }
        _ => Err("values must be integers, strings, or booleans; no floats/null".into()),
    }
}

fn valid_policy_id(s: &str) -> bool {
    let bytes = s.as_bytes();
    !bytes.is_empty()
        && bytes.len() <= 80
        && bytes[0].is_ascii_alphabetic()
        && bytes
            .iter()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-'))
}

fn valid_policy_text(v: &Value) -> bool {
    let Some(s) = v.as_str() else {
        return false;
    };
    let trimmed = s.trim_matches(|c: char| {
        c.is_whitespace() || matches!(c, '\x1c'..='\x1f' | '\u{0085}')
    });
    let count = trimmed.chars().count();
    (1..=4096).contains(&count)
}

fn keys_exact(obj: &Map<String, Value>, expected: &[&str]) -> bool {
    obj.len() == expected.len() && expected.iter().all(|k| obj.contains_key(*k))
}

fn validate_check(check_val: &Value, fields: &Map<String, Value>) -> Result<(), String> {
    let check = check_val.as_object().ok_or("check: expected object")?;
    if !keys_exact(check, &["left", "op", "right"]) {
        return Err("check: expected keys ['left', 'op', 'right']".into());
    }
    let left = check["left"]
        .as_str()
        .ok_or("check.left: unknown field")?;
    let left_type = fields
        .get(left)
        .and_then(Value::as_str)
        .ok_or("check.left: unknown field")?;
    let op = check["op"]
        .as_str()
        .ok_or("check.op: unsupported operator")?;
    if !matches!(op, "eq" | "ne" | "lt" | "lte" | "gt" | "gte") {
        return Err("check.op: unsupported operator".into());
    }
    let right = check["right"]
        .as_object()
        .ok_or("check.right: expected one operand")?;
    if right.len() != 1 {
        return Err("check.right: expected one operand".into());
    }
    let (r_kind, r_val) = right.iter().next().ok_or("check.right: expected one operand")?;
    let right_type = match r_kind.as_str() {
        "value" => parse_scalar(r_val)?.kind_name(),
        "field" => {
            let fname = r_val.as_str().ok_or("check.right: unknown field")?;
            fields
                .get(fname)
                .and_then(Value::as_str)
                .ok_or("check.right: unknown field")?
        }
        "subtract" => {
            let refs = r_val
                .as_array()
                .ok_or("subtract: expected two declared integer fields")?;
            if refs.len() != 2
                || !refs.iter().all(|item| {
                    item.as_str()
                        .and_then(|f| fields.get(f))
                        .and_then(Value::as_str)
                        == Some("integer")
                })
            {
                return Err("subtract: expected two declared integer fields".into());
            }
            "integer"
        }
        _ => return Err("check.right: unsupported operand; no expressions or code".into()),
    };
    if left_type != right_type {
        return Err("check: operand types differ".into());
    }
    if !matches!(op, "eq" | "ne") && right_type != "integer" {
        return Err("ordering requires integer operands".into());
    }
    Ok(())
}

/// Validates a domain skill `model.json` identically to `policy_check.validate_policy`.
pub fn validate_policy(model_val: &Value) -> Result<(), String> {
    let model = model_val.as_object().ok_or("model must be an object")?;
    let inputs = model
        .get("inputs")
        .and_then(Value::as_object)
        .ok_or("inputs: expected task schemas")?;
    if inputs.is_empty() || inputs.len() > MAX_ITEMS {
        return Err("inputs: expected task schemas".into());
    }
    for (task, fields_val) in inputs {
        if !valid_policy_id(task) {
            return Err("task: invalid identifier".into());
        }
        let fields = fields_val
            .as_object()
            .ok_or("task fields: expected bounded object")?;
        if fields.len() > 64 {
            return Err("task fields: expected bounded object".into());
        }
        for (field, kind_val) in fields {
            if !valid_policy_id(field) {
                return Err("field: invalid identifier".into());
            }
            let Some(kind) = kind_val.as_str() else {
                return Err("unsupported field type".into());
            };
            if !matches!(kind, "integer" | "string" | "boolean") {
                return Err("unsupported field type".into());
            }
        }
    }

    let mut ids: HashSet<String> = HashSet::new();
    let mut covered: BTreeSet<String> = BTreeSet::new();

    let rules = model
        .get("rules")
        .and_then(Value::as_array)
        .ok_or("rules: expected bounded list")?;
    if rules.len() > MAX_ITEMS {
        return Err("rules: expected bounded list".into());
    }
    for rule_val in rules {
        let rule = rule_val.as_object().ok_or("rule: expected object")?;
        if !keys_exact(rule, &["id", "task", "statement", "status", "evidence", "check"]) {
            return Err("rule: unexpected keys".into());
        }
        let id = rule["id"].as_str().ok_or("rule.id: invalid identifier")?;
        if !valid_policy_id(id) || !ids.insert(id.to_owned()) {
            return Err("duplicate or invalid rule.id".into());
        }
        let task = rule["task"]
            .as_str()
            .ok_or("rule references unknown task")?;
        let Some(task_fields) = inputs.get(task).and_then(Value::as_object) else {
            return Err("rule references unknown task".into());
        };
        covered.insert(task.to_owned());
        if !valid_policy_text(&rule["statement"]) {
            return Err("rule.statement: expected nonempty text".into());
        }
        if !matches!(rule["status"].as_str(), Some("observed" | "inferred")) {
            return Err("rule.status must be observed or inferred".into());
        }
        let evidence = rule["evidence"]
            .as_array()
            .ok_or("rule.evidence: expected bounded list")?;
        if evidence.is_empty() || evidence.len() > MAX_ITEMS {
            return Err("rule requires evidence".into());
        }
        for ev in evidence {
            if !ev.as_str().is_some_and(valid_policy_id) {
                return Err("rule.evidence: invalid identifier".into());
            }
        }
        if !rule["check"].is_null() {
            validate_check(&rule["check"], task_fields)?;
        }
    }

    for section in ["unknowns", "conflicts"] {
        let items = model
            .get(section)
            .and_then(Value::as_array)
            .ok_or_else(|| format!("{section}: expected bounded list"))?;
        if items.len() > MAX_ITEMS {
            return Err(format!("{section}: expected bounded list"));
        }
        for item_val in items {
            let item = item_val
                .as_object()
                .ok_or_else(|| format!("{section}: expected object"))?;
            if !keys_exact(item, &["id", "task", "statement", "evidence"]) {
                return Err(format!("{section}: unexpected keys"));
            }
            let id = item["id"]
                .as_str()
                .ok_or_else(|| format!("{section}.id: invalid identifier"))?;
            if !valid_policy_id(id) || !ids.insert(id.to_owned()) {
                return Err("duplicate or invalid blocker id".into());
            }
            let task = item["task"]
                .as_str()
                .ok_or_else(|| format!("{section}: unknown task"))?;
            if !inputs.contains_key(task) {
                return Err(format!("{section}: unknown task"));
            }
            covered.insert(task.to_owned());
            if !valid_policy_text(&item["statement"]) {
                return Err(format!("{section}.statement: expected nonempty text"));
            }
            let refs = item["evidence"]
                .as_array()
                .ok_or_else(|| format!("{section}.evidence: expected bounded list"))?;
            if refs.len() > MAX_ITEMS {
                return Err(format!("{section}.evidence: expected bounded list"));
            }
            let mut distinct = HashSet::new();
            for r in refs {
                let s = r
                    .as_str()
                    .ok_or_else(|| format!("{section}.evidence: invalid identifier"))?;
                if !valid_policy_id(s) {
                    return Err(format!("{section}.evidence: invalid identifier"));
                }
                distinct.insert(s);
            }
            if section == "conflicts" && distinct.len() < 2 {
                return Err("conflicts require two distinct evidence references".into());
            }
        }
    }

    let expected_tasks: BTreeSet<String> = inputs.keys().cloned().collect();
    if covered != expected_tasks {
        return Err("each task needs at least one rule or explicit blocker".into());
    }
    Ok(())
}

fn eval_check_predicate(check: &Map<String, Value>, values: &HashMap<String, Scalar>) -> Result<bool, String> {
    let left_name = check["left"].as_str().ok_or("missing left")?;
    let left = values.get(left_name).ok_or("missing left value")?;
    let op = check["op"].as_str().ok_or("missing op")?;
    let right_obj = check["right"].as_object().ok_or("missing right")?;
    let (r_kind, r_val) = right_obj.iter().next().ok_or("missing right")?;
    let right = match r_kind.as_str() {
        "value" => parse_scalar(r_val)?,
        "field" => {
            let fname = r_val.as_str().ok_or("invalid right field")?;
            values.get(fname).cloned().ok_or("missing right value")?
        }
        "subtract" => {
            let arr = r_val.as_array().ok_or("invalid subtract")?;
            let a_name = arr[0].as_str().ok_or("invalid subtract a")?;
            let b_name = arr[1].as_str().ok_or("invalid subtract b")?;
            let (Some(Scalar::Int(a)), Some(Scalar::Int(b))) = (values.get(a_name), values.get(b_name)) else {
                return Err("subtract requires integer values".into());
            };
            let diff = (*a as i128) - (*b as i128);
            if diff.abs() > i64::MAX as i128 {
                return Err("integer outside signed 63-bit magnitude budget".into());
            }
            Scalar::Int(diff as i64)
        }
        _ => return Err("unsupported right operand".into()),
    };

    match (left, &right, op) {
        (Scalar::Int(l), Scalar::Int(r), "eq") => Ok(l == r),
        (Scalar::Int(l), Scalar::Int(r), "ne") => Ok(l != r),
        (Scalar::Int(l), Scalar::Int(r), "lt") => Ok(l < r),
        (Scalar::Int(l), Scalar::Int(r), "lte") => Ok(l <= r),
        (Scalar::Int(l), Scalar::Int(r), "gt") => Ok(l > r),
        (Scalar::Int(l), Scalar::Int(r), "gte") => Ok(l >= r),
        (Scalar::Str(l), Scalar::Str(r), "eq") => Ok(l == r),
        (Scalar::Str(l), Scalar::Str(r), "ne") => Ok(l != r),
        (Scalar::Bool(l), Scalar::Bool(r), "eq") => Ok(l == r),
        (Scalar::Bool(l), Scalar::Bool(r), "ne") => Ok(l != r),
        _ => Err("operand types incompatible with operator".into()),
    }
}

/// Evaluates one task against supplied scalar inputs, matching `policy_check.evaluate`.
pub fn evaluate_policy(model_val: &Value, task: &str, values_val: &Value) -> Result<Value, String> {
    validate_policy(model_val)?;
    let model = model_val.as_object().ok_or("model must be an object")?;
    let inputs = model["inputs"].as_object().ok_or("missing inputs")?;
    let fields = inputs
        .get(task)
        .and_then(Value::as_object)
        .ok_or("unknown task")?;
    let raw_values = values_val
        .as_object()
        .ok_or("input fields must exactly match the task schema")?;
    if raw_values.len() != fields.len() || !fields.keys().all(|k| raw_values.contains_key(k)) {
        return Err("input fields must exactly match the task schema".into());
    }
    let mut typed_values: HashMap<String, Scalar> = HashMap::with_capacity(fields.len());
    for (field, kind_val) in fields {
        let expected_kind = kind_val.as_str().unwrap_or("");
        let parsed = parse_scalar(&raw_values[field])?;
        if parsed.kind_name() != expected_kind {
            return Err(format!("{field}: expected {expected_kind}"));
        }
        typed_values.insert(field.clone(), parsed);
    }

    let mut passed: Vec<String> = Vec::new();
    let mut failed: Vec<String> = Vec::new();
    let mut blockers: Vec<String> = Vec::new();

    for section in ["unknowns", "conflicts"] {
        if let Some(arr) = model[section].as_array() {
            for item in arr {
                if item.get("task").and_then(Value::as_str) == Some(task) {
                    if let Some(id) = item.get("id").and_then(Value::as_str) {
                        blockers.push(id.to_owned());
                    }
                }
            }
        }
    }

    if let Some(rules) = model["rules"].as_array() {
        for rule in rules {
            if rule.get("task").and_then(Value::as_str) != Some(task) {
                continue;
            }
            let id = rule
                .get("id")
                .and_then(Value::as_str)
                .ok_or("missing rule id")?
                .to_owned();
            let status = rule.get("status").and_then(Value::as_str).unwrap_or("");
            let check = rule.get("check").unwrap_or(&Value::Null);
            if status != "observed" || check.is_null() {
                blockers.push(id);
            } else {
                let check_obj = check.as_object().ok_or("invalid rule check")?;
                if eval_check_predicate(check_obj, &typed_values)? {
                    passed.push(id);
                } else {
                    failed.push(id);
                }
            }
        }
    }

    let status = if !failed.is_empty() {
        "CHECKS_FAIL"
    } else if !blockers.is_empty() {
        "NEEDS_REVIEW"
    } else {
        "CHECKS_PASS"
    };

    Ok(json!({
        "status": status,
        "task": task,
        "passed": passed,
        "failed": failed,
        "blockers": blockers,
        "execution_authorized": false,
        "scope": "Supplied values and modeled conditions only; no live-state or authorization guarantee."
    }))
}

fn valid_tool_glob(s: &str) -> bool {
    (1..=200).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'*' | b'.' | b'-'))
}

fn valid_arg_path(s: &str) -> bool {
    let parts: Vec<&str> = s.split('.').collect();
    (1..=8).contains(&parts.len())
        && parts.iter().all(|p| {
            (1..=64).contains(&p.len())
                && p.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
        })
}

fn glob_match_star(pattern: &str, text: &str) -> bool {
    let p = pattern.as_bytes();
    let t = text.as_bytes();
    let (mut pi, mut ti) = (0usize, 0usize);
    let (mut star_pi, mut star_ti) = (None::<usize>, 0usize);

    while ti < t.len() {
        if pi < p.len() && p[pi] == b'*' {
            star_pi = Some(pi);
            star_ti = ti;
            pi += 1;
        } else if pi < p.len() && p[pi] == t[ti] {
            pi += 1;
            ti += 1;
        } else if let Some(sp) = star_pi {
            pi = sp + 1;
            star_ti += 1;
            ti = star_ti;
        } else {
            return false;
        }
    }
    while pi < p.len() && p[pi] == b'*' {
        pi += 1;
    }
    pi == p.len()
}

fn validate_guards(guards_val: &Value) -> Result<&Vec<Value>, String> {
    let guards = guards_val
        .as_array()
        .ok_or("guardrails.json: guards is a list")?;
    if guards.len() > MAX_GUARDS {
        return Err("guardrails.json: guards is a list".into());
    }
    for (idx, g_val) in guards.iter().enumerate() {
        let where_label = format!("guardrails.json guard {}", idx + 1);
        let g = g_val
            .as_object()
            .ok_or_else(|| format!("{where_label}: tool, skill, task and fields"))?;
        if !keys_exact(g, &["tool", "skill", "task", "fields"]) {
            return Err(format!("{where_label}: tool, skill, task and fields"));
        }
        if !g["tool"].as_str().is_some_and(valid_tool_glob) {
            return Err(format!(
                "{where_label}: tool is a tool name (mcp__server__tool) or a glob of one"
            ));
        }
        if !g["skill"].is_string() || !g["task"].is_string() {
            return Err(format!("{where_label}: skill and task are names"));
        }
        let fields = g["fields"]
            .as_object()
            .ok_or_else(|| format!("{where_label}: fields maps task inputs"))?;
        if fields.len() > 64 {
            return Err(format!("{where_label}: fields maps task inputs"));
        }
        for (field, src) in fields {
            let ok = if let Some(path_str) = src.as_str() {
                valid_arg_path(path_str)
            } else if let Some(obj) = src.as_object() {
                if keys_exact(obj, &["value"]) {
                    let v = &obj["value"];
                    v.is_boolean() || v.is_string() || v.is_i64() || v.is_u64()
                } else {
                    false
                }
            } else {
                false
            };
            if !ok {
                return Err(format!(
                    "{where_label}: {field} is an argument path (a.b.c) or {{\"value\": constant}}"
                ));
            }
        }
    }
    Ok(guards)
}

fn argument_at_path<'a>(arguments: &'a Value, path: &str) -> Option<&'a Value> {
    let mut cur = arguments;
    for part in path.split('.') {
        match cur {
            Value::Object(map) => {
                cur = map.get(part)?;
            }
            Value::Array(arr) => {
                if part.is_empty() || !part.bytes().all(|b| b.is_ascii_digit()) {
                    return None;
                }
                let idx = part.parse::<usize>().ok()?;
                cur = arr.get(idx)?;
            }
            _ => return None,
        }
    }
    Some(cur)
}

/// Computes the 32-hex-char SHA-256 call fingerprint identically to `guardrail.fingerprint`.
pub fn fingerprint(tool: &str, arguments: &Value) -> String {
    let body = pyjson::dumps(&json!({"input": arguments, "tool": tool}), None, false);
    let digest = Sha256::digest(body.as_bytes());
    let mut hex = String::with_capacity(64);
    for b in digest {
        use std::fmt::Write as _;
        let _ = write!(&mut hex, "{b:02x}");
    }
    hex.truncate(32);
    hex
}

fn py_truthy(val: Option<&Value>) -> bool {
    match val {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => {
            if let Some(i) = n.as_i64() {
                i != 0
            } else if let Some(u) = n.as_u64() {
                u != 0
            } else {
                n.as_f64().is_some_and(|f| f != 0.0)
            }
        }
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

fn py_at_sort_key(row: &Map<String, Value>) -> String {
    match row.get("at") {
        None => String::new(),
        Some(Value::String(s)) => s.clone(),
        Some(Value::Null) => "None".into(),
        Some(Value::Bool(b)) => if *b { "True" } else { "False" }.into(),
        Some(other) => pyjson::dumps(other, None, false),
    }
}

/// Pure intent-outcome reconciliation state machine matching `guardrail.outcomes_from_rows`.
pub fn outcomes_from_rows(rows: &[Value]) -> Vec<Value> {
    let mut order: Vec<String> = Vec::new();
    let mut intents: HashMap<String, Map<String, Value>> = HashMap::new();

    for row_val in rows {
        let Some(row) = row_val.as_object() else {
            continue;
        };
        let Some(id) = row.get("id").and_then(Value::as_str) else {
            continue;
        };
        let event = row.get("event").and_then(Value::as_str).unwrap_or("");
        if event == "intent" {
            let mut entry = row.clone();
            entry.insert("outcome".into(), json!("UNKNOWN"));
            entry.insert("ended_at".into(), Value::Null);
            if !intents.contains_key(id) {
                order.push(id.to_owned());
            }
            intents.insert(id.to_owned(), entry);
        } else if matches!(event, "done" | "failed" | "not_run" | "reconciled") {
            if let Some(intent) = intents.get_mut(id) {
                let outcome = if event == "failed" {
                    if py_truthy(row.get("uncertain")) {
                        "UNKNOWN"
                    } else {
                        "FAILED"
                    }
                } else {
                    match event {
                        "done" => "DONE",
                        "not_run" => "NOT_RUN",
                        "reconciled" => "RECONCILED",
                        _ => unreachable!(),
                    }
                };
                intent.insert("outcome".into(), json!(outcome));
                intent.insert(
                    "ended_at".into(),
                    row.get("at").cloned().unwrap_or(Value::Null),
                );
                intent.insert(
                    "detail".into(),
                    row.get("detail").cloned().unwrap_or(Value::Null),
                );
            }
        }
    }

    let mut ordered: Vec<Map<String, Value>> = order
        .into_iter()
        .filter_map(|id| intents.remove(&id))
        .collect();
    ordered.sort_by_key(py_at_sort_key);

    for i in 0..ordered.len() {
        let is_unknown = ordered[i].get("outcome").and_then(Value::as_str) == Some("UNKNOWN");
        if !is_unknown {
            continue;
        }
        let fp = ordered[i].get("fingerprint").cloned();
        let settled_later = ordered[i + 1..].iter().any(|later| {
            later.get("fingerprint") == fp.as_ref()
                && later.get("outcome").and_then(Value::as_str) == Some("DONE")
        });
        if settled_later {
            ordered[i].insert("outcome".into(), json!("RECONCILED"));
            ordered[i].insert("detail".into(), json!("a later identical call completed"));
        }
    }

    ordered.into_iter().map(Value::Object).collect()
}

/// Evaluates `guardrail.decide_pure` over validated guards, models, drift flags, and intent journal.
#[allow(clippy::too_many_arguments)]
pub fn decide_pure(
    tool: &str,
    arguments: &Value,
    guards_val: &Value,
    models_val: &Value,
    drift_enabled: bool,
    drifted_tasks: &HashSet<String>,
    intent_rows: Option<&[Value]>,
    since: Option<&str>,
    call_id: Option<&str>,
) -> Result<Value, String> {
    let guards_all = validate_guards(guards_val)?;
    let models = models_val
        .as_object()
        .ok_or("models must be a skill->model object")?;

    let matched: Vec<&Map<String, Value>> = guards_all
        .iter()
        .filter_map(Value::as_object)
        .filter(|g| {
            g.get("tool")
                .and_then(Value::as_str)
                .is_some_and(|pat| glob_match_star(pat, tool))
        })
        .collect();

    if matched.is_empty() {
        return Ok(json!({
            "decision": "none",
            "tool": tool,
            "guarded": false
        }));
    }

    let mut failed: Vec<String> = Vec::new();
    let mut review: Vec<String> = Vec::new();
    let mut checked: Vec<Value> = Vec::new();

    for guard in matched {
        let skill = guard["skill"].as_str().unwrap_or("");
        let task = guard["task"].as_str().unwrap_or("");
        let label = format!("{skill}:{task}");

        let Some(model_val) = models.get(skill) else {
            review.push(format!(
                "{label}: the skill {skill} is not among the guard's skills"
            ));
            continue;
        };
        let model_obj = model_val.as_object().ok_or("model must be an object")?;
        let Some(schema) = model_obj
            .get("inputs")
            .and_then(Value::as_object)
            .and_then(|inp| inp.get(task))
            .and_then(Value::as_object)
        else {
            review.push(format!("{label}: the skill has no task {task}"));
            continue;
        };

        let guard_fields = guard["fields"].as_object().ok_or("invalid guard fields")?;
        let mut values = Map::new();
        let mut problems: Vec<String> = Vec::new();

        // `serde_json::Map` iterates keys in sorted BTreeMap order, matching `sorted(schema.items())`.
        for (field, kind_val) in schema {
            let expected_kind = kind_val.as_str().unwrap_or("");
            let Some(source) = guard_fields.get(field) else {
                problems.push(format!("{field} is not mapped to an argument"));
                continue;
            };
            let (found_val, src_label): (Option<&Value>, &str) = if let Some(src_obj) = source.as_object() {
                (src_obj.get("value"), "constant")
            } else if let Some(path_str) = source.as_str() {
                (argument_at_path(arguments, path_str), path_str)
            } else {
                (None, "constant")
            };

            match found_val {
                None => problems.push(format!("{field} ({src_label}) is not in the call")),
                Some(v) => match parse_scalar(v) {
                    Ok(sc) if sc.kind_name() == expected_kind => {
                        values.insert(field.clone(), v.clone());
                    }
                    _ => problems.push(format!("{field} ({src_label}) is not {expected_kind}")),
                },
            }
        }

        if !problems.is_empty() {
            review.push(format!("{label}: {}", problems.join("; ")));
            continue;
        }

        let eval_res = evaluate_policy(model_val, task, &Value::Object(values.clone()))?;
        let mut statements: HashMap<String, String> = HashMap::new();
        if let Some(rules) = model_obj.get("rules").and_then(Value::as_array) {
            for r in rules {
                if let (Some(id), Some(stmt)) = (
                    r.get("id").and_then(Value::as_str),
                    r.get("statement").and_then(Value::as_str),
                ) {
                    statements.insert(id.to_owned(), stmt.trim_end_matches(['.', ' ']).to_owned());
                }
            }
        }
        let mut blocker_stmts: HashMap<String, String> = HashMap::new();
        for section in ["unknowns", "conflicts"] {
            if let Some(items) = model_obj.get(section).and_then(Value::as_array) {
                for x in items {
                    if let (Some(id), Some(stmt)) = (
                        x.get("id").and_then(Value::as_str),
                        x.get("statement").and_then(Value::as_str),
                    ) {
                        blocker_stmts.insert(
                            id.to_owned(),
                            stmt.trim_end_matches(['.', ' ']).to_owned(),
                        );
                    }
                }
            }
        }
        for (k, v) in &statements {
            blocker_stmts.insert(k.clone(), v.clone());
        }

        let field_names: Vec<String> = values.keys().cloned().collect();
        checked.push(json!({
            "skill": skill,
            "task": task,
            "status": eval_res["status"],
            "passed": eval_res["passed"],
            "failed": eval_res["failed"],
            "blockers": eval_res["blockers"],
            "fields": field_names,
        }));

        if let Some(f_arr) = eval_res["failed"].as_array() {
            for r_val in f_arr {
                if let Some(r_id) = r_val.as_str() {
                    let stmt = statements.get(r_id).map(String::as_str).unwrap_or("");
                    failed.push(format!("{label} rule {r_id}: {stmt}"));
                }
            }
        }
        if let Some(b_arr) = eval_res["blockers"].as_array() {
            for b_val in b_arr {
                if let Some(b_id) = b_val.as_str() {
                    let stmt = blocker_stmts.get(b_id).map(String::as_str).unwrap_or("");
                    review.push(format!("{label} needs a person for {b_id}: {stmt}"));
                }
            }
        }
        if drift_enabled && drifted_tasks.contains(&label) {
            review.push(format!(
                "{label}: the code its rules were read from changed since the skill was built \
                 (source drift), so the rules may be out of date"
            ));
        }
    }

    // Core safety invariant: never emits "allow" — only "deny" | "ask" | "none".
    let mut answer = if !failed.is_empty() {
        let joined: Vec<&str> = failed.iter().take(6).map(String::as_str).collect();
        json!({
            "decision": "deny",
            "tool": tool,
            "guarded": true,
            "checked": checked,
            "reason": format!(
                "Blocked by the business rules: {}. If the rule is wrong, change the skill; a person can still do this by hand.",
                joined.join(" | ")
            )
        })
    } else if !review.is_empty() {
        let joined: Vec<&str> = review.iter().take(6).map(String::as_str).collect();
        json!({
            "decision": "ask",
            "tool": tool,
            "guarded": true,
            "checked": checked,
            "reason": format!("A person should decide: {}", joined.join(" | "))
        })
    } else {
        json!({
            "decision": "none",
            "tool": tool,
            "guarded": true,
            "checked": checked,
            "note": "the modeled checks passed; that is not an approval, so the normal permission flow applies"
        })
    };

    if let (Some(rows), Some(since_ts)) = (intent_rows, since) {
        let is_guarded = answer.get("guarded") == Some(&Value::Bool(true));
        let is_not_deny = answer.get("decision").and_then(Value::as_str) != Some("deny");
        if is_guarded && is_not_deny {
            let mark = fingerprint(tool, arguments);
            let resolved = outcomes_from_rows(rows);
            let earlier: Vec<&Map<String, Value>> = resolved
                .iter()
                .filter_map(Value::as_object)
                .filter(|r| {
                    r.get("fingerprint").and_then(Value::as_str) == Some(mark.as_str())
                        && r.get("outcome").and_then(Value::as_str) == Some("UNKNOWN")
                        && r.get("at").and_then(Value::as_str).unwrap_or("") >= since_ts
                        && r.get("id").and_then(Value::as_str) != call_id
                })
                .collect();

            if let Some(last) = earlier.last() {
                let ids: Vec<String> = earlier
                    .iter()
                    .filter_map(|r| r.get("id").and_then(Value::as_str).map(str::to_owned))
                    .collect();
                let at_str = last.get("at").and_then(Value::as_str).unwrap_or("");
                let detail_str = last
                    .get("detail")
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                    .unwrap_or("no result was recorded");
                let existing_reason = answer
                    .get("reason")
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                    .map(|s| format!(" {s}"))
                    .unwrap_or_default();
                let combined_reason = format!(
                    "An identical call at {at_str} has no known outcome ({detail_str}): it may already \
                     have taken effect. Check the live state before running it again; guardrail.py reconcile \
                     records that someone did.{existing_reason}"
                );
                if let Some(obj) = answer.as_object_mut() {
                    obj.insert("decision".into(), json!("ask"));
                    obj.insert("unknown_outcome".into(), json!(ids));
                    obj.insert("reason".into(), json!(combined_reason));
                }
            }
        }
    }

    Ok(answer)
}

/// `ontologyex-view guardrail`: pure JSON request on stdin, non-authorizing decision on stdout.
pub fn run(input: &Value) -> Result<Value, String> {
    if input.get("execution_authorized") != Some(&json!(false)) {
        return Err("the input must not authorize execution".into());
    }
    let obj = input.as_object().ok_or("guardrail input must be an object")?;
    let tool = obj
        .get("tool")
        .and_then(Value::as_str)
        .ok_or("guardrail requires tool name")?;
    let arguments = obj.get("arguments").unwrap_or(&Value::Null);
    let guards = obj
        .get("guards")
        .ok_or("guardrail requires guards list")?;
    let default_models = Value::Object(Map::new());
    let models = obj.get("models").unwrap_or(&default_models);
    let drift_enabled = match obj.get("drift") {
        None => true,
        Some(Value::Bool(b)) => *b,
        _ => return Err("guardrails.json: drift is true or false".into()),
    };
    let mut drifted_tasks = HashSet::new();
    if let Some(arr_val) = obj.get("drifted_tasks") {
        let arr = arr_val
            .as_array()
            .ok_or("drifted_tasks must be a list of skill:task strings")?;
        for item in arr {
            let s = item
                .as_str()
                .ok_or("drifted_tasks entries must be strings")?;
            drifted_tasks.insert(s.to_owned());
        }
    }
    let intent_rows = match obj.get("intent_journal") {
        None | Some(Value::Null) => None,
        Some(Value::Array(arr)) => Some(arr.as_slice()),
        _ => return Err("intent_journal must be a list".into()),
    };
    let since = match obj.get("since") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) => Some(s.as_str()),
        _ => return Err("since must be an ISO timestamp string".into()),
    };
    let call_id = match obj.get("call_id") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) => Some(s.as_str()),
        _ => return Err("call_id must be a string".into()),
    };

    let mut answer = decide_pure(
        tool,
        arguments,
        guards,
        models,
        drift_enabled,
        &drifted_tasks,
        intent_rows,
        since,
        call_id,
    )?;
    let resolved_outcomes = intent_rows.map(outcomes_from_rows);
    let out_obj = answer.as_object_mut().ok_or("unreachable")?;
    out_obj.insert("kind".into(), json!("GUARDRAIL_DECISION"));
    out_obj.insert("execution_authorized".into(), json!(false));
    if let Some(out) = resolved_outcomes {
        out_obj.insert("outcomes".into(), Value::Array(out));
    }
    Ok(answer)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_model() -> Value {
        json!({
            "inputs": {
                "IssueRefund": {
                    "amount_minor": "integer",
                    "captured_minor": "integer",
                    "refunded_minor": "integer",
                    "payment_status": "string",
                    "requester_authorized": "boolean"
                }
            },
            "rules": [
                {
                    "id": "remaining-balance",
                    "task": "IssueRefund",
                    "statement": "amount_minor must not exceed captured_minor minus refunded_minor.",
                    "status": "observed",
                    "evidence": ["ev1"],
                    "check": {
                        "left": "amount_minor",
                        "op": "lte",
                        "right": {"subtract": ["captured_minor", "refunded_minor"]}
                    }
                },
                {
                    "id": "authorization-required",
                    "task": "IssueRefund",
                    "statement": "requester_authorized must equal true.",
                    "status": "observed",
                    "evidence": ["ev1"],
                    "check": {
                        "left": "requester_authorized",
                        "op": "eq",
                        "right": {"value": true}
                    }
                }
            ],
            "unknowns": [],
            "conflicts": []
        })
    }

    fn sample_guards() -> Value {
        json!([{
            "tool": "mcp__payments__issue_refund",
            "skill": "payments-domain",
            "task": "IssueRefund",
            "fields": {
                "amount_minor": "amount",
                "captured_minor": "payment.captured",
                "refunded_minor": "payment.refunded",
                "payment_status": "payment.status",
                "requester_authorized": "approved"
            }
        }])
    }

    #[test]
    fn passing_checks_return_none_never_allow() {
        let req = json!({
            "execution_authorized": false,
            "tool": "mcp__payments__issue_refund",
            "arguments": {
                "amount": 500,
                "payment": {"captured": 1000, "refunded": 200, "status": "captured"},
                "approved": true
            },
            "guards": sample_guards(),
            "models": {"payments-domain": sample_model()}
        });
        let res = run(&req).expect("valid evaluation");
        assert_eq!(res["decision"], "none");
        assert_eq!(res["execution_authorized"], false);
        assert_ne!(res["decision"], "allow");
    }

    #[test]
    fn broken_rule_denies_even_when_prior_unknown_exists() {
        let args = json!({
            "amount": 900,
            "payment": {"captured": 1000, "refunded": 200, "status": "captured"},
            "approved": true
        });
        let fp = fingerprint("mcp__payments__issue_refund", &args);
        let req = json!({
            "execution_authorized": false,
            "tool": "mcp__payments__issue_refund",
            "arguments": args,
            "since": "2026-12-15T00:00:00Z",
            "call_id": "call_2",
            "guards": sample_guards(),
            "models": {"payments-domain": sample_model()},
            "intent_journal": [
                {"event": "intent", "id": "call_1", "at": "2026-12-16T00:00:00Z", "tool": "mcp__payments__issue_refund", "fingerprint": fp}
            ]
        });
        let res = run(&req).expect("valid evaluation");
        assert_eq!(res["decision"], "deny");
    }

    #[test]
    fn unknown_prior_outcome_holds_retry_until_reconciled_or_later_done() {
        let args = json!({
            "amount": 500,
            "payment": {"captured": 1000, "refunded": 200, "status": "captured"},
            "approved": true
        });
        let fp = fingerprint("mcp__payments__issue_refund", &args);
        let held_req = json!({
            "execution_authorized": false,
            "tool": "mcp__payments__issue_refund",
            "arguments": args,
            "since": "2026-12-15T00:00:00Z",
            "call_id": "call_2",
            "guards": sample_guards(),
            "models": {"payments-domain": sample_model()},
            "intent_journal": [
                {"event": "intent", "id": "call_1", "at": "2026-12-16T00:00:00Z", "tool": "mcp__payments__issue_refund", "fingerprint": fp},
                {"event": "failed", "id": "call_1", "at": "2026-12-16T00:00:05Z", "uncertain": true, "detail": "timed out"}
            ]
        });
        let held = run(&held_req).expect("held evaluation");
        assert_eq!(held["decision"], "ask");
        assert_eq!(held["unknown_outcome"], json!(["call_1"]));

        let settled_req = json!({
            "execution_authorized": false,
            "tool": "mcp__payments__issue_refund",
            "arguments": args,
            "since": "2026-12-15T00:00:00Z",
            "call_id": "call_3",
            "guards": sample_guards(),
            "models": {"payments-domain": sample_model()},
            "intent_journal": [
                {"event": "intent", "id": "call_1", "at": "2026-12-16T00:00:00Z", "tool": "mcp__payments__issue_refund", "fingerprint": fp},
                {"event": "intent", "id": "call_2", "at": "2026-12-16T00:01:00Z", "tool": "mcp__payments__issue_refund", "fingerprint": fp},
                {"event": "done", "id": "call_2", "at": "2026-12-16T00:01:02Z"}
            ]
        });
        let settled = run(&settled_req).expect("settled evaluation");
        assert_eq!(settled["decision"], "none");
        assert_eq!(settled["outcomes"][0]["outcome"], "RECONCILED");
        assert_eq!(settled["outcomes"][1]["outcome"], "DONE");
    }
}
