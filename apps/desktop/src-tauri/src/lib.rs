use serde::Serialize;
use serde_json::Value;
use std::fs;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::time::Duration;
use tauri::Manager;
use url::Url;

#[derive(Debug, Serialize)]
struct ControlInfo {
    url: String,
    /// Present only for diagnostics; the webview must use suite_execute, not this token.
    has_token: bool,
    instance: String,
    root: String,
}

#[derive(Debug, Serialize)]
struct HostStatus {
    control: Option<ControlInfo>,
    error: Option<String>,
    legacy_default: bool,
    bridge: bool,
}

#[derive(Clone, Debug)]
struct InternalControl {
    url: String,
    token: String,
    instance: String,
    root: String,
}

fn candidate_control_paths() -> Vec<PathBuf> {
    let mut paths = Vec::new();
    if let Ok(explicit) = std::env::var("DNA_CONTROL") {
        paths.push(PathBuf::from(explicit));
    }
    if let Ok(cwd) = std::env::current_dir() {
        paths.push(cwd.join("DNA_Software/UserData/Launcher/control.json"));
        paths.push(cwd.join("../DNA_Software/UserData/Launcher/control.json"));
        paths.push(cwd.join("../../DNA_Software/UserData/Launcher/control.json"));
        paths.push(cwd.join("../../../DNA_Software/UserData/Launcher/control.json"));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            paths.push(dir.join("DNA_Software/UserData/Launcher/control.json"));
            paths.push(dir.join("../DNA_Software/UserData/Launcher/control.json"));
            paths.push(dir.join("../../DNA_Software/UserData/Launcher/control.json"));
        }
    }
    paths
}

fn parse_loopback_http(raw: &str) -> Result<String, String> {
    let parsed = Url::parse(raw).map_err(|error| error.to_string())?;
    if parsed.scheme() != "http" {
        return Err("control endpoint must be loopback HTTP".into());
    }
    if parsed.username() != "" || parsed.password().is_some() {
        return Err("control endpoint must not include credentials".into());
    }
    let host = parsed.host_str().unwrap_or("");
    if host != "127.0.0.1" {
        return Err("control endpoint must be loopback HTTP".into());
    }
    // url::Url::port() hides scheme defaults (e.g. :80). Require an explicit
    // ":port" in the raw authority, matching Python urlsplit().port behavior.
    let port = match parsed.port() {
        Some(port) => port,
        None => {
            let default_port = parsed
                .port_or_known_default()
                .ok_or_else(|| "control endpoint must include an explicit port".to_string())?;
            let marker = format!(":{default_port}");
            if !raw.contains(&marker) {
                return Err("control endpoint must include an explicit port".into());
            }
            default_port
        }
    };
    if parsed.path() != "/" && parsed.path() != "" {
        return Err("control endpoint path must be empty".into());
    }
    if parsed.query().is_some() || parsed.fragment().is_some() {
        return Err("control endpoint must not include query or fragment".into());
    }
    Ok(format!("http://127.0.0.1:{port}"))
}

fn load_control(path: &Path) -> Result<InternalControl, String> {
    let raw = fs::read_to_string(path).map_err(|error| error.to_string())?;
    let value: Value = serde_json::from_str(&raw).map_err(|error| error.to_string())?;
    let url = parse_loopback_http(
        value
            .get("url")
            .and_then(Value::as_str)
            .ok_or_else(|| "control.json missing url".to_string())?,
    )?;
    let token = value
        .get("token")
        .and_then(Value::as_str)
        .ok_or_else(|| "control.json missing token".to_string())?
        .to_string();
    if token.is_empty() {
        return Err("control.json missing token".into());
    }
    let instance = value
        .get("instance")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    Ok(InternalControl {
        url,
        token,
        instance,
        root: path
            .parent()
            .and_then(Path::parent)
            .and_then(Path::parent)
            .and_then(Path::parent)
            .map(|p| p.display().to_string())
            .unwrap_or_default(),
    })
}

fn find_control() -> Result<(PathBuf, InternalControl), String> {
    let mut last = "control.json not found; start dna_cli.py serve or DNA_Launcher.exe".to_string();
    for path in candidate_control_paths() {
        if !path.is_file() {
            continue;
        }
        match load_control(&path) {
            Ok(info) => return Ok((path, info)),
            Err(error) => last = format!("{} ({})", error, path.display()),
        }
    }
    Err(last)
}

fn public_control(info: &InternalControl) -> ControlInfo {
    ControlInfo {
        url: info.url.clone(),
        has_token: !info.token.is_empty(),
        instance: info.instance.clone(),
        root: info.root.clone(),
    }
}

#[tauri::command]
fn host_status() -> HostStatus {
    match find_control() {
        Ok((_path, control)) => HostStatus {
            control: Some(public_control(&control)),
            error: None,
            legacy_default: true,
            bridge: true,
        },
        Err(error) => HostStatus {
            control: None,
            error: Some(error),
            legacy_default: true,
            bridge: true,
        },
    }
}

fn http_agent() -> ureq::Agent {
    ureq::AgentBuilder::new()
        .try_proxy_from_env(false)
        .redirects(0)
        .timeout_connect(Duration::from_secs(3))
        .timeout_read(Duration::from_secs(180))
        .build()
}

#[tauri::command]
async fn suite_execute(command: String, arguments: Value) -> Result<Value, String> {
    // Loopback requests can wait for inference. Keep the WebView thread free
    // so it can dispatch ai.stop while another command is still running.
    tauri::async_runtime::spawn_blocking(move || execute_blocking(command, arguments))
        .await
        .map_err(|error| format!("Local command worker failed: {error}"))?
}

fn execute_blocking(command: String, arguments: Value) -> Result<Value, String> {
    let (_path, control) = find_control()?;
    let endpoint = format!("{}/agent/execute", control.url.trim_end_matches('/'));
    let body = serde_json::json!({
        "command": command,
        "arguments": arguments,
        "request_id": uuid_v4_lite(),
    });
    let response = http_agent()
        .post(&endpoint)
        .set("Content-Type", "application/json")
        .set("X-DNA-Token", &control.token)
        .send_json(body)
        .map_err(|error| error.to_string())?;
    let status = response.status();
    // With redirects(0), ureq 2 returns 3xx as a normal Response, not Error::Status.
    if (300..400).contains(&status) {
        return Err("Local control never follows redirects".into());
    }
    if status != 200 {
        return Err(format!("Local control returned HTTP {status}"));
    }
    let payload: Value = response.into_json().map_err(|error| error.to_string())?;
    if payload.get("error").is_some() {
        return Err(payload
            .get("error")
            .and_then(Value::as_str)
            .unwrap_or("Command failed")
            .to_string());
    }
    Ok(payload.get("result").cloned().unwrap_or(Value::Null))
}

#[tauri::command]
async fn suite_report_stream(
    arguments: Value,
    events: tauri::ipc::Channel<Value>,
) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || {
        let (_path, control) = find_control()?;
        let response = ureq::AgentBuilder::new()
            .try_proxy_from_env(false)
            .redirects(0)
            .timeout_connect(Duration::from_secs(3))
            .timeout_read(Duration::from_secs(125))
            .build()
            .post(&format!("{}/agent/report-stream", control.url))
            .set("Content-Type", "application/json")
            .set("X-DNA-Token", &control.token)
            .send_json(arguments);
        let response = match response {
            Ok(response) => response,
            Err(ureq::Error::Status(400, response)) => {
                let payload: Value = response.into_json().map_err(|error| error.to_string())?;
                if payload.get("code").and_then(Value::as_str) == Some("UNKNOWN_ENDPOINT") {
                    return Err("REPORT_STREAM_UNSUPPORTED".into());
                }
                return Err(payload
                    .get("error")
                    .and_then(Value::as_str)
                    .unwrap_or("Unable to open the local report stream")
                    .to_string());
            }
            Err(error) => return Err(error.to_string()),
        };
        if response.status() != 200 {
            return Err(format!(
                "Local report stream returned HTTP {}",
                response.status()
            ));
        }
        let mut body = BufReader::new(response.into_reader());
        let mut line = Vec::new();
        const MAX_EVENT_BYTES: usize = 1024 * 1024;
        loop {
            line.clear();
            let count = body
                .by_ref()
                .take((MAX_EVENT_BYTES + 1) as u64)
                .read_until(b'\n', &mut line)
                .map_err(|error| error.to_string())?;
            if count == 0 {
                return Ok(());
            }
            if count > MAX_EVENT_BYTES || line.last() != Some(&b'\n') {
                return Err("Local report stream sent an invalid event".into());
            }
            let event = serde_json::from_slice(&line).map_err(|error| error.to_string())?;
            events.send(event).map_err(|error| error.to_string())?;
        }
    })
    .await
    .map_err(|error| format!("Local stream worker failed: {error}"))?
}

fn uuid_v4_lite() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    format!("desktop-{nanos:x}")
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use tempfile::NamedTempFile;

    #[test]
    fn load_control_requires_loopback() {
        let mut file = NamedTempFile::new().expect("temp");
        writeln!(
            file,
            r#"{{"url":"http://example.com:9","token":"abc","instance":"x"}}"#
        )
        .unwrap();
        let error = load_control(file.path()).unwrap_err();
        assert!(error.contains("loopback"));
    }

    #[test]
    fn load_control_rejects_userinfo_smuggling() {
        let mut file = NamedTempFile::new().expect("temp");
        writeln!(
            file,
            r#"{{"url":"http://127.0.0.1:9@example.com/","token":"abc","instance":"x"}}"#
        )
        .unwrap();
        assert!(load_control(file.path()).is_err());
    }

    #[test]
    fn load_control_rejects_query_and_path() {
        assert!(parse_loopback_http("http://127.0.0.1:9/admin").is_err());
        assert!(parse_loopback_http("http://127.0.0.1:9/?x=1").is_err());
        assert!(parse_loopback_http("http://localhost:9").is_err());
        assert!(parse_loopback_http("http://127.0.0.1").is_err());
    }

    #[test]
    fn load_control_accepts_explicit_default_http_port() {
        assert_eq!(
            parse_loopback_http("http://127.0.0.1:80").expect("port 80"),
            "http://127.0.0.1:80"
        );
    }

    #[test]
    fn load_control_reads_loopback_token() {
        let mut file = NamedTempFile::new().expect("temp");
        writeln!(
            file,
            r#"{{"url":"http://127.0.0.1:43123","token":"secret","instance":"demo"}}"#
        )
        .unwrap();
        let info = load_control(file.path()).expect("control");
        assert_eq!(info.token, "secret");
        assert_eq!(info.url, "http://127.0.0.1:43123");
        assert_eq!(info.instance, "demo");
        let published = public_control(&info);
        assert!(published.has_token);
        assert_eq!(published.url, "http://127.0.0.1:43123");
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            host_status,
            suite_execute,
            suite_report_stream
        ])
        .setup(|app| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window;
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running DNA Workbench desktop preview");
}
