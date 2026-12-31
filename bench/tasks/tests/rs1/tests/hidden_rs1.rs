mod common;
use common::hyperfine;
use predicates::prelude::*;

#[test]
fn repeated_values_are_rejected() {
    hyperfine()
        .args(["--runs=1", "--style=none", "-L", "n", "one,dup,dup", "echo {n}"])
        .assert()
        .failure()
        .stderr(predicate::str::contains("dup"));
}

#[test]
fn distinct_values_still_work() {
    hyperfine()
        .args(["--runs=1", "--style=none", "-L", "n", "one,two", "echo {n}"])
        .assert()
        .success();
}
