//! Headless client for the existing local command registry.

use serde_json::{json, Value};
use std::{env, fs::File, io::Read, path::Path, process::ExitCode, time::Duration};

const CONTROL: &str = "DNA_Software/UserData/Launcher/control.json";
const MAX_RESPONSE: u64 = 16 * 1024 * 1024;

fn endpoint(raw: &str) -> Result<String, String> {
    let port = raw
        .strip_prefix("http://127.0.0.1:")
        .map(|value| value.strip_suffix('/').unwrap_or(value))
        .filter(|value| value.bytes().all(|byte| byte.is_ascii_digit()))
        .and_then(|value| value.parse::<u16>().ok())
        .filter(|port| *port != 0)
        .ok_or("The control file must point to a local HTTP port.")?;
    Ok(format!("http://127.0.0.1:{port}"))
}

fn bounded_json(reader: impl Read, limit: u64) -> Result<Value, String> {
    let mut bytes = Vec::new();
    reader
        .take(limit + 1)
        .read_to_end(&mut bytes)
        .map_err(|error| error.to_string())?;
    if bytes.len() as u64 > limit {
        return Err("Local JSON exceeds the allowed size.".into());
    }
    serde_json::from_slice(&bytes).map_err(|error| error.to_string())
}

struct Client {
    agent: ureq::Agent,
    base: String,
    token: String,
}

impl Client {
    fn connect(path: &Path) -> Result<(Self, Value), String> {
        let file = File::open(path)
            .map_err(|_| "Start DNA.cmd serve or the desktop application first.")?;
        let control = bounded_json(file, 64 * 1024)?;
        let base = endpoint(control["url"].as_str().unwrap_or_default())?;
        let token = control["token"]
            .as_str()
            .filter(|token| {
                !token.is_empty()
                    && token.len() <= 256
                    && token
                        .bytes()
                        .all(|byte| byte.is_ascii_alphanumeric() || b"-_.".contains(&byte))
            })
            .ok_or("Invalid local session credential.")?;
        let instance = control["instance"]
            .as_str()
            .filter(|value| !value.is_empty())
            .ok_or("Invalid local session instance.")?;
        let client = Self {
            agent: ureq::AgentBuilder::new()
                .try_proxy_from_env(false)
                .redirects(0)
                .timeout_connect(Duration::from_secs(3))
                .timeout_read(Duration::from_secs(180))
                .build(),
            base,
            token: token.to_owned(),
        };
        let status = client.response(client.request("POST", "/agent/ping").send_json(json!({})))?;
        if status["instance"].as_str() != Some(instance) {
            return Err("The control file belongs to an older app instance.".into());
        }
        Ok((client, status))
    }

    fn request(&self, method: &str, path: &str) -> ureq::Request {
        self.agent
            .request(method, &format!("{}{path}", self.base))
            .set("X-DNA-Token", &self.token)
            .set("Content-Type", "application/json")
    }

    fn response(&self, result: Result<ureq::Response, ureq::Error>) -> Result<Value, String> {
        let response = match result {
            Ok(response) | Err(ureq::Error::Status(_, response)) => response,
            Err(_) => return Err("The local suite is unavailable.".into()),
        };
        let status = response.status();
        if (300..400).contains(&status) {
            return Err("Local commands never follow redirects.".into());
        }
        let payload = bounded_json(response.into_reader(), MAX_RESPONSE)?;
        if let Some(error) = payload["error"].as_str() {
            return Err(error.to_owned());
        }
        if status != 200 {
            return Err(format!("Local suite returned HTTP {status}."));
        }
        Ok(payload)
    }
}

fn run() -> Result<(), String> {
    let mut args = env::args().skip(1).peekable();
    let mut control = env::var("DNA_CONTROL").unwrap_or_else(|_| CONTROL.into());
    if args.peek().map(String::as_str) == Some("--control") {
        args.next();
        control = args.next().ok_or("Missing value for --control.")?;
    }
    let Some(command) = args.next() else {
        return Err(
            "Usage: dna-workbench [--control PATH] status|commands|call COMMAND [JSON|-]".into(),
        );
    };
    if command == "--help" {
        println!("Usage: dna-workbench [--control PATH] status|commands|call COMMAND [JSON|-]");
        return Ok(());
    }
    let (client, status) = Client::connect(Path::new(&control))?;
    let result = match command.as_str() {
        "status" if args.next().is_none() => status,
        "commands" if args.next().is_none() => {
            client.response(client.request("GET", "/agent/manifest").call())?
        }
        "call" => {
            let command = args.next().ok_or("Missing command ID.")?;
            let value = match args.next().as_deref() {
                Some("-") => bounded_json(std::io::stdin().lock(), 8 * 1024 * 1024)?,
                Some(text) => bounded_json(text.as_bytes(), 8 * 1024 * 1024)?,
                None => json!({}),
            };
            if !value.is_object() || args.next().is_some() {
                return Err("Expected one JSON object containing the command arguments.".into());
            }
            let body = json!({"command": command, "arguments": value});
            client.response(client.request("POST", "/agent/execute").send_json(body))?
        }
        _ => return Err("Unknown headless command or arguments.".into()),
    };
    println!("{result}");
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{}", json!({"error": error}));
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn restricts_the_session_to_an_explicit_loopback_port() {
        assert_eq!(
            endpoint("http://127.0.0.1:1234/").unwrap(),
            "http://127.0.0.1:1234"
        );
        for malformed in [
            "http://localhost:1",
            "http://127.0.0.1:0",
            "http://127.0.0.1:1/?x",
            "http://127.0.0.1:1@remote.test",
        ] {
            assert!(endpoint(malformed).is_err(), "{malformed}");
        }
    }

    #[test]
    fn rejects_an_oversized_response_before_parsing() {
        assert!(bounded_json(&b"{\"sample\":1}"[..], 5).is_err());
    }
}
