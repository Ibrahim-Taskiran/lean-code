mod common;
use common::hyperfine;
use predicates::prelude::*;

#[test]
fn html_export() {
    hyperfine()
        .args(["--runs=1", "--style=none", "--export-html=-", "-n", "<a&b>", "echo 1"])
        .assert()
        .success()
        .stdout(
            predicate::str::contains("<table")
                .and(predicate::str::contains("<tr"))
                .and(predicate::str::contains("&lt;a&amp;b&gt;"))
                .and(predicate::str::contains("</table>")),
        );
}
