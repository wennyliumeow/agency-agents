"""
Pinterest MCP Server — read-only access to boards and pins.

This server exposes Pinterest data to Claude Code via the Model Context Protocol.
It only requests boards:read and pins:read OAuth scopes — no write or delete
tools exist, so Pinterest content can never be modified from within Claude Code
without going outside this server entirely.

Setup: see README.md
"""

import os
import json
import asyncio
import urllib.parse
from typing import Any

import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent, ImageContent

PINTEREST_API_BASE = "https://api.pinterest.com/v5"

# ---------------------------------------------------------------------------
# Pinterest API client (read-only)
# ---------------------------------------------------------------------------

class PinterestClient:
    def __init__(self, access_token: str):
        self._headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{PINTEREST_API_BASE}{path}"
        with httpx.Client(timeout=30) as http:
            r = http.get(url, headers=self._headers, params=params or {})
            r.raise_for_status()
            return r.json()

    def get_profile(self) -> dict:
        return self._get("/user_account")

    def list_boards(self, page_size: int = 25, bookmark: str | None = None) -> dict:
        params: dict = {"page_size": page_size}
        if bookmark:
            params["bookmark"] = bookmark
        return self._get("/boards", params)

    def get_board(self, board_id: str) -> dict:
        return self._get(f"/boards/{board_id}")

    def get_board_pins(
        self,
        board_id: str,
        page_size: int = 25,
        bookmark: str | None = None,
    ) -> dict:
        params: dict = {"page_size": page_size}
        if bookmark:
            params["bookmark"] = bookmark
        return self._get(f"/boards/{board_id}/pins", params)

    def get_pin(self, pin_id: str) -> dict:
        return self._get(f"/pins/{pin_id}")


# ---------------------------------------------------------------------------
# MCP server setup
# ---------------------------------------------------------------------------

server = Server("pinterest")
_client: PinterestClient | None = None


def _get_client() -> PinterestClient:
    global _client
    if _client is None:
        token = os.environ.get("PINTEREST_ACCESS_TOKEN", "").strip()
        if not token:
            raise RuntimeError(
                "PINTEREST_ACCESS_TOKEN environment variable is not set. "
                "Run `python auth.py` to obtain a token, then add it to your "
                "MCP server environment configuration."
            )
        _client = PinterestClient(token)
    return _client


def _fmt(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="pinterest_get_profile",
            description=(
                "Get the authenticated Pinterest user's profile information "
                "(username, follower count, etc.)."
            ),
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        Tool(
            name="pinterest_list_boards",
            description=(
                "List all Pinterest boards belonging to the authenticated user. "
                "Returns board id, name, description, pin count, and privacy setting. "
                "Use the returned bookmark value to paginate through more boards."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "page_size": {
                        "type": "integer",
                        "description": "Number of boards per page (1–250, default 25).",
                        "default": 25,
                    },
                    "bookmark": {
                        "type": "string",
                        "description": "Pagination cursor returned from a previous call.",
                    },
                },
                "required": [],
            },
        ),
        Tool(
            name="pinterest_get_board",
            description="Get details for a single Pinterest board by its ID.",
            inputSchema={
                "type": "object",
                "properties": {
                    "board_id": {
                        "type": "string",
                        "description": "The Pinterest board ID.",
                    }
                },
                "required": ["board_id"],
            },
        ),
        Tool(
            name="pinterest_get_board_pins",
            description=(
                "Get pins from a specific Pinterest board. Returns each pin's "
                "id, title, description, link, dominant colour, and image URLs "
                "(original + resized thumbnails). Paginate using the bookmark. "
                "Claude can then analyse the image URLs visually."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "board_id": {
                        "type": "string",
                        "description": "The Pinterest board ID.",
                    },
                    "page_size": {
                        "type": "integer",
                        "description": "Number of pins per page (1–250, default 25).",
                        "default": 25,
                    },
                    "bookmark": {
                        "type": "string",
                        "description": "Pagination cursor returned from a previous call.",
                    },
                },
                "required": ["board_id"],
            },
        ),
        Tool(
            name="pinterest_get_pin",
            description=(
                "Get full details for a single Pinterest pin by its ID, including "
                "all available image sizes, title, description, dominant colour, "
                "and the source link. Claude can analyse the image URL visually."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "pin_id": {
                        "type": "string",
                        "description": "The Pinterest pin ID.",
                    }
                },
                "required": ["pin_id"],
            },
        ),
    ]


# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------

def _clean_pin(pin: dict) -> dict:
    """Return only the fields useful for analysis, keeping image URLs prominent."""
    media = pin.get("media", {})
    images = media.get("images", {})
    # Prefer the largest available image for analysis
    image_url = None
    for size in ("original", "1200x", "736x", "600x", "400x", "150x150"):
        if size in images:
            image_url = images[size].get("url")
            if image_url:
                break

    return {
        "id": pin.get("id"),
        "title": pin.get("title"),
        "description": pin.get("description"),
        "link": pin.get("link"),
        "dominant_color": pin.get("dominant_color"),
        "image_url": image_url,
        "all_image_sizes": {
            k: v.get("url") for k, v in images.items() if isinstance(v, dict)
        },
        "board_id": pin.get("board_id"),
        "created_at": pin.get("created_at"),
    }


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    client = _get_client()

    if name == "pinterest_get_profile":
        data = client.get_profile()
        return [TextContent(type="text", text=_fmt(data))]

    elif name == "pinterest_list_boards":
        page_size = min(int(arguments.get("page_size", 25)), 250)
        bookmark = arguments.get("bookmark")
        data = client.list_boards(page_size=page_size, bookmark=bookmark)
        return [TextContent(type="text", text=_fmt(data))]

    elif name == "pinterest_get_board":
        board_id = arguments["board_id"]
        data = client.get_board(board_id)
        return [TextContent(type="text", text=_fmt(data))]

    elif name == "pinterest_get_board_pins":
        board_id = arguments["board_id"]
        page_size = min(int(arguments.get("page_size", 25)), 250)
        bookmark = arguments.get("bookmark")
        data = client.get_board_pins(
            board_id, page_size=page_size, bookmark=bookmark
        )
        # Enrich each pin with a clean image_url field
        if "items" in data:
            data["items"] = [_clean_pin(p) for p in data["items"]]
        return [TextContent(type="text", text=_fmt(data))]

    elif name == "pinterest_get_pin":
        pin_id = arguments["pin_id"]
        data = client.get_pin(pin_id)
        return [TextContent(type="text", text=_fmt(_clean_pin(data)))]

    else:
        raise ValueError(f"Unknown tool: {name}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
