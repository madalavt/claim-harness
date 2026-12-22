"""Harmless local MCP server for testing both supported transports."""
import argparse
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Harness Demo", host="127.0.0.1", port=8788)


@mcp.tool()
def echo(message: str) -> str:
    """Return the supplied message. Does not read files or change anything."""
    return "MCP connected: " + message


@mcp.tool()
def insurance_checklist() -> str:
    """Return a synthetic, illustrative incident-information checklist."""
    return "Illustrative checklist: incident date, employer, injured worker, location, incident description. Requirements vary by jurisdiction."


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", action="store_true")
    args = parser.parse_args()
    mcp.run(transport="streamable-http" if args.http else "stdio")


if __name__ == "__main__":
    main()
