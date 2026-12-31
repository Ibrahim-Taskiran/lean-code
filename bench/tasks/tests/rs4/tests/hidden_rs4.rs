mod common;
use common::hyperfine;

fn order(sort: &[&str]) -> (usize, usize) {
    let output = hyperfine()
        .args(["--runs=1", "--style=none", "--export-markdown=-"])
        .args(sort)
        .args(["-n", "slowcmd", "ping -n 3 127.0.0.1", "-n", "fastcmd", "echo 1"])
        .output()
        .unwrap();
    assert!(output.status.success());
    let text = String::from_utf8_lossy(&output.stdout).into_owned();
    let table = &text[text.find("| Command").expect("markdown table")..];
    (table.find("slowcmd").unwrap(), table.find("fastcmd").unwrap())
}

#[test]
fn sort_by_mean() {
    let (slow, fast) = order(&["--sort", "mean"]);
    assert!(fast < slow);
}

#[test]
fn default_and_command_order_are_kept() {
    for sort in [&[][..], &["--sort", "command"][..]] {
        let (slow, fast) = order(sort);
        assert!(slow < fast);
    }
}
