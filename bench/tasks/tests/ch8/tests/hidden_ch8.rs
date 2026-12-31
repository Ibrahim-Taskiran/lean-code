mod common;

#[test]
fn exported_column_is_called_average() {
    for format in ["markdown", "asciidoc", "orgmode"] {
        let output = common::hyperfine_raw_command()
            .args(["--debug-mode", "--runs=1", "--style=none"])
            .arg(format!("--export-{format}=-"))
            .arg("sleep 1")
            .output()
            .unwrap();
        assert!(output.status.success());
        let text = String::from_utf8(output.stdout).unwrap();
        assert!(text.contains("Average"), "{}", text);
        assert!(!text.contains("Mean"), "{}", text);
    }
}
