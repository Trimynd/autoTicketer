"""OpenAPI 3.0.3 specification & Swagger UI HTML for autoTicketer API."""


def build_openapi_spec(base_url: str = "http://localhost:8000") -> dict:
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "autoTicketer API (CodebaseHQ + Queue + MCP)",
            "version": "0.1.0",
            "description": "Full REST API for CodebaseHQ ticketing, working-hours calculation, local SQLite ticket queue, and MCP-over-HTTP.",
        },
        "servers": [{"url": base_url}],
        "tags": [
            {"name": "System"},
            {"name": "Projects & Metadata"},
            {"name": "Tickets"},
            {"name": "Time & Working Hours"},
            {"name": "Local Queue"},
            {"name": "MCP"},
        ],
        "paths": {
            "/health": {
                "get": {
                    "tags": ["System"],
                    "summary": "Health check",
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/projects": {
                "get": {
                    "tags": ["Projects & Metadata"],
                    "summary": "List CodebaseHQ projects",
                    "responses": {"200": {"description": "Project list"}},
                }
            },
            "/api/projects/{project}/statuses": {
                "get": {
                    "tags": ["Projects & Metadata"],
                    "summary": "List ticket statuses for a project",
                    "parameters": [{"name": "project", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "Status list"}},
                }
            },
            "/api/projects/{project}/priorities": {
                "get": {
                    "tags": ["Projects & Metadata"],
                    "summary": "List ticket priorities for a project",
                    "parameters": [{"name": "project", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "Priority list"}},
                }
            },
            "/api/projects/{project}/categories": {
                "get": {
                    "tags": ["Projects & Metadata"],
                    "summary": "List ticket categories for a project",
                    "parameters": [{"name": "project", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "Category list"}},
                }
            },
            "/api/projects/{project}/assignees": {
                "get": {
                    "tags": ["Projects & Metadata"],
                    "summary": "List project assignees/users",
                    "parameters": [{"name": "project", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "User list"}},
                }
            },
            "/api/projects/{project}/tickets": {
                "get": {
                    "tags": ["Tickets"],
                    "summary": "List or search tickets",
                    "parameters": [
                        {"name": "project", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "query", "in": "query", "schema": {"type": "string", "default": "status:open"}},
                        {"name": "page", "in": "query", "schema": {"type": "integer", "default": 1}},
                    ],
                    "responses": {"200": {"description": "Ticket list"}},
                },
                "post": {
                    "tags": ["Tickets"],
                    "summary": "Create a ticket in CodebaseHQ",
                    "parameters": [{"name": "project", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["summary"],
                                    "properties": {
                                        "summary": {"type": "string"},
                                        "ticket_type": {"type": "string", "enum": ["task", "bug", "enhancement"], "default": "task"},
                                        "priority_id": {"type": "string"},
                                        "status_id": {"type": "string"},
                                        "description": {"type": "string"},
                                        "assignee_id": {"type": "string"},
                                        "category_id": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Created ticket"}},
                },
            },
            "/api/projects/{project}/tickets/{ticket_id}/notes": {
                "get": {
                    "tags": ["Tickets"],
                    "summary": "Get notes for a ticket",
                    "parameters": [
                        {"name": "project", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "ticket_id", "in": "path", "required": True, "schema": {"type": "integer"}},
                    ],
                    "responses": {"200": {"description": "Ticket notes"}},
                },
                "post": {
                    "tags": ["Tickets"],
                    "summary": "Update, reopen, or close a ticket (and optionally log minutes)",
                    "parameters": [
                        {"name": "project", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "ticket_id", "in": "path", "required": True, "schema": {"type": "integer"}},
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "content": {"type": "string"},
                                        "status_id": {"type": "string"},
                                        "priority_id": {"type": "string"},
                                        "assignee_id": {"type": "string"},
                                        "minutes": {"type": "integer"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Note created"}},
                },
            },
            "/api/projects/{project}/time-sessions": {
                "get": {
                    "tags": ["Time & Working Hours"],
                    "summary": "List time sessions",
                    "parameters": [
                        {"name": "project", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "period", "in": "query", "schema": {"type": "string", "enum": ["day", "week", "month", "all"], "default": "month"}},
                        {"name": "user_id", "in": "query", "schema": {"type": "string"}},
                        {"name": "from", "in": "query", "schema": {"type": "string"}},
                        {"name": "to", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "Time sessions"}},
                },
                "post": {
                    "tags": ["Time & Working Hours"],
                    "summary": "Log a time session",
                    "parameters": [{"name": "project", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["summary", "minutes"],
                                    "properties": {
                                        "summary": {"type": "string"},
                                        "minutes": {"type": "integer"},
                                        "session_date": {"type": "string", "example": "2026-12-25"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Time session logged"}},
                },
            },
            "/api/projects/{project}/time-sessions/{session_id}": {
                "delete": {
                    "tags": ["Time & Working Hours"],
                    "summary": "Delete a time session",
                    "parameters": [
                        {"name": "project", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "session_id", "in": "path", "required": True, "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "Deleted"}},
                }
            },
            "/api/projects/{project}/working-hours": {
                "get": {
                    "tags": ["Time & Working Hours"],
                    "summary": "Calculate total and per-user working hours",
                    "parameters": [
                        {"name": "project", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "period", "in": "query", "schema": {"type": "string", "enum": ["day", "week", "month", "all"], "default": "month"}},
                        {"name": "user_id", "in": "query", "schema": {"type": "string"}},
                        {"name": "from", "in": "query", "schema": {"type": "string"}},
                        {"name": "to", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "Working hours summary"}},
                }
            },
            "/api/queue": {
                "get": {
                    "tags": ["Local Queue"],
                    "summary": "List queued tickets in tickets.db",
                    "parameters": [
                        {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["pending", "approved", "created", "failed"]}}
                    ],
                    "responses": {"200": {"description": "Queued tickets"}},
                },
                "post": {
                    "tags": ["Local Queue"],
                    "summary": "Add a ticket to tickets.db (pending)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["summary"],
                                    "properties": {
                                        "summary": {"type": "string"},
                                        "description": {"type": "string"},
                                        "type": {"type": "string", "enum": ["bug", "enhancement", "task"], "default": "task"},
                                        "priority": {"type": "string", "enum": ["critical", "high", "normal", "low"], "default": "normal"},
                                        "assignee": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Queued"}},
                },
            },
            "/api/queue/approve": {
                "post": {
                    "tags": ["Local Queue"],
                    "summary": "Approve pending/failed tickets in tickets.db",
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"ids": {"type": "array", "items": {"type": "integer"}}},
                                }
                            }
                        }
                    },
                    "responses": {"200": {"description": "Approved count"}},
                }
            },
            "/api/queue/sync": {
                "post": {
                    "tags": ["Local Queue"],
                    "summary": "Sync approved tickets to CodebaseHQ",
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "project": {"type": "string"},
                                        "dry_run": {"type": "boolean", "default": False},
                                    },
                                }
                            }
                        }
                    },
                    "responses": {"200": {"description": "Sync results"}},
                }
            },
            "/mcp": {
                "post": {
                    "tags": ["MCP"],
                    "summary": "MCP JSON-RPC 2.0 endpoint (initialize, tools/list, tools/call)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["jsonrpc", "method"],
                                    "properties": {
                                        "jsonrpc": {"type": "string", "example": "2.0"},
                                        "id": {"type": "integer", "example": 1},
                                        "method": {"type": "string", "example": "tools/list"},
                                        "params": {"type": "object"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "JSON-RPC response"}},
                }
            },
        },
    }


SWAGGER_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>autoTicketer API — Swagger UI</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    SwaggerUIBundle({ url: '/openapi.json', dom_id: '#swagger-ui' });
  </script>
</body>
</html>
"""
