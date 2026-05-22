# Pinterest MCP Integration

Connect Claude Code to your Pinterest boards and pins — **read-only**. Claude can list boards, browse pins, and analyse images (style, colour, material, texture) directly in conversation. It stores results to Notion via the Notion MCP. It **cannot** delete or modify any Pinterest content.

---

## How it works

```
Pinterest API (read-only)
        ↓
  Pinterest MCP server   ←── Claude Code calls tools in conversation
        ↓
Claude analyses image URLs with built-in vision (no extra cost)
        ↓
  Notion MCP saves results to your Notion workspace
```

---

## Step 1 — Create a Pinterest App

1. Go to [developers.pinterest.com](https://developers.pinterest.com) and log in.
2. Click **My apps → Create app**.
3. Fill in a name (e.g. "Claude Code"), description, and website URL (can be `http://localhost`).
4. Under **Redirect URIs**, add exactly: `http://localhost:8888/callback`
5. Under **Permissions**, enable: `boards:read`, `pins:read`
6. Save. Copy your **App ID** (Client ID) and **App Secret** (Client Secret).

---

## Step 2 — Install dependencies

```bash
cd integrations/pinterest
pip install -r requirements.txt
```

---

## Step 3 — Obtain your access token

```bash
export PINTEREST_CLIENT_ID="your_app_id"
export PINTEREST_CLIENT_SECRET="your_app_secret"

python auth.py
```

This opens your browser → you click **Allow** → the script captures the token and saves it to `integrations/pinterest/.env`.

> The token is valid for 30 days. Run `python auth.py` again when it expires.

---

## Step 4 — Add to Claude Code MCP config

Open (or create) `~/.claude/claude_desktop_config.json` and add the `pinterest` entry:

```json
{
  "mcpServers": {
    "pinterest": {
      "command": "python",
      "args": ["/absolute/path/to/agency-agents/integrations/pinterest/server.py"],
      "env": {
        "PINTEREST_ACCESS_TOKEN": "paste_your_token_here"
      }
    }
  }
}
```

Replace `/absolute/path/to/agency-agents` with the actual path on your machine.  
Replace `paste_your_token_here` with the token from the `.env` file.

Restart Claude Code after saving.

---

## Available tools

| Tool | What it does |
|------|-------------|
| `pinterest_get_profile` | Your Pinterest username, follower count, etc. |
| `pinterest_list_boards` | List all your boards (name, pin count, privacy) |
| `pinterest_get_board` | Details for one board by ID |
| `pinterest_get_board_pins` | All pins in a board with image URLs |
| `pinterest_get_pin` | Full details for one pin including all image sizes |

**There are no write or delete tools.** The server only requests `boards:read` and `pins:read` OAuth scopes. Pinterest content is safe.

---

## Example workflows

### Browse all boards
> "List all my Pinterest boards."

### Analyse a board's visual style
> "Get the pins from my 'Home Decor' board and analyse their overall colour palette, materials, and aesthetic style."

Claude will call `pinterest_list_boards` → `pinterest_get_board_pins`, then visually analyse each image URL.

### Save analysis to Notion
> "Analyse my 'Fashion' board and save a style report to my Notion."

Claude will analyse the pins and then call the Notion MCP to create a page with the results.

### Deep-dive on a single pin
> "Tell me the material, texture, colour, and mood of this pin: [pin ID]."

---

## Safety rules

- **Read-only scopes**: The Pinterest App only has `boards:read` and `pins:read`. Even if Claude tried to modify something, the API would reject it.
- **No write tools in the MCP**: The server exposes zero write/delete tools. There is no code path that could alter your Pinterest data.
- **You control the token**: The access token is stored in your local config. Revoke it anytime at [pinterest.com/settings/security](https://pinterest.com/settings/security).
