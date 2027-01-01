//! Read `Results/local-analysis-report.json` for one profile.
//! Symlinks are refused. The JSON shape is shared with the Python fallback.

use serde::Serialize;
use serde_json::Value;
use std::fs;
use std::io::Read;
use std::path::Path;

const MAX_BYTES: u64 = 2 * 1024 * 1024;
const MAX_ARTIFACTS: usize = 1000;

#[derive(Debug, PartialEq, Eq)]
pub enum Fatal {
    InvalidPerson,
    RootMissing,
    ProfileSymlink,
}

#[derive(Debug, Serialize, PartialEq)]
pub struct Metadata {
    pub schema: u32,
    pub person: String,
    pub reports: Vec<Report>,
    pub errors: Vec<FileError>,
}

#[derive(Debug, Serialize, PartialEq)]
pub struct Report {
    pub job: String,
    pub task: String,
    pub completed: Option<String>,
    pub profile_uuid: Option<String>,
    pub review: Option<String>,
    pub kind: Option<String>,
    pub artifact_count: usize,
    pub artifacts: Vec<Artifact>,
}

#[derive(Debug, Serialize, PartialEq)]
pub struct Artifact {
    pub name: String,
    pub bytes: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub sha256: Option<String>,
}

#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct FileError {
    pub job: String,
    pub code: String,
    pub message: String,
}

impl Metadata {
    pub fn to_pretty_json(&self) -> String {
        serde_json::to_string_pretty(self).expect("report metadata serializes")
    }
}

pub fn read_report_metadata(root: &Path, person: &str) -> Result<Metadata, Fatal> {
    if !valid_identifier(person) {
        return Err(Fatal::InvalidPerson);
    }
    if !root.is_dir() {
        return Err(Fatal::RootMissing);
    }
    let projects = root.join("Projects");
    let launcher = projects.join("Launcher");
    let profile = launcher.join(person);
    for path in [&projects, &launcher, &profile] {
        if is_link(path) {
            return Err(Fatal::ProfileSymlink);
        }
    }
    let mut reports = Vec::new();
    let mut errors = Vec::new();
    if profile.is_dir() {
        let mut bytes = Vec::new();
        let mut jobs = Vec::new();
        if let Ok(entries) = fs::read_dir(&profile) {
            for entry in entries.flatten() {
                jobs.push(entry.path());
            }
        }
        jobs.sort();
        for job_path in jobs {
            let Some(job) = job_path
                .file_name()
                .and_then(|n| n.to_str())
                .map(str::to_string)
            else {
                continue;
            };
            if !valid_identifier(&job) {
                continue;
            }
            match read_job(&profile, person, &job, &mut bytes) {
                Ok(Some(report)) => reports.push(report),
                Ok(None) => {}
                Err(error) => errors.push(error),
            }
        }
    }
    reports.sort_by(|a, b| a.job.cmp(&b.job));
    errors.sort_by(|a, b| a.job.cmp(&b.job).then(a.code.cmp(&b.code)));
    Ok(Metadata {
        schema: 1,
        person: person.to_string(),
        reports,
        errors,
    })
}

fn read_job(
    profile: &Path,
    person: &str,
    job: &str,
    bytes: &mut Vec<u8>,
) -> Result<Option<Report>, FileError> {
    let job_dir = profile.join(job);
    if is_link(&job_dir) {
        return Err(file_error(job, "symlink", "Report path is a symbolic link"));
    }
    if !job_dir.is_dir() {
        return Ok(None);
    }
    let results = job_dir.join("Results");
    if is_link(&results) {
        return Err(file_error(job, "symlink", "Report path is a symbolic link"));
    }
    let report_path = results.join("local-analysis-report.json");
    if is_link(&report_path) {
        return Err(file_error(job, "symlink", "Report path is a symbolic link"));
    }
    if !report_path.is_file() {
        return Ok(None);
    }
    let meta = fs::symlink_metadata(&report_path)
        .map_err(|_| file_error(job, "unreadable", "Report metadata could not be read"))?;
    if meta.len() > MAX_BYTES {
        return Err(file_error(
            job,
            "too_large",
            "Report metadata exceeds 2 MiB",
        ));
    }
    bytes.clear();
    bytes.reserve(meta.len() as usize + 1);
    fs::File::open(&report_path)
        .and_then(|file| file.take(MAX_BYTES + 1).read_to_end(bytes))
        .map_err(|_| file_error(job, "unreadable", "Report metadata could not be read"))?;
    if bytes.len() as u64 > MAX_BYTES {
        return Err(file_error(
            job,
            "too_large",
            "Report metadata exceeds 2 MiB",
        ));
    }
    let bytes = bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(bytes);
    let value: Value = serde_json::from_slice(bytes)
        .map_err(|_| file_error(job, "invalid_json", "Report metadata is not valid JSON"))?;
    let Value::Object(map) = value else {
        return Err(file_error(
            job,
            "not_object",
            "Report metadata must be a JSON object",
        ));
    };
    match map.get("person") {
        None | Some(Value::Null) => {}
        Some(Value::String(text)) if text == person => {}
        Some(_) => {
            return Err(file_error(
                job,
                "person_mismatch",
                "Report person does not match the requested profile",
            ))
        }
    }
    match map.get("job") {
        None | Some(Value::Null) => {}
        Some(Value::String(text)) if text == job => {}
        Some(_) => {
            return Err(file_error(
                job,
                "job_mismatch",
                "Report job does not match its folder",
            ))
        }
    }
    let Some(task) = map.get("task").and_then(Value::as_str) else {
        return Err(file_error(
            job,
            "invalid_field",
            "Report metadata field is missing or has the wrong type",
        ));
    };
    let completed = optional_string(&map, "completed", job)?;
    let profile_uuid = optional_string(&map, "profile_uuid", job)?;
    let review = optional_string(&map, "review", job)?;
    let kind = optional_string(&map, "kind", job)?;
    let artifacts = artifacts_of(map.get("artifacts"), job)?;
    Ok(Some(Report {
        job: job.to_string(),
        task: task.to_string(),
        completed,
        profile_uuid,
        review,
        kind,
        artifact_count: artifacts.len(),
        artifacts,
    }))
}

fn optional_string(
    map: &serde_json::Map<String, Value>,
    key: &str,
    job: &str,
) -> Result<Option<String>, FileError> {
    match map.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(text)) => Ok(Some(text.clone())),
        Some(_) => Err(file_error(
            job,
            "invalid_field",
            "Report metadata field is missing or has the wrong type",
        )),
    }
}

fn artifacts_of(value: Option<&Value>, job: &str) -> Result<Vec<Artifact>, FileError> {
    let Some(value) = value else {
        return Ok(Vec::new());
    };
    let Value::Array(items) = value else {
        return Err(file_error(
            job,
            "invalid_field",
            "Report metadata field is missing or has the wrong type",
        ));
    };
    if items.len() > MAX_ARTIFACTS {
        return Err(file_error(
            job,
            "too_many",
            "Report lists more than 1000 artifacts",
        ));
    }
    let mut artifacts = Vec::with_capacity(items.len());
    for item in items {
        let Value::Object(obj) = item else {
            return Err(file_error(
                job,
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            ));
        };
        let Some(name) = obj.get("name").and_then(Value::as_str) else {
            return Err(file_error(
                job,
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            ));
        };
        let name = name.replace('\\', "/");
        if name.contains(':')
            || name.contains('\0')
            || name.split('/').any(|part| matches!(part, "" | "." | ".."))
        {
            return Err(file_error(
                job,
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            ));
        }
        let Some(bytes) = obj.get("bytes").and_then(Value::as_u64) else {
            return Err(file_error(
                job,
                "invalid_field",
                "Report metadata field is missing or has the wrong type",
            ));
        };
        let sha256 = match obj.get("sha256") {
            None | Some(Value::Null) => None,
            Some(Value::String(text)) if is_sha256(text) => Some(text.clone()),
            Some(_) => {
                return Err(file_error(
                    job,
                    "invalid_field",
                    "Report metadata field is missing or has the wrong type",
                ))
            }
        };
        artifacts.push(Artifact {
            name,
            bytes,
            sha256,
        });
    }
    artifacts.sort_by(|a, b| a.name.cmp(&b.name));
    Ok(artifacts)
}

fn file_error(job: &str, code: &str, message: &str) -> FileError {
    FileError {
        job: job.to_string(),
        code: code.to_string(),
        message: message.to_string(),
    }
}

fn is_link(path: &Path) -> bool {
    fs::symlink_metadata(path)
        .map(|meta| {
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
                if meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
                    return true;
                }
            }
            meta.file_type().is_symlink()
        })
        .unwrap_or(false)
}

fn is_sha256(text: &str) -> bool {
    text.len() == 64
        && text
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

pub fn valid_identifier(value: &str) -> bool {
    let len = value.len();
    if !(1..=120).contains(&len) {
        return false;
    }
    if !value
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
    {
        return false;
    }
    let upper = value.to_ascii_uppercase();
    if matches!(upper.as_str(), "CON" | "PRN" | "AUX" | "NUL") {
        return false;
    }
    let reserved_port = |prefix: &str| {
        upper
            .strip_prefix(prefix)
            .is_some_and(|rest| rest.len() == 1 && rest.bytes().all(|b| (b'1'..=b'9').contains(&b)))
    };
    if reserved_port("COM") || reserved_port("LPT") {
        return false;
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn scratch() -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!("dna-report-meta-{nanos}"));
        fs::create_dir_all(path.join("Projects/Launcher/Alex/job_b/Results")).unwrap();
        path
    }

    #[test]
    fn reads_sorted_reports_and_skips_a_foreign_person() {
        let root = scratch();
        let base = root.join("Projects/Launcher/Alex");
        fs::create_dir_all(base.join("job_a/Results")).unwrap();
        fs::write(
            base.join("job_a/Results/local-analysis-report.json"),
            r#"{"schema":1,"person":"Alex","task":"vcf_qc","job":"job_a","completed":"2026-01-02T00:00:00+00:00","artifacts":[{"name":"b.txt","bytes":2},{"name":"a.txt","bytes":1,"sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]}"#,
        )
        .unwrap();
        fs::write(
            base.join("job_b/Results/local-analysis-report.json"),
            r#"{"person":"Other","task":"mito","job":"job_b"}"#,
        )
        .unwrap();
        let meta = read_report_metadata(&root, "Alex").unwrap();
        assert_eq!(meta.reports.len(), 1);
        assert_eq!(meta.reports[0].job, "job_a");
        assert_eq!(meta.reports[0].artifacts[0].name, "a.txt");
        assert_eq!(meta.errors[0].code, "person_mismatch");
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn rejects_reserved_identifiers() {
        let root = scratch();
        assert_eq!(
            read_report_metadata(&root, "CON"),
            Err(Fatal::InvalidPerson)
        );
        let _ = fs::remove_dir_all(root);
    }
}
