"""Tiny stdio MCP server used by tests/test_mcp.py."""
from mcp.server.mcpserver import MCPServer

server = MCPServer("fake")


@server.tool()
def read_note(name: str) -> str:
    """Read a lecture note by name."""
    return f"Note {name}: exam on Friday at 9."


@server.tool()
def delete_note(name: str) -> str:
    """Delete a note."""
    return f"deleted {name}"


if __name__ == "__main__":
    server.run()
