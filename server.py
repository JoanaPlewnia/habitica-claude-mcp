#!/usr/bin/env python3
"""
habitica_mcp — MCP Server for Habitica (https://habitica.com)

Provides tools to read and manage Habits, Dailies, and To-Dos, interact with
the tagging system, score tasks, and manage checklist items (sub-tasks).

Authentication is loaded from config.ini in the same directory as this file.
Copy config.ini.example to config.ini and fill in your credentials.
"""

import configparser
import json
import sys
from enum import Enum
from pathlib import Path
from typing import Any, Optional

import httpx
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

API_BASE_URL = "https://habitica.com/api/v3"
CONFIG_FILE = Path(__file__).parent / "config.ini"

# ---------------------------------------------------------------------------
# Configuration loading — fail loudly at startup if credentials are missing
# ---------------------------------------------------------------------------

def _load_config() -> tuple[str, str, str]:
    """Load and validate Habitica credentials from config.ini."""
    if not CONFIG_FILE.exists():
        print(
            f"ERROR: config.ini not found at {CONFIG_FILE}\n"
            "Copy config.ini.example to config.ini and fill in your credentials.",
            file=sys.stderr,
        )
        sys.exit(1)

    cfg = configparser.ConfigParser()
    cfg.read(CONFIG_FILE)

    try:
        user_id = cfg["habitica"]["user_id"].strip()
        api_token = cfg["habitica"]["api_token"].strip()
        client_id = cfg["habitica"].get("client_id", "habitica-mcp:joana-researcher").strip()
    except KeyError as e:
        print(
            f"ERROR: Missing key {e} in config.ini [habitica] section.\n"
            "Required keys: user_id, api_token",
            file=sys.stderr,
        )
        sys.exit(1)

    if not user_id or not api_token:
        print("ERROR: user_id and api_token must not be empty in config.ini.", file=sys.stderr)
        sys.exit(1)

    return user_id, api_token, client_id


USER_ID, API_TOKEN, CLIENT_ID = _load_config()

AUTH_HEADERS = {
    "x-api-user": USER_ID,
    "x-api-key": API_TOKEN,
    "x-client": CLIENT_ID,
    "Content-Type": "application/json",
}

# ---------------------------------------------------------------------------
# MCP server init
# ---------------------------------------------------------------------------

mcp = FastMCP("habitica_mcp")

# ---------------------------------------------------------------------------
# Shared infrastructure
# ---------------------------------------------------------------------------

async def _api(
    method: str,
    path: str,
    *,
    params: dict | None = None,
    body: dict | None = None,
) -> dict[str, Any]:
    """Central HTTP helper. Raises httpx.HTTPStatusError on bad status codes."""
    url = f"{API_BASE_URL}/{path.lstrip('/')}"
    async with httpx.AsyncClient(headers=AUTH_HEADERS, timeout=30.0) as client:
        response = await client.request(
            method,
            url,
            params=params,
            json=body,
        )
        response.raise_for_status()
        return response.json()


def _err(e: Exception) -> str:
    """Format API errors into actionable messages for Claude."""
    if isinstance(e, httpx.HTTPStatusError):
        status = e.response.status_code
        try:
            detail = e.response.json().get("message", "")
        except Exception:
            detail = ""
        msg = {
            400: "Bad request — check that all required fields are correctly formatted.",
            401: "Authentication failed — check user_id and api_token in config.ini.",
            403: "Permission denied — you don't have access to this resource.",
            404: "Resource not found — double-check the task or tag ID.",
            429: "Rate limit exceeded — wait a moment before retrying.",
        }.get(status, f"API error (HTTP {status})")
        return f"Error: {msg}" + (f" Detail: {detail}" if detail else "")
    if isinstance(e, httpx.TimeoutException):
        return "Error: Request timed out. Please try again."
    return f"Error: Unexpected error — {type(e).__name__}: {e}"


# ---------------------------------------------------------------------------
# Enums & shared Pydantic config
# ---------------------------------------------------------------------------

class TaskType(str, Enum):
    HABIT = "habit"
    DAILY = "daily"
    TODO = "todo"
    REWARD = "reward"


class ScoreDirection(str, Enum):
    UP = "up"
    DOWN = "down"


class TaskPriority(str, Enum):
    TRIVIAL = "0.1"
    EASY = "1"
    MEDIUM = "1.5"
    HARD = "2"


_BASE_CFG = ConfigDict(str_strip_whitespace=True, validate_assignment=True, extra="forbid")

# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------

class GetTasksInput(BaseModel):
    model_config = _BASE_CFG
    type: Optional[TaskType] = Field(
        default=None,
        description=(
            "Filter by task type: 'habit', 'daily', 'todo', or 'reward'. "
            "Omit to retrieve all task types."
        ),
    )


class GetTaskInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(
        ...,
        description="The UUID of the task to retrieve (e.g. 'a1b2c3d4-...').",
        min_length=1,
    )


class CreateTaskInput(BaseModel):
    model_config = _BASE_CFG
    type: TaskType = Field(
        ...,
        description="Task type: 'habit', 'daily', 'todo', or 'reward'.",
    )
    text: str = Field(
        ...,
        description="The title/name of the task.",
        min_length=1,
        max_length=500,
    )
    notes: Optional[str] = Field(
        default=None,
        description="Additional notes or description for the task.",
        max_length=2000,
    )
    priority: Optional[TaskPriority] = Field(
        default=None,
        description="Difficulty: '0.1' (trivial), '1' (easy), '1.5' (medium), '2' (hard). Default is easy.",
    )
    tags: Optional[list[str]] = Field(
        default=None,
        description="List of tag UUIDs to attach to the task on creation.",
    )
    date: Optional[str] = Field(
        default=None,
        description="Due date for todos, ISO 8601 format (e.g. '2025-12-31'). Only used for type='todo'.",
    )
    up: Optional[bool] = Field(
        default=None,
        description="For habits: allow scoring upward (+). Defaults to true.",
    )
    down: Optional[bool] = Field(
        default=None,
        description="For habits: allow scoring downward (−). Defaults to true.",
    )
    frequency: Optional[str] = Field(
        default=None,
        description="For habits: 'daily' or 'weekly'. Controls value decay speed.",
    )


class UpdateTaskInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the task to update.", min_length=1)
    text: Optional[str] = Field(default=None, description="New title/name.", max_length=500)
    notes: Optional[str] = Field(default=None, description="New notes.", max_length=2000)
    priority: Optional[TaskPriority] = Field(default=None, description="New difficulty.")
    date: Optional[str] = Field(default=None, description="New due date (ISO 8601), for todos.")
    up: Optional[bool] = Field(default=None, description="For habits: allow upward scoring.")
    down: Optional[bool] = Field(default=None, description="For habits: allow downward scoring.")
    frequency: Optional[str] = Field(default=None, description="For habits: 'daily' or 'weekly'.")


class DeleteTaskInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the task to delete.", min_length=1)


class ScoreTaskInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(
        ...,
        description="UUID of the task to score.",
        min_length=1,
    )
    direction: ScoreDirection = Field(
        ...,
        description=(
            "Scoring direction: 'up' or 'down'. "
            "For habits: up = positive reinforcement, down = negative. "
            "For dailies and todos: 'up' marks them complete, 'down' marks incomplete."
        ),
    )


class AddChecklistItemInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the parent task (todo or daily).", min_length=1)
    text: str = Field(..., description="Text of the new checklist item.", min_length=1, max_length=500)


class UpdateChecklistItemInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the parent task.", min_length=1)
    item_id: str = Field(..., description="UUID of the checklist item to update.", min_length=1)
    text: str = Field(..., description="New text for the checklist item.", min_length=1, max_length=500)


class DeleteChecklistItemInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the parent task.", min_length=1)
    item_id: str = Field(..., description="UUID of the checklist item to delete.", min_length=1)


class ScoreChecklistItemInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the parent task.", min_length=1)
    item_id: str = Field(
        ...,
        description="UUID of the checklist item to mark as done/undone. Toggles its completion state.",
        min_length=1,
    )


class GetTagsInput(BaseModel):
    model_config = _BASE_CFG
    # No params needed — returns all tags for the user


class CreateTagInput(BaseModel):
    model_config = _BASE_CFG
    name: str = Field(..., description="Name for the new tag.", min_length=1, max_length=200)


class UpdateTagInput(BaseModel):
    model_config = _BASE_CFG
    tag_id: str = Field(..., description="UUID of the tag to rename.", min_length=1)
    name: str = Field(..., description="New name for the tag.", min_length=1, max_length=200)


class DeleteTagInput(BaseModel):
    model_config = _BASE_CFG
    tag_id: str = Field(..., description="UUID of the tag to delete.", min_length=1)


class AddTagToTaskInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the task.", min_length=1)
    tag_id: str = Field(..., description="UUID of the tag to add to the task.", min_length=1)


class RemoveTagFromTaskInput(BaseModel):
    model_config = _BASE_CFG
    task_id: str = Field(..., description="UUID of the task.", min_length=1)
    tag_id: str = Field(..., description="UUID of the tag to remove from the task.", min_length=1)


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _fmt_task(task: dict) -> str:
    """Format a single task as a readable Markdown block."""
    lines: list[str] = []
    task_type = task.get("type", "?")
    emoji = {"habit": "🔁", "daily": "📅", "todo": "✅", "reward": "🎁"}.get(task_type, "•")
    lines.append(f"### {emoji} {task.get('text', '(no title)')} `{task.get('id', '')}`")

    if task.get("notes"):
        lines.append(f"*{task['notes']}*")

    priority_labels = {"0.1": "Trivial", "1": "Easy", "1.5": "Medium", "2": "Hard"}
    priority = str(task.get("priority", "1"))
    lines.append(f"- **Type**: {task_type}  |  **Difficulty**: {priority_labels.get(priority, priority)}")

    if task_type == "habit":
        up = "✓" if task.get("up", True) else "✗"
        down = "✓" if task.get("down", True) else "✗"
        lines.append(f"- **Scoring**: Up {up}  |  Down {down}  |  Counter up: {task.get('counterUp', 0)}  |  Counter down: {task.get('counterDown', 0)}")

    if task_type == "daily":
        due = "✅ Due today" if task.get("isDue") else "⏭ Not due today"
        completed = " (completed)" if task.get("completed") else ""
        lines.append(f"- **Status**: {due}{completed}  |  Streak: {task.get('streak', 0)}")

    if task_type == "todo":
        completed = "✅ Completed" if task.get("completed") else "⬜ Incomplete"
        date = task.get("date", "")
        lines.append(f"- **Status**: {completed}" + (f"  |  Due: {date[:10]}" if date else ""))

    tags = task.get("tags", [])
    if tags:
        lines.append(f"- **Tags**: {', '.join(tags)}")

    checklist = task.get("checklist", [])
    if checklist:
        lines.append(f"- **Checklist** ({sum(1 for i in checklist if i.get('completed'))}/{len(checklist)} done):")
        for item in checklist:
            mark = "☑" if item.get("completed") else "☐"
            lines.append(f"  - {mark} {item.get('text', '')} `{item.get('id', '')}`")

    return "\n".join(lines)


def _fmt_tag(tag: dict) -> str:
    return f"- **{tag.get('name', '(unnamed)')}** `{tag.get('id', '')}`"


# ---------------------------------------------------------------------------
# Tools — Tasks (Read)
# ---------------------------------------------------------------------------

@mcp.tool(
    name="habitica_get_tasks",
    annotations={
        "title": "Get Habitica Tasks",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_get_tasks(params: GetTasksInput) -> str:
    """Retrieve all tasks for the authenticated Habitica user, optionally filtered by type.

    Returns a formatted list of tasks including their IDs, status, difficulty,
    tags, and checklist items. Use this to explore what tasks exist before
    scoring, updating, or tagging them.

    Args:
        params (GetTasksInput):
            - type (Optional[str]): Filter by 'habit', 'daily', 'todo', or 'reward'.
              Omit to get all tasks.

    Returns:
        str: Markdown-formatted list of tasks with IDs, status and details.
             Each task shows its UUID (needed for scoring, editing, tagging).

    Examples:
        - "Show me all my todos" → type='todo'
        - "List my habits" → type='habit'
        - "What dailies do I have?" → type='daily'
        - "Show everything" → omit type
    """
    try:
        query_params = {}
        if params.type:
            query_params["type"] = params.type.value
        data = await _api("GET", "/tasks/user", params=query_params or None)
        tasks: list[dict] = data.get("data", [])
        if not tasks:
            label = params.type.value if params.type else "tasks"
            return f"No {label} found."

        type_label = params.type.value.capitalize() + "s" if params.type else "Tasks"
        lines = [f"## Habitica {type_label} ({len(tasks)} total)\n"]
        for task in tasks:
            lines.append(_fmt_task(task))
            lines.append("")
        return "\n".join(lines)
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_get_task",
    annotations={
        "title": "Get Single Habitica Task",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_get_task(params: GetTaskInput) -> str:
    """Retrieve full details for a single Habitica task by its UUID.

    Use this when you already know the task ID and want complete details,
    including all checklist items and tag IDs.

    Args:
        params (GetTaskInput):
            - task_id (str): UUID of the task (e.g. 'a1b2c3d4-e5f6-...')

    Returns:
        str: Markdown-formatted task details, or an error message.
    """
    try:
        data = await _api("GET", f"/tasks/{params.task_id}")
        task = data.get("data", {})
        return f"## Task Details\n\n{_fmt_task(task)}"
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Tools — Tasks (Write)
# ---------------------------------------------------------------------------

@mcp.tool(
    name="habitica_create_task",
    annotations={
        "title": "Create Habitica Task",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_create_task(params: CreateTaskInput) -> str:
    """Create a new Habitica task (habit, daily, todo, or reward).

    Args:
        params (CreateTaskInput):
            - type (str): REQUIRED. 'habit', 'daily', 'todo', or 'reward'.
            - text (str): REQUIRED. Title of the task.
            - notes (Optional[str]): Description/notes.
            - priority (Optional[str]): '0.1', '1', '1.5', or '2' (trivial→hard).
            - tags (Optional[list[str]]): List of tag UUIDs to attach.
            - date (Optional[str]): Due date for todos (ISO 8601, e.g. '2025-12-31').
            - up (Optional[bool]): For habits — allow upward scoring.
            - down (Optional[bool]): For habits — allow downward scoring.
            - frequency (Optional[str]): For habits — 'daily' or 'weekly'.

    Returns:
        str: Confirmation with the new task's UUID, or an error message.
    """
    try:
        body: dict[str, Any] = {
            "type": params.type.value,
            "text": params.text,
        }
        if params.notes is not None:
            body["notes"] = params.notes
        if params.priority is not None:
            body["priority"] = float(params.priority.value)
        if params.tags is not None:
            body["tags"] = params.tags
        if params.date is not None:
            body["date"] = params.date
        if params.up is not None:
            body["up"] = params.up
        if params.down is not None:
            body["down"] = params.down
        if params.frequency is not None:
            body["frequency"] = params.frequency

        data = await _api("POST", "/tasks/user", body=body)
        task = data.get("data", {})
        return (
            f"✅ Task created successfully!\n\n"
            f"**Title**: {task.get('text')}\n"
            f"**Type**: {task.get('type')}\n"
            f"**ID**: `{task.get('id')}`\n\n"
            f"Use this ID to score, update, or tag the task."
        )
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_update_task",
    annotations={
        "title": "Update Habitica Task",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_update_task(params: UpdateTaskInput) -> str:
    """Update properties of an existing Habitica task.

    Only the fields you provide will be updated — omitted fields stay unchanged.

    Args:
        params (UpdateTaskInput):
            - task_id (str): REQUIRED. UUID of the task to update.
            - text (Optional[str]): New title.
            - notes (Optional[str]): New notes.
            - priority (Optional[str]): New difficulty ('0.1', '1', '1.5', '2').
            - date (Optional[str]): New due date for todos (ISO 8601).
            - up (Optional[bool]): For habits — allow upward scoring.
            - down (Optional[bool]): For habits — allow downward scoring.
            - frequency (Optional[str]): For habits — 'daily' or 'weekly'.

    Returns:
        str: Confirmation with updated task details, or an error message.
    """
    try:
        body: dict[str, Any] = {}
        if params.text is not None:
            body["text"] = params.text
        if params.notes is not None:
            body["notes"] = params.notes
        if params.priority is not None:
            body["priority"] = float(params.priority.value)
        if params.date is not None:
            body["date"] = params.date
        if params.up is not None:
            body["up"] = params.up
        if params.down is not None:
            body["down"] = params.down
        if params.frequency is not None:
            body["frequency"] = params.frequency

        if not body:
            return "Nothing to update — please provide at least one field to change."

        data = await _api("PUT", f"/tasks/{params.task_id}", body=body)
        task = data.get("data", {})
        return f"✅ Task updated.\n\n{_fmt_task(task)}"
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_delete_task",
    annotations={
        "title": "Delete Habitica Task",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_delete_task(params: DeleteTaskInput) -> str:
    """Permanently delete a Habitica task. This action cannot be undone.

    Args:
        params (DeleteTaskInput):
            - task_id (str): UUID of the task to delete.

    Returns:
        str: Confirmation message, or an error message.
    """
    try:
        await _api("DELETE", f"/tasks/{params.task_id}")
        return f"🗑️ Task `{params.task_id}` has been permanently deleted."
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Tools — Scoring
# ---------------------------------------------------------------------------

@mcp.tool(
    name="habitica_score_task",
    annotations={
        "title": "Score a Habitica Task",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_score_task(params: ScoreTaskInput) -> str:
    """Score a Habitica task up or down. Works for habits, dailies, and todos.

    - **Habits**: 'up' = positive click (+), 'down' = negative click (−).
    - **Dailies**: 'up' = mark as complete, 'down' = mark as incomplete.
    - **Todos**: 'up' = mark as complete, 'down' = mark as incomplete.

    Scoring affects your character's HP, XP, and gold based on task difficulty and value.

    Args:
        params (ScoreTaskInput):
            - task_id (str): UUID of the task to score.
            - direction (str): 'up' or 'down'.

    Returns:
        str: Summary of scoring result including XP/gold/HP changes, or an error.
    """
    try:
        data = await _api("POST", f"/tasks/{params.task_id}/score/{params.direction.value}")
        result = data.get("data", {})

        delta = result.get("delta", 0)
        exp = result.get("exp", 0)
        gp = result.get("gp", 0)
        hp = result.get("hp", 0)
        lvl = result.get("lvl", 0)

        direction_label = "⬆ Scored up" if params.direction == ScoreDirection.UP else "⬇ Scored down"
        return (
            f"{direction_label} task `{params.task_id}`\n\n"
            f"**Character stats after scoring:**\n"
            f"- XP: {exp:.1f}  |  Gold: {gp:.2f}  |  HP: {hp:.1f}  |  Level: {lvl}\n"
            f"- Task value delta: {delta:+.4f}"
        )
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Tools — Checklist items
# ---------------------------------------------------------------------------

@mcp.tool(
    name="habitica_add_checklist_item",
    annotations={
        "title": "Add Checklist Item to Task",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_add_checklist_item(params: AddChecklistItemInput) -> str:
    """Add a new checklist item (sub-task) to a Habitica todo or daily.

    Args:
        params (AddChecklistItemInput):
            - task_id (str): UUID of the parent task.
            - text (str): Text for the new checklist item.

    Returns:
        str: Updated task with all checklist items, or an error message.
    """
    try:
        body = {"text": params.text}
        data = await _api("POST", f"/tasks/{params.task_id}/checklist", body=body)
        task = data.get("data", {})
        checklist = task.get("checklist", [])
        new_item = checklist[-1] if checklist else {}
        return (
            f"✅ Checklist item added.\n"
            f"**Text**: {new_item.get('text')}\n"
            f"**Item ID**: `{new_item.get('id')}`\n"
            f"**Total checklist items**: {len(checklist)}"
        )
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_update_checklist_item",
    annotations={
        "title": "Update Checklist Item Text",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_update_checklist_item(params: UpdateChecklistItemInput) -> str:
    """Update the text of an existing checklist item on a Habitica task.

    Args:
        params (UpdateChecklistItemInput):
            - task_id (str): UUID of the parent task.
            - item_id (str): UUID of the checklist item to update.
            - text (str): New text for the checklist item.

    Returns:
        str: Confirmation message, or an error message.
    """
    try:
        body = {"text": params.text}
        await _api("PUT", f"/tasks/{params.task_id}/checklist/{params.item_id}", body=body)
        return f"✅ Checklist item `{params.item_id}` updated to: \"{params.text}\""
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_delete_checklist_item",
    annotations={
        "title": "Delete Checklist Item",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_delete_checklist_item(params: DeleteChecklistItemInput) -> str:
    """Delete a checklist item (sub-task) from a Habitica task. This cannot be undone.

    Args:
        params (DeleteChecklistItemInput):
            - task_id (str): UUID of the parent task.
            - item_id (str): UUID of the checklist item to delete.

    Returns:
        str: Confirmation message, or an error message.
    """
    try:
        await _api("DELETE", f"/tasks/{params.task_id}/checklist/{params.item_id}")
        return f"🗑️ Checklist item `{params.item_id}` deleted from task `{params.task_id}`."
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_score_checklist_item",
    annotations={
        "title": "Toggle Checklist Item Done/Undone",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_score_checklist_item(params: ScoreChecklistItemInput) -> str:
    """Toggle a checklist item's completion state (done ↔ undone).

    Calling this on a completed item marks it incomplete, and vice versa.
    This does NOT score the parent task — use habitica_score_task for that.

    Args:
        params (ScoreChecklistItemInput):
            - task_id (str): UUID of the parent task.
            - item_id (str): UUID of the checklist item to toggle.

    Returns:
        str: Updated checklist summary showing the new completion state.
    """
    try:
        data = await _api("POST", f"/tasks/{params.task_id}/checklist/{params.item_id}/score")
        task = data.get("data", {})
        checklist = task.get("checklist", [])
        item = next((i for i in checklist if i.get("id") == params.item_id), None)
        state = "☑ done" if item and item.get("completed") else "☐ undone"
        done_count = sum(1 for i in checklist if i.get("completed"))
        return (
            f"✅ Checklist item toggled — now **{state}**.\n"
            f"Progress: {done_count}/{len(checklist)} items complete."
        )
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Tools — Tags
# ---------------------------------------------------------------------------

@mcp.tool(
    name="habitica_get_tags",
    annotations={
        "title": "Get All Habitica Tags",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_get_tags(params: GetTagsInput) -> str:
    """Retrieve all tags for the authenticated Habitica user.

    Tags are identified by UUID. Use this to look up tag IDs before adding
    them to tasks or before renaming/deleting a tag.

    Args:
        params (GetTagsInput): No parameters required.

    Returns:
        str: Markdown list of all tags with their names and UUIDs.
    """
    try:
        data = await _api("GET", "/tags")
        tags: list[dict] = data.get("data", [])
        if not tags:
            return "No tags found. Create one with habitica_create_tag."
        lines = [f"## Habitica Tags ({len(tags)} total)\n"]
        for tag in tags:
            lines.append(_fmt_tag(tag))
        return "\n".join(lines)
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_create_tag",
    annotations={
        "title": "Create Habitica Tag",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_create_tag(params: CreateTagInput) -> str:
    """Create a new tag in Habitica.

    After creation, use the returned tag UUID to add it to tasks via
    habitica_add_tag_to_task.

    Args:
        params (CreateTagInput):
            - name (str): Name for the new tag.

    Returns:
        str: Confirmation with the new tag's UUID, or an error message.
    """
    try:
        data = await _api("POST", "/tags", body={"name": params.name})
        tag = data.get("data", {})
        return (
            f"🏷️ Tag created!\n"
            f"**Name**: {tag.get('name')}\n"
            f"**ID**: `{tag.get('id')}`"
        )
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_update_tag",
    annotations={
        "title": "Rename Habitica Tag",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_update_tag(params: UpdateTagInput) -> str:
    """Rename an existing Habitica tag.

    This renames the tag everywhere it's used — all tasks with this tag
    will reflect the new name automatically.

    Args:
        params (UpdateTagInput):
            - tag_id (str): UUID of the tag to rename.
            - name (str): New name for the tag.

    Returns:
        str: Confirmation message, or an error message.
    """
    try:
        data = await _api("PUT", f"/tags/{params.tag_id}", body={"name": params.name})
        tag = data.get("data", {})
        return f"🏷️ Tag `{params.tag_id}` renamed to **{tag.get('name', params.name)}**."
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_delete_tag",
    annotations={
        "title": "Delete Habitica Tag",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def habitica_delete_tag(params: DeleteTagInput) -> str:
    """Permanently delete a Habitica tag and remove it from all tasks.

    This cannot be undone. The tag will be removed from every task it was
    attached to. Tasks themselves are not deleted.

    Args:
        params (DeleteTagInput):
            - tag_id (str): UUID of the tag to delete.

    Returns:
        str: Confirmation message, or an error message.
    """
    try:
        await _api("DELETE", f"/tags/{params.tag_id}")
        return (
            f"🗑️ Tag `{params.tag_id}` deleted.\n"
            "It has been removed from all associated tasks."
        )
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_add_tag_to_task",
    annotations={
        "title": "Add Tag to Task",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_add_tag_to_task(params: AddTagToTaskInput) -> str:
    """Add an existing tag to a Habitica task.

    Both the task and tag must already exist. Use habitica_get_tags to find
    tag UUIDs, and habitica_get_tasks to find task UUIDs.

    Args:
        params (AddTagToTaskInput):
            - task_id (str): UUID of the task.
            - tag_id (str): UUID of the tag to add.

    Returns:
        str: Confirmation message, or an error message.
    """
    try:
        await _api("POST", f"/tasks/{params.task_id}/tags/{params.tag_id}")
        return f"🏷️ Tag `{params.tag_id}` added to task `{params.task_id}`."
    except Exception as e:
        return _err(e)


@mcp.tool(
    name="habitica_remove_tag_from_task",
    annotations={
        "title": "Remove Tag from Task",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def habitica_remove_tag_from_task(params: RemoveTagFromTaskInput) -> str:
    """Remove a tag from a Habitica task. The tag and task both remain intact.

    Args:
        params (RemoveTagFromTaskInput):
            - task_id (str): UUID of the task.
            - tag_id (str): UUID of the tag to remove.

    Returns:
        str: Confirmation message, or an error message.
    """
    try:
        await _api("DELETE", f"/tasks/{params.task_id}/tags/{params.tag_id}")
        return f"🏷️ Tag `{params.tag_id}` removed from task `{params.task_id}`."
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run()
