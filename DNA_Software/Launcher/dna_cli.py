"""Portable command CLI and newline-delimited JSON control channel."""

import argparse, sys
import portable_json as json
from pathlib import Path
from app_control_v1 import ACTIONS
from mcp_dna import common
from agent_client import Client, SessionClient, MAX_REQUEST_BYTES, request_frames
import portable_paths

portable_paths.configure()


def emit(value):
    try:
        print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)
    except UnicodeEncodeError:
        # A redirected Windows console may use a legacy code page.
        print(json.dumps(value, ensure_ascii=True, allow_nan=False), flush=True)


def rpc(message, client=None):
    import command_bus

    if not isinstance(message, dict):
        raise ValueError("JSON object required")
    id = message.get("id")
    method = message.get("method", "command.execute")
    params = message.get("params", {})
    if not isinstance(params, dict):
        raise ValueError("JSON-RPC params must be an object")
    if (
        method in ("command.execute", "commands.schema")
        and params.get("command") in ACTIONS
    ):
        if "id" not in message:
            return None
        control = common(client)
        if method == "commands.schema":
            result = control.schema(params["command"])
        else:
            result = control.execute(
                params["command"], params.get("arguments", {}), remote=True
            )
    elif method == "commands.list":
        result = command_bus.manifest()
    elif method == "commands.schema":
        result = next(
            (
                c
                for c in command_bus.manifest()["commands"]
                if c["id"] == params.get("command")
            ),
            None,
        )
        if not result:
            raise ValueError("Unknown command")
    elif method == "command.execute":
        result = (client or Client()).call(
            params.get("command", message.get("command")),
            params.get("arguments", message.get("arguments", {})),
            params.get("request_id", message.get("request_id")),
        )
    else:
        raise ValueError("Unknown JSON control method")
    return {"jsonrpc": "2.0", "id": id, "result": result}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="DNA Workbench — local typed commands; no arbitrary shell execution"
    )
    parser.add_argument("--control", help="Explicit local control.json path")
    sub = parser.add_subparsers(dest="action", required=True)
    for action, description in ACTIONS.items():
        sub.add_parser(action, help=description).add_argument("values", nargs="*")
    listing = sub.add_parser("commands", help="List commands without starting services")
    listing.add_argument("--search", default="")
    schema = sub.add_parser("schema")
    schema.add_argument("command", nargs="?")
    call = sub.add_parser("call")
    call.add_argument("command")
    group = call.add_mutually_exclusive_group()
    group.add_argument("--json", default=None)
    group.add_argument("--args-file")
    call.add_argument("--request-id")
    state = sub.add_parser("state")
    state.add_argument("--person")
    sub.add_parser("ui-state")
    sub.add_parser("json", help="Newline-delimited JSON-RPC on stdin/stdout")
    sub.add_parser("mcp", help="Connect an MCP client to the live suite")
    sub.add_parser("serve", help="Start core loopback service without GUI/WSL/model")
    sub.add_parser(
        "desktop",
        help="Open the native Linux or macOS workspace window",
    )
    sub.add_parser("openapi")
    config = sub.add_parser(
        "mcp-config", help="Print configuration with this SSD Python and script paths"
    )
    config.add_argument("--namespaced", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action in ACTIONS:
            return common(SessionClient(args.control)).cli([args.action, *args.values])
        if args.action == "schema" and (
            args.command is None or args.command in ACTIONS
        ):
            return common().cli(["schema"] + ([args.command] if args.command else []))
        if args.action in ("commands", "schema", "openapi"):
            import command_bus
        if args.action == "commands":
            result = command_bus.manifest()
            result["commands"] = [
                c
                for c in result["commands"]
                if args.search.casefold()
                in (c["id"] + " " + c["description"]).casefold()
            ]
            emit(result)
        elif args.action == "schema":
            match = next(
                (
                    c
                    for c in command_bus.manifest()["commands"]
                    if c["id"] == args.command
                ),
                None,
            )
            if not match:
                raise ValueError("Unknown command")
            emit(match)
        elif args.action == "openapi":
            emit(command_bus.openapi())
        elif args.action == "mcp-config":
            command = [str(Path(__file__).with_name("mcp_dna.py"))]
            if args.control:
                command = [
                    str(Path(__file__).resolve()),
                    "--control",
                    str(Path(args.control).resolve()),
                    "mcp",
                ]
            server = {"command": sys.executable, "args": command}
            if args.namespaced:
                server["env"] = {"DNA_V1_NAMESPACED": "1"}
            emit({"mcpServers": {"dna-workbench": server}})
        elif args.action == "serve":
            import runpy

            sys.argv = [str(Path(__file__).with_name("family.py")), "--headless"]
            runpy.run_path(sys.argv[0], run_name="__main__")
        elif args.action == "desktop":
            import desktop_host

            return desktop_host.main()
        elif args.action == "mcp":
            import mcp_dna

            mcp_dna.main(control=args.control)
        elif args.action == "json":
            client = SessionClient(args.control)
            for line in request_frames(getattr(sys.stdin, "buffer", sys.stdin)):
                message = None
                try:
                    if line is None:
                        raise ValueError("Request too large")
                    message = json.loads(
                        line.decode("utf-8-sig") if isinstance(line, bytes) else line
                    )
                    response = rpc(message, client)
                    if response is not None:
                        emit(response)
                except Exception as error:
                    emit(
                        {
                            "jsonrpc": "2.0",
                            "id": message.get("id")
                            if isinstance(message, dict)
                            else None,
                            "error": {
                                "code": -32602,
                                "message": str(error),
                                "data": {
                                    "code": getattr(error, "code", "INVALID_REQUEST")
                                },
                            },
                        }
                    )
        else:
            client = Client(args.control)
            if args.action == "state":
                emit(
                    client.call(
                        "workspace.snapshot",
                        {"person": args.person} if args.person else {},
                    )
                )
            elif args.action == "ui-state":
                emit(client.call("ui.state"))
            else:
                if args.args_file:
                    with Path(args.args_file).open("rb") as stream:
                        data = stream.read(MAX_REQUEST_BYTES + 1)
                    if len(data) > MAX_REQUEST_BYTES:
                        raise ValueError("Request too large")
                    arguments = json.loads(data.decode("utf-8-sig"))
                else:
                    arguments = json.loads(args.json or "{}")
                emit(client.call(args.command, arguments, args.request_id))
        return 0
    except Exception as error:
        emit(
            {
                "ok": False,
                "error": {
                    "code": getattr(error, "code", "COMMAND_FAILED"),
                    "message": str(error),
                },
            }
        )
        return 1


if __name__ == "__main__":
    from app_control_v1 import prefer_registered_python

    prefer_registered_python("dna_cli", Path(__file__).resolve().parent)
    sys.exit(main())
