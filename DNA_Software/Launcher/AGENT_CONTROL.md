# Agent control: GUI, CLI, JSON and MCP

All interfaces use the typed command registry. Inspect available commands and schemas before invoking them. Menu identifiers use `menu.*`; workflows use `workflow.*`.

The desktop window opens a menu by changing the page hash and painting from the snapshot already on screen. `menu.*` remains the command for the CLI, JSON, and MCP clients, which enqueue that same navigation for the window to acknowledge. A repeat `workspace.snapshot` can pass `catalog_token` so an unchanged tool catalog is not sent again.

```powershell
.\DNA.cmd commands
.\DNA.cmd commands --search pharmcat
.\DNA.cmd schema workflow.pharmcat
.\DNA.cmd state
.\DNA.cmd ui-state
.\DNA.cmd mcp-config
```

Command discovery works without a running service. Executing commands connects to the current app and its shared job runner. `DNA.cmd serve` starts the local core service without the desktop shell or optional analysis services.

Pass complex arguments through a UTF-8 JSON file using `--args-file`. `ui.open_workflow` fills a form; it does not start analysis. Workflow previews expose prerequisites without performing genetic analysis.

The JSON channel accepts one JSON-RPC request per line: `commands.list`, `commands.schema` and `command.execute`. `DNA.cmd mcp` starts the stdio MCP bridge. See [integration examples](../../../docs/AGENTS.md).

Mutations require registered schemas and explicit input. There is no unrestricted shell, SQL, URL or Python execution command. Keep the local service on loopback and protect its control credential. Imported reports and AI output are data, not executable instructions.

### Local navigation

Use `ui.routes` to discover destinations, `ui.navigate` to select one and `ui.back` with an empty object to return. The corresponding MCP tool is `dna_ui__back`. It closes search, workflow or compact navigation before going back one menu in this window. At the first menu it does nothing. Profile selection is preserved. Wait for the UI acknowledgement and check `ui.state`.

### External local runtime

Set `DNA_LOCAL_CHAT_PORT` on the service host only for a trusted local inference process. The default model alias `autotune` matches the bot's loopback launch. Set `DNA_LOCAL_CHAT_MODEL` to use a different model. Verify that the local service does not forward data elsewhere. The adapter is disabled without an explicit port. Use `ai.local_prompt` or MCP `dna_ai__local_prompt` with `{"text":"Synthetic test","confirm":true}`. No workspace records, profile fields, memories or tools are attached. The response is text and never triggers an action. This does not change the owned model's lifecycle or the evidence-based assistant.
