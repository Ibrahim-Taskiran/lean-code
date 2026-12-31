mod common;
use common::hyperfine;
use predicates::prelude::*;
use serde_json::Value;

// Make the baseline 1000x slower than what was measured.
fn scale(v: &mut Value) {
    match v {
        Value::Number(n) if n.is_f64() => *v = Value::from(n.as_f64().unwrap() * 1000.0),
        Value::Array(a) => a.iter_mut().for_each(scale),
        Value::Object(o) => o.values_mut().for_each(scale),
        _ => {}
    }
}

#[test]
fn compares_with_baseline() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("base.json");
    let args = ["--runs=2", "--shell=none", "-n", "job", "cmd /C echo 1"];
    hyperfine()
        .args(args)
        .arg("--export-json")
        .arg(&file)
        .assert()
        .success();
    let mut json: Value = serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
    scale(&mut json);
    std::fs::write(&file, json.to_string()).unwrap();

    hyperfine()
        .args(args)
        .arg("--baseline")
        .arg(&file)
        .assert()
        .success()
        .stdout(predicate::str::is_match(r"-(99|100)\.\d\s?%").unwrap());
}

#[test]
fn missing_baseline_file_fails() {
    hyperfine()
        .args(["--runs=1", "--baseline", "does-not-exist.json", "echo 1"])
        .assert()
        .failure();
}
