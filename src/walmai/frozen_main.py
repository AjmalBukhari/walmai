"""Frozen entry point for the WalmAI desktop .exe (the PyInstaller target).

A PyInstaller-frozen interpreter cannot run ``python -m walmai`` — there is no
module search path, just the bundled executable. So the desktop shell re-launches
*this same exe* with ``--walmai-serve`` to run the API server, and this script
dispatches on that flag:

    WalmAI.exe                      -> desktop shell (orb + tray + window)
    WalmAI.exe --walmai-serve [--port N] -> the API server (serves UI + API)

In a source checkout nothing here runs; ``walmai`` (the CLI) and
``python -m walmai.desktop`` stay the entry points.
"""

from __future__ import annotations

import sys


def serve_port(argv: list[str]) -> int | None:
    """Parse ``--port N`` / ``--port=N`` out of *argv* (None when absent)."""
    for i, arg in enumerate(argv):
        if arg == "--port" and i + 1 < len(argv):
            try:
                return int(argv[i + 1])
            except ValueError:
                return None
        if arg.startswith("--port="):
            try:
                return int(arg.split("=", 1)[1])
            except ValueError:
                return None
    return None


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--walmai-serve" in argv:
        from walmai.serve_cmd import serve

        serve(port=serve_port(argv))
        return
    if "--walmai-mcp" in argv:
        # Stdio MCP server for hosts (OpenCode/Claude Code/Cursor/Codex);
        # ``walmai mcp --print-config`` emits this exact command.
        from walmai import mcp_cmd

        mcp_cmd.serve_stdio()
        return
    from walmai import desktop

    desktop.main(argv)


if __name__ == "__main__":
    main()