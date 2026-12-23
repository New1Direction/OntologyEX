//! JSON helpers that reproduce Python's `json` module byte for byte, so the
//! Rust tools write the same files as the Python reference implementation.
//!
//! - `py_float` is Python's `repr(float)` (shortest round-trip digits, `1e-05`,
//!   `1e+16`, `100.0`).
//! - `py_round` is Python's `round(x, n)` (correctly rounded, ties to even).
//! - `dumps` is `json.dumps(value, sort_keys=True, ...)` with either compact
//!   separators or `indent=2`, and either `ensure_ascii` setting.
//! - `parse` reads JSON as `json.loads` does: whole numbers of any size stay exact and
//!   decimals become the nearest float. It refuses numbers too large for a float.
//! - `parse_strict` also rejects duplicate object keys, like the Python readers'
//!   `object_pairs_hook=no_duplicates`.

use serde::de::{self, Deserialize, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{Map, Number, Value};
use std::fmt;

/// Python `repr(x)` for a finite or non-finite float, as `json.dumps` writes it.
pub fn py_float(x: f64) -> String {
    if x.is_nan() {
        return "NaN".into();
    }
    if x.is_infinite() {
        return if x > 0.0 { "Infinity".into() } else { "-Infinity".into() };
    }
    if x == 0.0 {
        return if x.is_sign_negative() { "-0.0".into() } else { "0.0".into() };
    }
    // Rust's `{:e}` prints the shortest digits that round-trip, like Python's repr.
    let sci = format!("{:e}", x);
    let (mantissa, exponent) = sci.split_once('e').expect("exponent form");
    let exponent: i32 = exponent.parse().expect("integer exponent");
    let negative = mantissa.starts_with('-');
    let digits: String = mantissa.chars().filter(|c| c.is_ascii_digit()).collect();
    let sign = if negative { "-" } else { "" };
    if (-4..16).contains(&exponent) {
        let n = digits.len() as i32;
        let body = if exponent >= n - 1 {
            format!("{}{}.0", digits, "0".repeat((exponent - (n - 1)) as usize))
        } else if exponent >= 0 {
            let cut = (exponent + 1) as usize;
            format!("{}.{}", &digits[..cut], &digits[cut..])
        } else {
            format!("0.{}{}", "0".repeat((-exponent - 1) as usize), digits)
        };
        format!("{sign}{body}")
    } else {
        let head = &digits[..1];
        let tail = &digits[1..];
        let mantissa = if tail.is_empty() { head.to_string() } else { format!("{head}.{tail}") };
        let esign = if exponent < 0 { '-' } else { '+' };
        format!("{sign}{mantissa}e{esign}{:02}", exponent.abs())
    }
}

/// Python `round(x, places)` for finite floats.
pub fn py_round(x: f64, places: usize) -> f64 {
    if !x.is_finite() {
        return x;
    }
    // Formatting with a precision rounds the exact binary value, ties to even,
    // which is what Python's correctly rounded `round` does.
    format!("{:.*}", places, x).parse().unwrap_or(x)
}

fn escape(out: &mut String, text: &str, ensure_ascii: bool) {
    out.push('"');
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c if ensure_ascii && !(' '..='~').contains(&c) => {
                let mut units = [0u16; 2];
                for unit in c.encode_utf16(&mut units) {
                    out.push_str(&format!("\\u{:04x}", unit));
                }
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

fn number(n: &Number) -> String {
    if n.is_f64() {
        py_float(n.as_f64().unwrap_or(f64::NAN))
    } else {
        n.to_string()
    }
}

/// `json.dumps(value, sort_keys=True)`; `indent` is `None` for compact
/// `separators=(",", ":")`, or `Some(2)` for `indent=2`.
pub fn dumps(value: &Value, indent: Option<usize>, ensure_ascii: bool) -> String {
    let mut out = String::new();
    write(&mut out, value, indent, 0, ensure_ascii);
    out
}

fn write(out: &mut String, value: &Value, indent: Option<usize>, level: usize, ensure_ascii: bool) {
    let newline = |out: &mut String, level: usize| {
        if let Some(width) = indent {
            out.push('\n');
            out.push_str(&" ".repeat(width * level));
        }
    };
    match value {
        Value::Null => out.push_str("null"),
        Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Value::Number(n) => out.push_str(&number(n)),
        Value::String(s) => escape(out, s, ensure_ascii),
        Value::Array(items) => {
            if items.is_empty() {
                out.push_str("[]");
                return;
            }
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                newline(out, level + 1);
                write(out, item, indent, level + 1, ensure_ascii);
            }
            newline(out, level);
            out.push(']');
        }
        Value::Object(map) => {
            if map.is_empty() {
                out.push_str("{}");
                return;
            }
            out.push('{');
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            for (i, key) in keys.into_iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                newline(out, level + 1);
                escape(out, key, ensure_ascii);
                out.push_str(if indent.is_some() { ": " } else { ":" });
                write(out, &map[key], indent, level + 1, ensure_ascii);
            }
            newline(out, level);
            out.push('}');
        }
    }
}

/// Python refuses to read a whole number with more digits than this (`sys.get_int_max_str_digits`).
const MAX_INT_DIGITS: usize = 4300;

/// A number from its JSON text: a whole number as it is, a decimal as the nearest float.
fn number_from_text(text: &str) -> Result<Number, String> {
    if text.contains(['.', 'e', 'E']) {
        let x: f64 = text.parse().map_err(|_| "invalid number")?;
        return Number::from_f64(x).ok_or_else(|| "number out of range".into());
    }
    if let Ok(small) = text.parse::<i64>() {
        return Ok(small.into());
    }
    if text.trim_start_matches('-').len() > MAX_INT_DIGITS {
        return Err("whole number has too many digits".into());
    }
    text.parse().map_err(|_| "invalid number".into())
}

/// One JSON value being read. serde_json hands a number it cannot hold over as a map with a single
/// owned string, its digits. It never gives an owned string for a string in the document, so an
/// object in the document cannot be taken for a number.
struct Read<const UNIQUE_KEYS: bool> {
    value: Value,
    is_number_text: bool,
}

impl<const UNIQUE_KEYS: bool> From<Value> for Read<UNIQUE_KEYS> {
    fn from(value: Value) -> Self {
        Read { value, is_number_text: false }
    }
}

struct ReadVisitor<const UNIQUE_KEYS: bool>;

impl<'de, const UNIQUE_KEYS: bool> Visitor<'de> for ReadVisitor<UNIQUE_KEYS> {
    type Value = Read<UNIQUE_KEYS>;
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("a JSON value")
    }
    fn visit_bool<E>(self, v: bool) -> Result<Self::Value, E> { Ok(Value::Bool(v).into()) }
    fn visit_i64<E>(self, v: i64) -> Result<Self::Value, E> { Ok(Value::from(v).into()) }
    fn visit_u64<E>(self, v: u64) -> Result<Self::Value, E> { Ok(Value::from(v).into()) }
    fn visit_f64<E: de::Error>(self, v: f64) -> Result<Self::Value, E> {
        Number::from_f64(v).map(|n| Value::Number(n).into()).ok_or_else(|| E::custom("nonfinite number"))
    }
    fn visit_str<E>(self, v: &str) -> Result<Self::Value, E> { Ok(Value::String(v.to_owned()).into()) }
    fn visit_string<E>(self, v: String) -> Result<Self::Value, E> {
        Ok(Read { value: Value::String(v), is_number_text: true })
    }
    fn visit_unit<E>(self) -> Result<Self::Value, E> { Ok(Value::Null.into()) }
    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Self::Value, A::Error> {
        let mut items = Vec::new();
        while let Some(item) = seq.next_element::<Read<UNIQUE_KEYS>>()? {
            items.push(item.value);
        }
        Ok(Value::Array(items).into())
    }
    fn visit_map<A: MapAccess<'de>>(self, mut access: A) -> Result<Self::Value, A::Error> {
        let mut map = Map::new();
        while let Some(key) = access.next_key::<String>()? {
            if UNIQUE_KEYS && map.contains_key(&key) {
                return Err(de::Error::custom("duplicate JSON key"));
            }
            match access.next_value::<Read<UNIQUE_KEYS>>()? {
                Read { value: Value::String(text), is_number_text: true } => {
                    return number_from_text(&text).map(|n| Value::Number(n).into()).map_err(de::Error::custom);
                }
                Read { value, .. } => map.insert(key, value),
            };
        }
        Ok(Value::Object(map).into())
    }
}

impl<'de, const UNIQUE_KEYS: bool> Deserialize<'de> for Read<UNIQUE_KEYS> {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        d.deserialize_any(ReadVisitor)
    }
}

/// Parse UTF-8 JSON, refusing non-finite numbers; the last of a repeated key wins, as in Python.
pub fn parse(raw: &[u8]) -> Result<Value, String> {
    serde_json::from_slice::<Read<false>>(raw).map(|r| r.value).map_err(|e| e.to_string())
}

/// Parse UTF-8 JSON, refusing duplicate keys and non-finite numbers.
pub fn parse_strict(raw: &[u8]) -> Result<Value, String> {
    serde_json::from_slice::<Read<true>>(raw).map(|r| r.value).map_err(|e| e.to_string())
}

/// `type(value) is int` in Python, whatever its size.
pub fn is_int(value: &Value) -> bool {
    value.is_number() && !value.is_f64()
}

/// An integer (not a bool) that fits 64 bits.
pub fn as_int(value: &Value) -> Option<i64> {
    match value {
        Value::Number(n) if n.is_i64() || n.is_u64() => n.as_i64(),
        _ => None,
    }
}

/// `type(value) in (int, float)` in Python.
pub fn as_number(value: &Value) -> Option<f64> {
    match value {
        Value::Number(n) => n.as_f64(),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn float_repr_matches_python() {
        let cases = [
            (100.0, "100.0"), (0.1, "0.1"), (1e-5, "1e-05"), (1e16, "1e+16"), (1.5e16, "1.5e+16"),
            (1e15, "1000000000000000.0"), (0.0001, "0.0001"), (123.456, "123.456"),
            (-2.5, "-2.5"), (1e9, "1000000000.0"), (0.30000000000000004, "0.30000000000000004"),
            (5e-324, "5e-324"), (1.7976931348623157e308, "1.7976931348623157e+308"),
        ];
        for (x, want) in cases {
            assert_eq!(py_float(x), want, "{x}");
        }
    }

    #[test]
    fn round_ties_to_even_on_exact_values() {
        assert_eq!(py_round(0.0625, 3), 0.062);
        assert_eq!(py_round(2.675, 2), 2.67); // binary value is below the tie
        assert_eq!(py_round(1.0005, 3), 1.0);
        assert_eq!(py_round(12.3456, 3), 12.346);
    }

    #[test]
    fn dumps_matches_python_layouts() {
        let v = json!({"b": [1, 2.5, {}], "a": "é\n", "c": []});
        assert_eq!(dumps(&v, None, true), "{\"a\":\"\\u00e9\\n\",\"b\":[1,2.5,{}],\"c\":[]}");
        assert_eq!(dumps(&v, None, false), "{\"a\":\"é\\n\",\"b\":[1,2.5,{}],\"c\":[]}");
        assert_eq!(dumps(&json!({"x": [1]}), Some(2), true), "{\n  \"x\": [\n    1\n  ]\n}");
    }

    #[test]
    fn numbers_are_read_and_written_as_python_does() {
        // (JSON text, what json.dumps(json.loads(text)) gives)
        let cases = [
            ("0.9424502837770503", "0.9424502837770503"), ("18446744073709551616", "18446744073709551616"),
            ("-9223372036854775809", "-9223372036854775809"), ("9223372036854775808", "9223372036854775808"),
            ("-0", "0"), ("-0.0", "-0.0"), ("1.50", "1.5"), ("1E2", "100.0"), ("1e-400", "0.0"), ("1e22", "1e+22"),
        ];
        for (text, want) in cases {
            for value in [parse(text.as_bytes()), parse_strict(text.as_bytes())] {
                assert_eq!(dumps(&value.unwrap(), None, true), want, "{text}");
            }
        }
        assert_eq!(parse(b"[1.50, 1e2]"), parse(b"[1.5, 100.0]"));
    }

    #[test]
    fn numbers_python_cannot_hold_are_refused() {
        let digits = |n: usize| "9".repeat(n).into_bytes();
        assert!(parse(&digits(MAX_INT_DIGITS)).is_ok());
        assert!(parse(&digits(MAX_INT_DIGITS + 1)).is_err());
        for text in ["1e400", "-1e400", "NaN", "Infinity", "01", "1."] {
            assert!(parse(text.as_bytes()).is_err(), "{text}");
        }
    }

    #[test]
    fn an_object_that_looks_like_serde_jsons_number_stays_an_object() {
        for text in [r#"{"$serde_json::private::Number":"5"}"#, r#"{"$serde_json::private::Number":5.5}"#,
                     r#"{"$serde_json::private::Number":"\u0035"}"#] {
            assert!(parse(text.as_bytes()).unwrap().is_object(), "{text}");
        }
    }

    #[test]
    fn a_repeated_key_keeps_its_last_value_unless_reading_strictly() {
        assert_eq!(parse(br#"{"a":1,"a":2}"#), Ok(json!({"a": 2})));
    }

    #[test]
    fn whole_numbers_of_any_size_are_ints() {
        for (text, want) in [("5", true), ("18446744073709551616", true), ("5.0", false), ("1e30", false), ("true", false)] {
            assert_eq!(is_int(&parse(text.as_bytes()).unwrap()), want, "{text}");
        }
    }

    #[test]
    fn strict_parse_refuses_duplicates() {
        assert!(parse_strict(br#"{"a":1,"a":2}"#).is_err());
        assert!(parse_strict(br#"{"a":{"b":1},"c":[{"b":2}]}"#).is_ok());
        assert_eq!(as_int(&json!(true)), None);
        assert_eq!(as_int(&json!(3)), Some(3));
        assert_eq!(as_int(&json!(3.0)), None);
    }
}
