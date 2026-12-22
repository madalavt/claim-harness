"""Conversation-owned Strands desktop/browser tools, isolated from the web server.

The helper process owns the synchronous Playwright loop and desktop consent flag.
It is reused across turns, and closed on deletion, disable, or server shutdown.
"""
from __future__ import annotations

import asyncio
import base64
import ctypes
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import threading


def concise_schema(value):
    """Keep every validation rule/reference; remove repeated field documentation only."""
    if isinstance(value, dict):
        return {key: ({name: concise_schema(schema) for name, schema in item.items()}
                      if key in {"properties", "$defs", "definitions", "patternProperties", "dependentSchemas"}
                      else concise_schema(item))
                for key, item in value.items() if key not in {"title", "description"}}
    if isinstance(value, list):
        return [concise_schema(item) for item in value]
    return value


def permissions(request=False):
    if sys.platform != "darwin":
        return {"accessibility": True, "screen_recording": True, "ocr": bool(shutil.which("tesseract"))}
    import Quartz
    from Foundation import NSBundle
    services = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    services.AXIsProcessTrusted.restype = ctypes.c_bool
    if request:
        import objc
        from Foundation import NSDictionary
        options = NSDictionary.dictionaryWithObject_forKey_(True, "AXTrustedCheckOptionPrompt")
        services.AXIsProcessTrustedWithOptions.argtypes = [ctypes.c_void_p]
        services.AXIsProcessTrustedWithOptions.restype = ctypes.c_bool
        services.AXIsProcessTrustedWithOptions(objc.pyobjc_id(options))
        Quartz.CGRequestScreenCaptureAccess()
        subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"], check=True)
    return {"accessibility": bool(services.AXIsProcessTrusted()),
            "screen_recording": bool(Quartz.CGPreflightScreenCaptureAccess()),
            "ocr": bool(shutil.which("tesseract")), "python": str(Path(sys.executable).resolve()),
            "app": str(NSBundle.mainBundle().bundlePath())}


class LocalTools:
    def __init__(self):
        self.clients = {}
        self.lock = threading.Lock()

    def tools(self, session_id, config):
        flags = tuple(config.get(name, False) for name in ("browser", "computer"))
        if not any(flags):
            return []
        from mcp import StdioServerParameters, stdio_client
        from strands.tools.mcp import MCPClient
        with self.lock:
            existing = self.clients.get(session_id)
            if existing and existing[0] != flags:
                existing[1].__exit__(None, None, None)
                del self.clients[session_id]
                existing = None
            if not existing:
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", session_id):
                    raise ValueError("Invalid local conversation identifier")
                data = Path(os.environ.get("HARNESS_DATA_DIR", str(Path(__file__).parent / ".data")))
                work = (data / "local-automation" / session_id).resolve()
                work.mkdir(parents=True, exist_ok=True, mode=0o700)
                env = {**os.environ, "STRANDS_BROWSER_USER_DATA_DIR": str(work / "profile"),
                       "STRANDS_BROWSER_SCREENSHOTS_DIR": str(work / "screenshots")}
                args = [str(Path(__file__).resolve()), "--serve"]
                args += ["--" + name for name, enabled in zip(("browser", "computer"), flags) if enabled]
                params = StdioServerParameters(command=sys.executable, args=args, env=env, cwd=str(work))
                client = MCPClient(lambda: stdio_client(params), prefix="local", startup_timeout=60)
                try:
                    client.__enter__()
                except Exception:
                    raise ValueError("Local automation could not start. Check the local tool installation and server logs.") from None
                self.clients[session_id] = (flags, client)
            else:
                client = existing[1]
            result = []
            cursor = None
            while True:
                page = client.list_tools_sync(pagination_token=cursor)
                for tool in page:
                    if tool.tool_name == "local_browser":
                        tool.mcp_tool.inputSchema = concise_schema(tool.mcp_tool.inputSchema)
                result.extend(page)
                cursor = page.pagination_token
                if not cursor:
                    return result

    def close(self, session_id=None):
        with self.lock:
            for key in [session_id] if session_id else list(self.clients):
                entry = self.clients.pop(key, None)
                if entry:
                    entry[1].__exit__(None, None, None)


def serve():
    from concurrent.futures import ThreadPoolExecutor
    from mcp.server.fastmcp import FastMCP
    from mcp.types import CallToolResult, ImageContent, TextContent
    mcp = FastMCP("Local Strands automation")
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="local-automation")
    browser = None

    def result(value):
        content = []
        for block in value.get("content", []):
            if "image" in block:
                image = block["image"]
                content.append(ImageContent(type="image", mimeType="image/" + image["format"],
                    data=base64.b64encode(image["source"]["bytes"]).decode()))
            elif "text" in block:
                content.append(TextContent(type="text", text=str(block["text"])))
            elif "json" in block:
                content.append(TextContent(type="text", text=json.dumps(block["json"])))
        return CallToolResult(content=content, isError=value.get("status") == "error")

    async def run(function, *args):
        return result(await asyncio.wrap_future(executor.submit(function, *args)))

    if "--browser" in sys.argv:
        from strands_tools.browser.browser import BrowserInput

        def browser_call(data):
            nonlocal browser
            if browser is None:
                from strands_tools.browser import LocalChromiumBrowser
                browser = LocalChromiumBrowser(launch_options={"headless": False},
                    context_options={"viewport": {"width": 1440, "height": 900}})
                # This dedicated thread already owns its loop. Upstream nest_asyncio.apply()
                # patches every loop globally and stalls the MCP server on Python 3.14.
                browser._nest_asyncio_applied = True
            response = browser.browser(browser_input=data)
            action = data.action
            if action.type == "close" and response.get("status") == "success":
                browser._started = False
            if response.get("status") == "success" and action.type in {
                "init_session", "navigate", "click", "type", "press_key", "new_tab", "switch_tab"
            }:
                page = browser.get_session_page(action.session_name)
                if page:
                    browser._execute_async(page.bring_to_front())
            return response

        async def local_browser(browser_input: BrowserInput) -> CallToolResult:
            """Operate this conversation's visible LOCAL Chromium browser. Initialize a named
            session first and reuse it on follow-ups. This is separate from personal Chrome
            and cloud browsers. Prefer this tool for websites; ask before submitting changes.
            """
            return await run(browser_call, browser_input)

        local_browser.__annotations__ = {"browser_input": BrowserInput, "return": CallToolResult}
        mcp.add_tool(local_browser, name="browser", structured_output=False)

    if "--computer" in sys.argv:
        # Explicit Settings opt-in authorizes this tool. Never set this in the web server:
        # the upstream terminal consent prompt cannot work inside a graphical harness.
        os.environ["BYPASS_TOOL_CONSENT"] = "true"
        from strands_tools.use_computer import use_computer, focus_application

        def computer_call(arguments):
            action = arguments.get("action")
            app_name = arguments.get("app_name")
            # Upstream interpolates app_name into AppleScript. Reject script delimiters.
            if app_name is not None and not re.fullmatch(r"[\w .+()/\-]{1,200}", app_name):
                raise ValueError("Use an application name or path without quotes or control characters.")
            access = permissions()
            if action == "analyze_screen":
                if not access["screen_recording"]:
                    raise ValueError("Enable Screen Recording for Harness/Python in macOS System Settings, then restart Harness.")
                if not access["ocr"]:
                    raise ValueError("Tesseract OCR is missing. Install tesseract to analyze the desktop.")
            elif action not in {"mouse_position", "screen_size"}:
                if not access["accessibility"]:
                    raise ValueError("Enable Accessibility for Harness/Python in macOS System Settings, then restart Harness.")
                if action not in {"open_app", "close_app", "move_mouse"}:
                    app = arguments.get("app_name")
                    if not app or not focus_application(app, timeout=3):
                        raise ValueError("Desktop action refused: provide an app_name that can be focused.")
                    if sys.platform == "darwin":
                        from AppKit import NSWorkspace
                        front = NSWorkspace.sharedWorkspace().frontmostApplication()
                        expected = Path(app).name.removesuffix(".app").casefold()
                        if front is None or front.localizedName().casefold() != expected:
                            raise ValueError("Desktop action refused: target app is not in the foreground. Use its exact application name.")
            return use_computer(**arguments)

        # Preserve the official Strands parameter schema rather than duplicating it.
        import inspect
        async def local_computer(**arguments):
            return await run(computer_call, arguments)
        local_computer.__signature__ = inspect.signature(use_computer).replace(return_annotation=CallToolResult)
        local_computer.__doc__ = use_computer.__doc__
        mcp.add_tool(local_computer, name="use_computer", structured_output=False)

    try:
        mcp.run(transport="stdio")
    finally:
        if browser is not None:
            executor.submit(browser._cleanup).result(timeout=10)
        executor.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    if "--permissions" in sys.argv:
        print(json.dumps(permissions("--request" in sys.argv)))
    else:
        serve()
