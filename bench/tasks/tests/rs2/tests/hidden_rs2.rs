mod common;
use common::hyperfine;
use predicates::prelude::*;

#[test]
fn comma_separated_names() {
    hyperfine()
        .args(["--runs=1", "--style=none", "--export-csv=-", "-n", "fast,slow", "echo 1", "echo 2"])
        .assert()
        .success()
        .stdout(predicate::str::contains("\nfast,").and(predicate::str::contains("\nslow,")));
}

#[test]
fn repeated_flag_and_escaped_comma() {
    hyperfine()
        .args(["--runs=1", "--style=none", "--export-csv=-", "-n", r"a\,b", "-n", "c", "echo 1", "echo 2"])
        .assert()
        .success()
        .stdout(predicate::str::contains("\"a,b\",").and(predicate::str::contains("\nc,")));
}
