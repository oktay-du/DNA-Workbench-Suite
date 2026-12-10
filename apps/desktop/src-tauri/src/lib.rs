use serde::Serialize;
use serde_json::Value;
use std::collections::HashSet;
use std::fs;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const MAX_CONTROL_BYTES: u64 = 16 * 1024;
const MAX_RESPONSE_BYTES: u64 = 16 * 1024 * 1024;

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

#[derive(Clone, Default)]
struct ControlSession(Arc<Mutex<Option<PathBuf>>>);

#[derive(Clone, Debug)]
struct InternalControl {
    url: String,
    token: String,
    instance: String,
    root: String,
}

fn candidate_control_paths() -> Vec<PathBuf> {
    let mut paths = Vec::new();
    if let Some(explicit) = std::env::var_os("DNA_CONTROL") {
        return vec![PathBuf::from(explicit)];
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
    let authority = raw
        .strip_prefix("http://127.0.0.1:")
        .ok_or("control endpoint must be loopback HTTP with an explicit port")?;
    let port = authority.strip_suffix('/').unwrap_or(authority);
    if port.is_empty() || !port.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err("control endpoint must contain only a loopback host and port".into());
    }
    let port = port.parse::<u16>().map_err(|_| "Invalid local port")?;
    if port == 0 {
        return Err("Invalid local port".into());
    }
    Ok(format!("http://127.0.0.1:{port}"))
}

fn read_json(input: impl Read, limit: u64) -> Result<Value, String> {
    let mut data = Vec::new();
    input
        .take(limit + 1)
        .read_to_end(&mut data)
        .map_err(|error| error.to_string())?;
    if data.len() as u64 > limit {
        return Err("Local workspace JSON exceeded the supported size".into());
    }
    serde_json::from_slice(&data).map_err(|error| error.to_string())
}

fn load_control(path: &Path) -> Result<InternalControl, String> {
    let file = fs::File::open(path).map_err(|error| error.to_string())?;
    let value = read_json(file, MAX_CONTROL_BYTES)?;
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
    if token.is_empty()
        || token.len() > 256
        || !token
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || b"-_.".contains(&byte))
    {
        return Err("control.json missing or invalid token".into());
    }
    let instance = value
        .get("instance")
        .and_then(Value::as_str)
        .filter(|value| !value.is_empty())
        .ok_or("control.json missing instance")?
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

fn verified_control(control: &InternalControl) -> Result<(), String> {
    let response = ureq::AgentBuilder::new()
        .try_proxy_from_env(false)
        .redirects(0)
        .timeout(Duration::from_secs(1))
        .build()
        .post(&format!("{}/agent/ping", control.url))
        .set("X-DNA-Token", &control.token)
        .send_json(serde_json::json!({}))
        .map_err(|_| "The workspace service is unavailable or the session has expired")?;
    if response.status() != 200 {
        return Err("The workspace service did not accept the local session".into());
    }
    let body = read_json(response.into_reader(), MAX_CONTROL_BYTES)?;
    if body.get("instance").and_then(Value::as_str) != Some(&control.instance) {
        return Err("The control file belongs to an older workspace instance".into());
    }
    Ok(())
}

fn find_control(
    paths: Vec<PathBuf>,
    verify: impl Fn(&InternalControl) -> Result<(), String>,
) -> Result<(PathBuf, InternalControl), String> {
    let mut last = "control.json not found; start dna_cli.py serve or DNA_Launcher.exe".to_string();
    let mut seen = HashSet::new();
    for path in paths {
        let Ok(key) = path.canonicalize() else {
            continue;
        };
        if !key.is_file() || !seen.insert(key.clone()) {
            continue;
        }
        match load_control(&key).and_then(|info| {
            verify(&info)?;
            Ok(info)
        }) {
            Ok(info) => return Ok((key, info)),
            Err(error) => last = format!("{} ({})", error, path.display()),
        }
    }
    Err(last)
}

impl ControlSession {
    fn selected_path(&self) -> Result<Option<PathBuf>, String> {
        self.0
            .lock()
            .map(|selected| selected.clone())
            .map_err(|_| "Workspace connection unavailable".into())
    }

    fn resolve(&self) -> Result<InternalControl, String> {
        let path = self
            .selected_path()?
            .ok_or("Connect to a local workspace first")?;
        load_control(&path)
    }

    fn connect(&self) -> Result<InternalControl, String> {
        self.connect_using(verified_control)
    }

    fn connect_using(
        &self,
        verify: impl Fn(&InternalControl) -> Result<(), String>,
    ) -> Result<InternalControl, String> {
        let candidates = self
            .selected_path()?
            .map(|path| vec![path])
            .unwrap_or_else(candidate_control_paths);
        let (path, control) = find_control(candidates, verify)?;
        let mut selected = self
            .0
            .lock()
            .map_err(|_| "Workspace connection unavailable")?;
        if selected.as_ref().is_some_and(|existing| existing != &path) {
            return Err("Another local workspace was connected; reconnect to it".into());
        }
        *selected = Some(path);
        Ok(control)
    }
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
async fn host_status(session: tauri::State<'_, ControlSession>) -> Result<HostStatus, String> {
    let session = session.inner().clone();
    let result = tauri::async_runtime::spawn_blocking(move || session.connect())
        .await
        .map_err(|error| format!("Local connection worker failed: {error}"))?;
    let (control, error) = match result {
        Ok(control) => (Some(public_control(&control)), None),
        Err(error) => (None, Some(error)),
    };
    Ok(HostStatus {
        control,
        error,
        legacy_default: true,
        bridge: true,
    })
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
async fn suite_execute(
    command: String,
    arguments: Value,
    session: tauri::State<'_, ControlSession>,
) -> Result<Value, String> {
    let session = session.inner().clone();
    // Loopback requests can wait for inference. Keep the WebView thread free
    // so it can dispatch ai.stop while another command is still running.
    tauri::async_runtime::spawn_blocking(move || {
        execute_blocking(session.resolve()?, command, arguments)
    })
    .await
    .map_err(|error| format!("Local command worker failed: {error}"))?
}

fn execute_blocking(
    control: InternalControl,
    command: String,
    arguments: Value,
) -> Result<Value, String> {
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
        .send_json(body);
    let response = match response {
        Ok(response) | Err(ureq::Error::Status(_, response)) => response,
        Err(error) => return Err(error.to_string()),
    };
    command_reply(response.status(), response.into_reader())
}

fn command_reply(status: u16, body: impl Read) -> Result<Value, String> {
    if (300..400).contains(&status) {
        return Err("Local control never follows redirects".into());
    }
    let response_error = format!("Local control returned HTTP {status}");
    let payload = match read_json(body, MAX_RESPONSE_BYTES) {
        Ok(payload) => payload,
        Err(_) if status != 200 => return Err(response_error),
        Err(error) => return Err(error),
    };
    let error = payload
        .get("error")
        .and_then(Value::as_str)
        .filter(|error| !error.is_empty());
    if status != 200 {
        return Err(error.unwrap_or(&response_error).to_string());
    }
    if payload.get("ok").and_then(Value::as_bool) == Some(false) || error.is_some() {
        return Err(error.unwrap_or("Command failed").to_string());
    }
    payload
        .get("result")
        .cloned()
        .ok_or("Invalid local workspace response".into())
}

#[tauri::command]
async fn suite_report_stream(
    arguments: Value,
    events: tauri::ipc::Channel<Value>,
    session: tauri::State<'_, ControlSession>,
) -> Result<(), String> {
    let session = session.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let control = session.resolve()?;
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
                let payload = read_json(response.into_reader(), MAX_RESPONSE_BYTES)?;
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
            if line.iter().all(|byte| byte.is_ascii_whitespace()) {
                continue;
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
    fn command_reply_preserves_the_service_error() {
        let body = &br#"{"ok":false,"error":"Select a review first."}"#[..];
        assert_eq!(
            command_reply(400, body).unwrap_err(),
            "Select a review first."
        );
        assert_eq!(
            command_reply(200, &br#"{"ok":false,"result":null}"#[..]).unwrap_err(),
            "Command failed"
        );
        assert!(command_reply(200, &b"{}"[..]).is_err());
        assert_eq!(
            command_reply(200, &br#"{"result":null}"#[..]).unwrap(),
            Value::Null
        );
    }

    #[test]
    fn load_control_accepts_explicit_default_http_port() {
        assert_eq!(
            parse_loopback_http("http://127.0.0.1:80").expect("port 80"),
            "http://127.0.0.1:80"
        );
    }

    #[test]
    fn discovery_skips_the_stale_synthetic_workspace() {
        let mut old = NamedTempFile::new().unwrap();
        let mut live = NamedTempFile::new().unwrap();
        writeln!(
            old,
            r#"{{"url":"http://127.0.0.1:9","token":"demo","instance":"old"}}"#
        )
        .unwrap();
        writeln!(
            live,
            r#"{{"url":"http://127.0.0.1:9","token":"demo","instance":"live"}}"#
        )
        .unwrap();
        let (path, control) = find_control(
            vec![old.path().to_owned(), live.path().to_owned()],
            |control| {
                (control.instance == "live")
                    .then_some(())
                    .ok_or_else(|| "not live".into())
            },
        )
        .unwrap();
        assert_eq!(control.instance, "live");
        assert_eq!(path, live.path().canonicalize().unwrap());
    }

    #[test]
    fn checking_the_workspace_does_not_hold_the_command_session_lock() {
        let mut file = NamedTempFile::new().unwrap();
        writeln!(
            file,
            r#"{{"url":"http://127.0.0.1:9","token":"demo","instance":"local"}}"#
        )
        .unwrap();
        let path = file.path().canonicalize().unwrap();
        let session = ControlSession::default();
        *session.0.lock().unwrap() = Some(path.clone());
        let control = session
            .connect_using(|_| {
                assert!(session.0.try_lock().is_ok());
                assert_eq!(session.resolve().unwrap().instance, "local");
                Ok(())
            })
            .unwrap();
        assert_eq!(control.instance, "local");
        assert_eq!(session.selected_path().unwrap(), Some(path));
    }

    #[test]
    fn connected_session_reads_the_restarted_service_at_the_same_path() {
        let mut control = NamedTempFile::new().unwrap();
        let path = control.path().to_owned();
        let session = ControlSession::default();
        assert!(session.resolve().is_err());
        *session.0.lock().unwrap() = Some(path);
        writeln!(
            control,
            r#"{{"url":"http://127.0.0.1:8","token":"fresh","instance":"new"}}"#
        )
        .unwrap();
        let resolved = session.resolve().unwrap();
        assert_eq!(
            (resolved.instance.as_str(), resolved.token.as_str()),
            ("new", "fresh")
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
        .manage(ControlSession::default())
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            host_status,
            suite_execute,
            suite_report_stream
        ])
        .run(tauri::generate_context!())
        .expect("error while running DNA Workbench desktop preview");
}
