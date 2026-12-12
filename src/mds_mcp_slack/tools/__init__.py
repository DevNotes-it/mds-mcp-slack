"""Tool registration for mds-mcp-slack."""

from mcp.server.mcpserver import MCPServer

from ..app import App
from . import channels, read, search, state_tools, whats_new, whoami

MODULES = (whoami, channels, read, search, whats_new, state_tools)


def register_all(server: MCPServer, app: App) -> None:
    for module in MODULES:
        module.register(server, app)
