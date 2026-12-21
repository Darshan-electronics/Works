# JARVIS MCP Time Server

JARVIS includes a separate local Model Context Protocol (MCP) time server.

## Server process

The server uses the MCP Python SDK and communicates over standard input/output. JARVIS starts it as a subprocess through the MCP client; no TCP port, external account, or API key is required.

Manual launch (for MCP Inspector or another MCP host):

```bash
cd ~/Works/Darshan-JARVIS-2.0
.venv/bin/python -m app.mcp_servers.time_server
```

The process speaks MCP over stdio. Its standard output is reserved for protocol messages; do not add print statements to the server.

## Tools

- `current_time()`: current local time, date, timezone abbreviation and UTC offset.
- `current_date()`: current local date and weekday.
- `date_diff(start_date, end_date)`: signed and absolute day difference between two `YYYY-MM-DD` dates.
- `time_in_timezone(timezone_name)`: current time in an IANA timezone such as `Asia/Kolkata`.
- `date_after(start_date, days)`: add or subtract a signed number of days from an ISO date.

## Ollama integration

For each local Ollama chat turn, JARVIS launches the stdio server, discovers its tool schemas, and advertises them to Ollama under names prefixed with `mcp_time__`. Only names discovered from this server are dispatched through MCP.

The separate built-in `get_current_time()` function remains available if the MCP SDK or server process cannot be started.
