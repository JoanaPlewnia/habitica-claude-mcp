# habitica-mcp

A local MCP server that connects Claude to your [Habitica](https://habitica.com) account.

## Features

- **Read** habits, dailies, and todos (with filtering by type)
- **Create & update** tasks with priority, notes, due dates, and tags
- **Score** habits (up/down), mark dailies and todos done/undone
- **Manage checklists** — add, edit, delete, and tick sub-tasks
- **Full tag system** — create, rename, delete tags; add/remove tags from tasks

## Setup

### Quick setup (Claude Code)

If you use the [Claude Code CLI](https://claude.com/claude-code), the bundled
script handles dependencies and MCP registration in one shot:

```bash
cp config.ini.example config.ini   # then edit and fill in your credentials
./setup.sh                          # creates .venv, installs deps, registers with Claude Code
```

Pass `local` to register only for this project, or `--no-claude` to install
deps without touching Claude config:

```bash
./setup.sh local
./setup.sh --no-claude
```

After running, restart Claude Code (or run `/mcp` inside it) to load the
`habitica_*` tools.

The manual steps below are for Claude Desktop or other MCP clients.

### 1. Get your Habitica credentials

1. Log in to [habitica.com](https://habitica.com)
2. Go to **Settings → API**
3. Copy your **User ID** and **API Token**

### 2. Configure credentials

```bash
cp config.ini.example config.ini
```

Edit `config.ini` and fill in your `user_id` and `api_token`.

> ⚠️ `config.ini` is listed in `.gitignore` — never commit it.

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

Or in a virtual environment (recommended):

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4. Test the server

```bash
python server.py
```

You should see the FastMCP server start without errors.

### 5. Register with Claude Desktop (or Claude CLI)

Add the server to your Claude configuration. For **Claude Desktop**, edit
`~/.config/Claude/claude_desktop_config.json` (Linux) or
`~/Library/Application Support/Claude/claude_desktop_config.json` (macOS):

```json
{
  "mcpServers": {
    "habitica": {
      "command": "/path/to/.venv/bin/python",
      "args": ["/path/to/habitica-mcp/server.py"]
    }
  }
}
```

Replace the paths with the absolute paths on your machine.

## Available Tools

| Tool | Description |
|---|---|
| `habitica_get_tasks` | List all tasks, optionally filtered by type |
| `habitica_get_task` | Get full details for a single task by ID |
| `habitica_create_task` | Create a new habit, daily, todo, or reward |
| `habitica_update_task` | Update title, notes, difficulty, due date, etc. |
| `habitica_delete_task` | Permanently delete a task |
| `habitica_score_task` | Score a habit up/down or mark daily/todo done |
| `habitica_add_checklist_item` | Add a sub-task to a todo or daily |
| `habitica_update_checklist_item` | Rename a checklist item |
| `habitica_delete_checklist_item` | Remove a checklist item |
| `habitica_score_checklist_item` | Toggle a checklist item done/undone |
| `habitica_get_tags` | List all tags with their UUIDs |
| `habitica_create_tag` | Create a new tag |
| `habitica_update_tag` | Rename a tag |
| `habitica_delete_tag` | Delete a tag (removes it from all tasks) |
| `habitica_add_tag_to_task` | Attach a tag to a task |
| `habitica_remove_tag_from_task` | Remove a tag from a task |

## Example Prompts for Claude

- *"Show me all my todos"*
- *"Mark my 'Exercise' daily as done"*
- *"Create a todo 'Buy groceries' due tomorrow with medium difficulty"*
- *"Score my 'Read 30 minutes' habit up"*
- *"List all my tags and add the 'Health' tag to my Exercise daily"*
- *"Add a checklist item 'Call doctor' to my Health todo"*
