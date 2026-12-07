//! Headless client for the existing local command registry.

use serde_json::{json, Value};
use std::{env, fs::File, io::Read, path::Path, process::ExitCode, time::Duration};

const CONTROL: &str = "DNA_Software/UserData/Launcher/control.json";
const MAX_RESPONSE: u64 = 16 * 1024 * 1024;
const USAGE: &str = "Usage: dna-workbench [--control PATH] status|commands|call COMMAND [JSON|-]";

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
        response_payload(status, response.into_reader())
    }
}

fn response_payload(status: u16, reader: impl Read) -> Result<Value, String> {
    let payload = bounded_json(reader, MAX_RESPONSE);
    if let Ok(ref value) = payload {
        if let Some(error) = value["error"]
            .as_str()
            .filter(|text| !text.trim().is_empty())
        {
            return Err(error.to_owned());
        }
    }
    if status != 200 {
        return Err(format!("Local suite returned HTTP {status}."));
    }
    let payload = payload?;
    if !payload.is_object() {
        return Err("Invalid local suite response.".into());
    }
    if payload["ok"] == false {
        return Err("The local command failed.".into());
    }
    Ok(payload)
}

enum Command {
    Help,
    Status,
    Commands,
    Call { id: String, arguments: Value },
}

fn parse(
    args: impl Iterator<Item = String>,
    mut control: String,
    stdin: impl Read,
) -> Result<(String, Command), String> {
    let mut args = args.peekable();
    if args.peek().map(String::as_str) == Some("--control") {
        args.next();
        control = args
            .next()
            .filter(|path| !path.trim().is_empty() && !path.starts_with("--"))
            .ok_or("Missing value for --control.")?;
    }
    let Some(command) = args.next() else {
        return Err(USAGE.into());
    };
    let command = match command.as_str() {
        "--help" if args.next().is_none() => Command::Help,
        "status" if args.next().is_none() => Command::Status,
        "commands" if args.next().is_none() => Command::Commands,
        "call" => {
            let id = args
                .next()
                .filter(|id| !id.trim().is_empty())
                .ok_or("Missing command ID.")?;
            let argument = args.next();
            if args.next().is_some() {
                return Err("Expected one JSON object containing the command arguments.".into());
            }
            let arguments = match argument.as_deref() {
                Some("-") => bounded_json(stdin, 8 * 1024 * 1024)?,
                Some(text) => bounded_json(text.as_bytes(), 8 * 1024 * 1024)?,
                None => json!({}),
            };
            if !arguments.is_object() {
                return Err("Expected one JSON object containing the command arguments.".into());
            }
            Command::Call { id, arguments }
        }
        _ => return Err("Unknown headless command or arguments.".into()),
    };
    Ok((control, command))
}

fn run() -> Result<(), String> {
    let (control, command) = parse(
        env::args().skip(1),
        env::var("DNA_CONTROL").unwrap_or_else(|_| CONTROL.into()),
        std::io::stdin().lock(),
    )?;
    if matches!(command, Command::Help) {
        println!("{USAGE}");
        return Ok(());
    }
    let (client, status) = Client::connect(Path::new(&control))?;
    let result = match command {
        Command::Help => unreachable!(),
        Command::Status => status,
        Command::Commands => client.response(client.request("GET", "/agent/manifest").call())?,
        Command::Call { id, arguments } => client.response(
            client
                .request("POST", "/agent/execute")
                .send_json(json!({"command": id, "arguments": arguments})),
        )?,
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

    fn arguments<'a>(parts: &'a [&'a str]) -> impl Iterator<Item = String> + 'a {
        parts.iter().map(|part| (*part).to_owned())
    }

    fn parse_error(parts: &[&str], stdin: impl Read) -> String {
        parse(arguments(parts), CONTROL.into(), stdin)
            .err()
            .expect("invalid command")
    }

    #[test]
    fn unknown_command_is_rejected_during_argument_validation() {
        assert!(parse_error(&["stauts"], std::io::empty()).contains("Unknown headless command"));
    }

    #[test]
    fn status_and_commands_reject_trailing_arguments() {
        for command in ["status", "commands"] {
            assert!(parse_error(&[command, "unexpected"], std::io::empty()).contains("Unknown"));
        }
    }

    #[test]
    fn requires_command_id_before_connecting() {
        assert_eq!(
            parse_error(&["call"], std::io::empty()),
            "Missing command ID."
        );
    }

    #[test]
    fn rejects_whitespace_command_ids() {
        assert_eq!(
            parse_error(&["call", "  "], std::io::empty()),
            "Missing command ID."
        );
    }

    #[test]
    fn rejects_extra_arguments_without_reading_stdin() {
        struct Unread;
        impl Read for Unread {
            fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
                panic!("invalid arguments must not consume stdin")
            }
        }
        assert!(
            parse_error(&["call", "reports.metadata", "-", "extra"], Unread)
                .contains("Expected one JSON object")
        );
    }

    #[test]
    fn validates_json_before_connecting() {
        assert!(
            parse_error(&["call", "reports.metadata", "[]"], std::io::empty())
                .contains("JSON object")
        );
        assert!(parse_error(&["call", "reports.metadata", "{"], std::io::empty()).contains("EOF"));
        assert!(matches!(
            parse(arguments(&["call", "reports.metadata", "-"]), CONTROL.into(), &b"{\"person\":\"DEMO_Alex\"}"[..]),
            Ok((_, Command::Call { arguments, .. })) if arguments["person"] == "DEMO_Alex"
        ));
    }

    #[test]
    fn control_option_requires_a_real_path() {
        for path in ["", "  ", "--help"] {
            assert_eq!(
                parse_error(&["--control", path], std::io::empty()),
                "Missing value for --control."
            );
        }
    }

    #[test]
    fn non_json_error_preserves_http_status() {
        assert_eq!(
            response_payload(503, &b"Service unavailable"[..]).unwrap_err(),
            "Local suite returned HTTP 503."
        );
    }

    #[test]
    fn failed_command_without_message_is_not_success() {
        assert_eq!(
            response_payload(200, &b"{\"ok\":false,\"error\":\"\"}"[..]).unwrap_err(),
            "The local command failed."
        );
    }

    #[test]
    fn non_object_success_is_rejected() {
        assert_eq!(
            response_payload(200, &b"null"[..]).unwrap_err(),
            "Invalid local suite response."
        );
    }
}
