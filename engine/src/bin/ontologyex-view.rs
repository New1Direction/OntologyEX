//! Offline Rust read-only graph view protocol, bounded JSON on stdin.
//! Supports both one-shot invocations (`ontologyex-view COMMAND [ARGS]`) and a
//! persistent bounded stdio worker (`ontologyex-view serve`) that caches the most
//! recent content-addressed graph bundle in memory across queries.
//! No listener, connector, file access, execution, credentials or tenant auth.
use ontologyex_core::{business, context, decide, guardrail, incident, view};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::env;
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};

const MAX_INPUT_BYTES: u64 = 16 * 1024 * 1024;
const MAX_HEADER_BYTES: usize = 64 * 1024;

fn decimal(input: &str) -> Result<usize, String> {
    if input.is_empty()
        || (input.len() > 1 && input.starts_with('0'))
        || !input.bytes().all(|c| c.is_ascii_digit())
    {
        return Err("invalid decimal argument".into());
    }
    input
        .parse::<usize>()
        .map_err(|_| "invalid numerical argument".into())
}

fn dispatch(full: &Value, cmd: &str, cmd_args: &[String]) -> Result<Value, String> {
    match (cmd, cmd_args.len()) {
        ("summary", 0) => view::summary(full),
        ("page", 3) => view::page(full, &cmd_args[0], &cmd_args[1], decimal(&cmd_args[2])?),
        ("neighborhood", 2) => view::neighborhood(full, &cmd_args[0], decimal(&cmd_args[1])?),
        ("node", 1) => view::node_detail(full, &cmd_args[0]),
        ("incident", 1) => {
            let graph = full.get("full").ok_or("incident requires full graph")?;
            let rows = full
                .get("rows")
                .and_then(Value::as_array)
                .ok_or("incident requires observation rows")?;
            incident::project(graph, rows, &cmd_args[0])
        }
        ("suggest-links", 0) => business::suggest_from(full),
        ("conformance", 0) => Ok(business::conformance_table()),
        // Entity context over a control-room bundle (state, business picture, decision history).
        ("context", 1) => context::context(full, &cmd_args[0]),
        ("contexts", 1..=256) => context::contexts(full, cmd_args),
        ("explain", 2) => context::explain(full, &cmd_args[0], &cmd_args[1]),
        ("search", 1) => context::search(full, &cmd_args[0]),
        ("change-impact", 0) => context::change_impact(full),
        // One batch of decisions, compare-and-set, all or nothing (decisions.commit in Python).
        ("decide", 0) => decide::run(full),
        // Runtime PreToolUse business-rule guardrail & intent-outcome reconciliation kernel.
        ("guardrail", 0) => guardrail::run(full),
        _ => Err("unsupported view command or argument count".into()),
    }
}

fn hex_sha256(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    let mut out = String::with_capacity(64);
    for b in digest {
        use std::fmt::Write as _;
        let _ = write!(&mut out, "{b:02x}");
    }
    out
}

fn read_bounded_line(reader: &mut impl BufRead, max_bytes: usize) -> Result<Option<Vec<u8>>, String> {
    let mut buf = Vec::new();
    loop {
        let available = reader.fill_buf().map_err(|_| "cannot read worker header")?;
        if available.is_empty() {
            return if buf.is_empty() {
                Ok(None)
            } else {
                Err("truncated worker header".into())
            };
        }
        if let Some(pos) = available.iter().position(|&b| b == b'\n') {
            if buf.len() + pos > max_bytes {
                return Err("worker header exceeds byte limit".into());
            }
            buf.extend_from_slice(&available[..pos]);
            reader.consume(pos + 1);
            return Ok(Some(buf));
        }
        if buf.len() + available.len() > max_bytes {
            return Err("worker header exceeds byte limit".into());
        }
        let n = available.len();
        buf.extend_from_slice(available);
        reader.consume(n);
    }
}

fn serve() -> Result<(), String> {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut reader = BufReader::with_capacity(131_072, stdin.lock());
    let mut writer = BufWriter::with_capacity(131_072, stdout.lock());

    writeln!(
        writer,
        "{{\"kind\":\"ONTOLOGYEX_VIEW_READY\",\"execution_authorized\":false}}"
    )
    .and_then(|_| writer.flush())
    .map_err(|_| "cannot write ready banner")?;

    let mut cached: Option<(String, Value, Option<context::PreparedContext>)> = None;

    while let Some(line) = read_bounded_line(&mut reader, MAX_HEADER_BYTES)? {
        if line.is_empty() {
            continue;
        }
        let header: Value =
            serde_json::from_slice(&line).map_err(|_| "invalid worker request header")?;
        let cmd = header
            .get("command")
            .and_then(Value::as_str)
            .ok_or("missing worker command")?;
        let args_val = header
            .get("args")
            .and_then(Value::as_array)
            .ok_or("missing worker args")?;
        let mut cmd_args = Vec::with_capacity(args_val.len());
        for item in args_val {
            let s = item.as_str().ok_or("non-string worker argument")?;
            cmd_args.push(s.to_owned());
        }
        let sha = header
            .get("sha256")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_owned();
        let payload_bytes = header
            .get("payload_bytes")
            .and_then(Value::as_u64)
            .ok_or("missing worker payload_bytes")?;
        if payload_bytes > MAX_INPUT_BYTES {
            return Err("graph state exceeds byte limit".into());
        }

        if payload_bytes > 0 {
            let mut payload = vec![0u8; payload_bytes as usize];
            reader
                .read_exact(&mut payload)
                .map_err(|_| "truncated worker payload")?;
            let mut nl = [0u8; 1];
            reader
                .read_exact(&mut nl)
                .map_err(|_| "missing payload newline")?;
            if nl[0] != b'\n' {
                return Err("malformed worker frame delimiter".into());
            }
            if !sha.is_empty() && hex_sha256(&payload) != sha {
                let resp = json!({"ok": false, "error": "payload sha256 mismatch"});
                writeln!(writer, "{resp}")
                    .and_then(|_| writer.flush())
                    .map_err(|_| "cannot write worker error")?;
                continue;
            }
            match serde_json::from_slice::<Value>(&payload) {
                Ok(parsed) => {
                    let key = if sha.is_empty() {
                        hex_sha256(&payload)
                    } else {
                        sha
                    };
                    cached = Some((key, parsed, None));
                }
                Err(_) => {
                    let resp = json!({"ok": false, "error": "invalid source graph JSON"});
                    writeln!(writer, "{resp}")
                        .and_then(|_| writer.flush())
                        .map_err(|_| "cannot write worker error")?;
                    continue;
                }
            }
        } else {
            let hit = cached
                .as_ref()
                .is_some_and(|(cached_sha, _, _)| !sha.is_empty() && cached_sha == &sha);
            if !hit {
                let resp = json!({"ok": false, "cache_miss": true});
                writeln!(writer, "{resp}")
                    .and_then(|_| writer.flush())
                    .map_err(|_| "cannot write cache miss")?;
                continue;
            }
        }

        let (_, ref full, ref mut prep_ctx) = cached.as_mut().ok_or("missing cached graph")?;
        let outcome = match (cmd, cmd_args.len()) {
            ("context", 1) => {
                if prep_ctx.is_none() {
                    match context::PreparedContext::build(full) {
                        Ok(built) => *prep_ctx = Some(built),
                        Err(reason) => {
                            let resp = json!({"ok": false, "error": reason});
                            writeln!(writer, "{resp}")
                                .and_then(|_| writer.flush())
                                .map_err(|_| "cannot write worker response")?;
                            continue;
                        }
                    }
                }
                prep_ctx.as_ref().unwrap().context(full, &cmd_args[0])
            }
            ("contexts", 1..=256) => {
                if prep_ctx.is_none() {
                    match context::PreparedContext::build(full) {
                        Ok(built) => *prep_ctx = Some(built),
                        Err(reason) => {
                            let resp = json!({"ok": false, "error": reason});
                            writeln!(writer, "{resp}")
                                .and_then(|_| writer.flush())
                                .map_err(|_| "cannot write worker response")?;
                            continue;
                        }
                    }
                }
                prep_ctx.as_ref().unwrap().contexts(full, &cmd_args)
            }
            _ => dispatch(full, cmd, &cmd_args),
        };
        let resp = match outcome {
            Ok(result) => json!({"ok": true, "result": result}),
            Err(reason) => json!({"ok": false, "error": reason}),
        };
        let encoded = serde_json::to_string(&resp).map_err(|_| "cannot serialize view")?;
        writeln!(writer, "{encoded}")
            .and_then(|_| writer.flush())
            .map_err(|_| "cannot write worker response")?;
    }
    Ok(())
}

fn run() -> Result<(), String> {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        return Err("usage: ontologyex-view COMMAND [ARGS]".into());
    }
    if args.len() == 2 && args[1] == "serve" {
        return serve();
    }
    let mut input = Vec::new();
    io::stdin()
        .lock()
        .take(MAX_INPUT_BYTES + 1)
        .read_to_end(&mut input)
        .map_err(|_| "cannot read input")?;
    if input.len() as u64 > MAX_INPUT_BYTES {
        return Err("graph state exceeds byte limit".into());
    }
    let full: Value = serde_json::from_slice(&input).map_err(|_| "invalid source graph JSON")?;
    let output = dispatch(&full, &args[1], &args[2..])?;
    println!(
        "{}",
        serde_json::to_string(&output).map_err(|_| "cannot serialize view")?
    );
    Ok(())
}

fn main() {
    if let Err(reason) = run() {
        eprintln!("ontologyex-view rejected request: {reason}");
        std::process::exit(2);
    }
}
