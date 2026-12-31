"""Task API — a to-do list backend with an AI triage endpoint (FlyRank Backend AI track, A17).

Run it:  uvicorn main:app --reload
Docs:    http://localhost:8000/docs
"""
from typing import Literal, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

import db
from src.routes.triage import router as triage_router

db.init_db()  # create tasks.db, the table, and the 3 example tasks if needed

app = FastAPI(
    title="Task API",
    version="1.0",
    description=(
        "A tiny to-do list API with full **CRUD** (Create, Read, Update, Delete).\n\n"
        "Tasks are stored in a **SQLite** database (`tasks.db`), so they survive restarts."
    ),
)


# ---------- Shapes of the data (used for validation and for the docs) ----------

class Task(BaseModel):
    id: int = Field(examples=[1])
    title: str = Field(examples=["Buy milk"])
    done: bool = Field(examples=[False])
    created_at: Optional[str] = Field(default=None, examples=["2026-12-31T06:30:00Z"])
    updated_at: Optional[str] = Field(default=None, examples=["2026-12-31T06:45:00Z"])


class TaskCreate(BaseModel):
    """What a client sends to create a task."""
    title: Optional[str] = Field(default=None, examples=["Buy milk"])


class TaskUpdate(BaseModel):
    """What a client sends to change a task. Send title, done, or both."""
    title: Optional[str] = Field(default=None, examples=["Buy oat milk"])
    done: Optional[bool] = Field(default=None, examples=[True])


class ErrorMessage(BaseModel):
    error: str = Field(examples=["Task 99 not found"])


NOT_FOUND = {404: {"model": ErrorMessage, "description": "No task with that id"}}
BAD_REQUEST = {400: {"model": ErrorMessage, "description": "Invalid or missing fields"}}


app.include_router(triage_router)


# ---------- Helpers ----------

def error(status: int, message: str) -> JSONResponse:
    """Return an error as JSON: {"error": "..."} with the right status code."""
    return JSONResponse(status_code=status, content={"error": message})


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc: RequestValidationError):
    """FastAPI normally answers 422 for a malformed body. The assignment asks for
    400 Bad Request with a JSON error, so we translate it here."""
    first = exc.errors()[0]
    if first["type"] == "json_invalid":
        return error(400, "Request body must be valid JSON")
    field = ".".join(str(part) for part in first["loc"] if part != "body") or "body"
    return error(400, f"Invalid request: '{field}' {first['msg'].lower()}")


# ---------- Endpoints ----------

@app.get("/", tags=["Info"], summary="Describe the API")
def root():
    """Returns the API's name, version and its main endpoints."""
    return {"name": "Task API", "version": "1.0", "endpoints": ["/tasks"]}


@app.get("/health", tags=["Info"], summary="Health check")
def health():
    """Tells monitoring tools the server is alive."""
    return {"status": "ok"}


@app.get("/tasks", tags=["Tasks"], summary="List tasks (search, filter, sort)",
         response_model=list[Task])
def list_tasks(done: Optional[bool] = None, search: Optional[str] = None,
               sort: Literal["id", "title"] = "id"):
    """Read: returns every task. All filtering is done by SQL in the database.

    Optional query parameters:
    - `done=true` / `done=false`: only finished / unfinished tasks (SQL `WHERE`)
    - `search=milk`: only tasks whose title contains the word (SQL `LIKE`)
    - `sort=title`: alphabetical order instead of by id (SQL `ORDER BY`)
    """
    return db.list_tasks(done=done, search=search, sort=sort)


@app.get("/tasks/{task_id}", tags=["Tasks"], summary="Get one task",
         response_model=Task, responses=NOT_FOUND)
def get_task(task_id: int):
    """Read: returns one task by its id, or **404** if it does not exist."""
    task = db.get_task(task_id)
    if task is None:
        return error(404, f"Task {task_id} not found")
    return task


@app.post("/tasks", tags=["Tasks"], summary="Create a task", status_code=201,
          response_model=Task, responses=BAD_REQUEST)
def create_task(body: TaskCreate):
    """Create: adds a new task (**201**). `title` is required and cannot be empty (**400**)."""
    if body.title is None or not body.title.strip():
        return error(400, "Field 'title' is required and cannot be empty")
    return db.create_task(body.title.strip())


@app.put("/tasks/{task_id}", tags=["Tasks"], summary="Update a task",
         response_model=Task, responses={**BAD_REQUEST, **NOT_FOUND})
def update_task(task_id: int, body: TaskUpdate):
    """Update: changes a task's `title` and/or `done` flag."""
    if db.get_task(task_id) is None:
        return error(404, f"Task {task_id} not found")
    if body.title is None and body.done is None:
        return error(400, "Send at least one field to update: 'title' or 'done'")
    if body.title is not None and not body.title.strip():
        return error(400, "Field 'title' cannot be empty")
    title = body.title.strip() if body.title is not None else None
    return db.update_task(task_id, title=title, done=body.done)


@app.delete("/tasks/{task_id}", tags=["Tasks"], summary="Delete a task",
            status_code=204, response_class=Response, responses=NOT_FOUND)
def delete_task(task_id: int):
    """Delete: removes a task. Success returns **204** with an empty body."""
    if not db.delete_task(task_id):
        return error(404, f"Task {task_id} not found")
    return Response(status_code=204)


@app.get("/stats", tags=["Extras"], summary="Task statistics")
def stats():
    """Counts tasks with SQL `COUNT()` and `SUM()`: total, done and still open."""
    return db.stats()


@app.post("/reset", tags=["Extras"], summary="Restore the 3 example tasks")
def reset():
    """Throws away all changes and puts back the 3 example tasks. Handy for demos."""
    db.reset()
    return {"message": "Tasks reset to the 3 examples", "tasks": db.list_tasks()}


# ---------- Docs tweak ----------
# FastAPI documents a 422 error on every endpoint by default. This API answers
# 400 instead (see bad_request above), so we remove 422 from the Swagger page.

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi
    schema = get_openapi(title=app.title, version=app.version,
                         description=app.description, routes=app.routes)
    for path in schema["paths"].values():
        for operation in path.values():
            operation.get("responses", {}).pop("422", None)
    for name in ("HTTPValidationError", "ValidationError"):
        schema.get("components", {}).get("schemas", {}).pop(name, None)
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi
