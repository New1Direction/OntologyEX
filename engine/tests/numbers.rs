//! Every number must leave `ontologyex-view` as Python's `json` would write it: decimals keep
//! their last digit and whole numbers may be larger than 64 bits. Decision versions and call
//! fingerprints are hashes of those digits, so one wrong digit refuses a valid decision or lets
//! the guardrail miss a repeated call. The expected hashes come from `decisions.version` and
//! `guardrail.fingerprint` in Python.
use serde_json::Value;
use std::io::Write;
use std::process::{Command, Stdio};

/// (number, the version of {"list": "confirmed", "row": {"weight": number}}).
const VERSIONS: [(&str, &str); 4] = [
    ("0.9424502837770503", "7859abf1628ef85a1ecae16b"),
    ("18446744073709551616", "1c6e3767485b7f6f0518c3c7"),
    ("1180591620717411303425", "fcc41c7e1f75f16bc507936d"),
    ("-0.0", "88fa9a088023579b9613e43d"),
];

/// (amount, the fingerprint of an approved refund call with that amount).
const FINGERPRINTS: [(&str, &str); 4] = [
    ("0.9424502837770503", "bc0c382bd77f10331dedefb0e898c72e"),
    ("18446744073709551616", "d8267836ba21333770d33d0f536f18a2"),
    ("-1180591620717411303424", "9573d20d02ecd600cc70bdfaaeb9dc21"),
    ("123.45", "92dd5861c72005f20036d38ac45ddff8"),
];

/// What the program printed for `input`, or its reason for refusing.
fn view(args: &[&str], input: &str) -> Result<String, String> {
    let mut child = Command::new(env!("CARGO_BIN_EXE_ontologyex-view")).args(args)
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().unwrap();
    child.stdin.take().unwrap().write_all(input.as_bytes()).unwrap();
    let out = child.wait_with_output().unwrap();
    let text = |bytes: Vec<u8>| String::from_utf8(bytes).unwrap();
    if out.status.success() { Ok(text(out.stdout)) } else { Err(text(out.stderr)) }
}

fn answer(args: &[&str], input: &str) -> Value {
    serde_json::from_str(&view(args, input).unwrap()).unwrap()
}

fn undo(number: &str, version: &str) -> String {
    format!(r#"{{"execution_authorized": false,
        "entries": [{{"id": "a", "list": "confirmed", "row": {{"weight": {number}}}}}],
        "ops": [{{"id": "a", "expect": "{version}", "set": null}}]}}"#)
}

fn refund_after_a_timeout(amount: &str, fingerprint: &str) -> String {
    format!(r#"{{"execution_authorized": false, "tool": "mcp__payments__issue_refund",
        "arguments": {{"amount": {amount}, "approved": true}}, "drift": false, "drifted_tasks": [],
        "guards": [{{"tool": "mcp__payments__*", "skill": "pay", "task": "Refund", "fields": {{"approved": "approved"}}}}],
        "models": {{"pay": {{"name": "pay", "inputs": {{"Refund": {{"approved": "boolean"}}}}, "unknowns": [], "conflicts": [],
          "rules": [{{"id": "approved", "task": "Refund", "statement": "A person approved it.", "status": "observed",
                     "evidence": ["ev1"], "check": {{"left": "approved", "op": "eq", "right": {{"value": true}}}}}}]}}}},
        "since": "2026-12-15T00:00:00Z", "call_id": "call_2", "intent_journal": [
          {{"event": "intent", "id": "call_1", "at": "2026-12-16T00:00:00Z",
            "tool": "mcp__payments__issue_refund", "fingerprint": "{fingerprint}"}},
          {{"event": "failed", "id": "call_1", "at": "2026-12-16T00:00:05Z", "uncertain": true, "detail": "timed out"}}]}}"#)
}

#[test]
fn a_decision_on_a_row_with_any_number_is_not_refused_as_stale() {
    for (number, version) in VERSIONS {
        let out = answer(&["decide"], &undo(number, version));
        assert!(out.get("refused").is_none(), "{number}: {out}");
    }
}

#[test]
fn an_untouched_row_keeps_every_digit() {
    for (number, _) in VERSIONS {
        let input = undo(number, "").replace(r#""id": "a", "expect": "", "set": null"#, r#""id": "b", "expect": null, "set": null"#);
        let out = view(&["decide"], &input).unwrap();
        assert!(out.contains(&format!(r#"{{"weight":{number}}}"#)), "{number}: {out}");
    }
}

#[test]
fn a_repeat_of_a_call_with_an_unknown_outcome_is_held_for_any_amount() {
    for (amount, fingerprint) in FINGERPRINTS {
        let out = answer(&["guardrail"], &refund_after_a_timeout(amount, fingerprint));
        assert_eq!(out["decision"], "ask", "{amount}: {out}");
        assert_eq!(out["unknown_outcome"], serde_json::json!(["call_1"]), "{amount}");
    }
}

#[test]
fn numbers_python_would_read_as_infinite_are_refused() {
    for number in ["1e400", "-1e400"] {
        assert!(view(&["decide"], &undo(number, "")).is_err(), "{number}");
    }
}
