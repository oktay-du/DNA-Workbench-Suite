//! Read-only report metadata. Prints one JSON document and exits.

use dna_core::{read_report_metadata, Fatal};
use std::env;
use std::path::PathBuf;
use std::process::ExitCode;

fn fail(code: &str, message: &str) -> ExitCode {
    let body = serde_json::json!({
        "schema": 1,
        "error": code,
        "message": message,
    });
    println!(
        "{}",
        serde_json::to_string_pretty(&body).unwrap_or_else(|_| "{}".to_string())
    );
    match code {
        "invalid_usage" | "invalid_person" => ExitCode::from(2),
        "root_missing" => ExitCode::from(3),
        "profile_symlink" => ExitCode::from(4),
        _ => ExitCode::from(1),
    }
}

fn main() -> ExitCode {
    let mut root: Option<String> = None;
    let mut person: Option<String> = None;
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--root" => match args.next() {
                Some(value) => root = Some(value),
                None => return fail("invalid_usage", "Missing value for --root"),
            },
            "--person" => match args.next() {
                Some(value) => person = Some(value),
                None => return fail("invalid_usage", "Missing value for --person"),
            },
            "--help" => {
                println!("Usage: dna-report-meta --root <workspace> --person <id>");
                return ExitCode::SUCCESS;
            }
            _ => return fail("invalid_usage", "Unknown argument"),
        }
    }
    let (Some(root), Some(person)) = (root, person) else {
        return fail("invalid_usage", "Both --root and --person are required");
    };
    match read_report_metadata(&PathBuf::from(root), &person) {
        Ok(metadata) => {
            println!("{}", metadata.to_pretty_json());
            ExitCode::SUCCESS
        }
        Err(Fatal::InvalidPerson) => fail("invalid_person", "Invalid managed identifier"),
        Err(Fatal::RootMissing) => fail("root_missing", "Workspace root is not a directory"),
        Err(Fatal::ProfileSymlink) => fail(
            "profile_symlink",
            "Profile path must not be a symbolic link",
        ),
    }
}
