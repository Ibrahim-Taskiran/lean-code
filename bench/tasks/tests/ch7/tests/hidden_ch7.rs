mod common;

#[test]
fn slow_commands_run_five_times() {
    let output = common::hyperfine_raw_command()
        .args(["--debug-mode", "--style=basic", "sleep 1"])
        .output()
        .unwrap();
    assert!(output.status.success());
    let text = String::from_utf8(output.stdout).unwrap();
    assert!(text.contains(" 5 runs") || text.contains("(5 runs"), "{}", text);
}
