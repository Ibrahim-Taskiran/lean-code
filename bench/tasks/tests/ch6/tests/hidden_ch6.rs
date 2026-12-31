mod common;

#[test]
fn change_has_no_decimals() {
    for style in [
        &["--style=basic"][..],
        &["--style=none", "--export-markdown=-"][..],
    ] {
        let output = common::hyperfine_raw_command()
            .args(["--debug-mode", "--runs=1"])
            .args(style)
            .args(["sleep 2", "sleep 3"])
            .output()
            .unwrap();
        assert!(output.status.success());
        let text = String::from_utf8(output.stdout).unwrap();
        assert!(text.contains("+50%"), "{}", text);
        assert!(!text.contains("+50.0%"), "{}", text);
    }
}
