from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from typing import Optional
from pathlib import Path
import hmac
import os
import sqlite3

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
configured_db_path = Path(os.environ.get("ECA_DB_PATH", "./database.db")).expanduser()
DB_PATH = configured_db_path if configured_db_path.is_absolute() else BACKEND_DIR / configured_db_path
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
ADMIN_TOKEN = os.environ.get("ECA_ADMIN_TOKEN", "").strip()
MAX_CNIC_FIELD_CHARS = 2_500_000
MAX_REQUEST_BYTES = int(os.environ.get("ECA_MAX_REQUEST_BYTES", str(16 * 1024 * 1024)))

configured_origins = os.environ.get("ALLOWED_ORIGINS")
if configured_origins is None:
    ALLOWED_ORIGINS = [
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ]
else:
    ALLOWED_ORIGINS = [origin.strip().rstrip("/") for origin in configured_origins.split(",") if origin.strip()]
if "*" in ALLOWED_ORIGINS:
    raise RuntimeError("ALLOWED_ORIGINS must list explicit origins; wildcard CORS is disabled")

app = FastAPI(title="Expert Consulting and Accounts API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)


def require_admin_token(request: Request):
    if not ADMIN_TOKEN:
        return
    authorization = request.headers.get("authorization", "")
    supplied_token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
    supplied_token = supplied_token or request.headers.get("x-api-key", "").strip()
    if not supplied_token or not hmac.compare_digest(supplied_token, ADMIN_TOKEN):
        raise HTTPException(
            status_code=401,
            detail="Valid consultant API token required",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_BYTES:
                return JSONResponse(status_code=413, content={"detail": "Request body exceeds the configured size limit"})
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})
    return await call_next(request)


class Client(BaseModel):
    id: Optional[int] = None
    name: str
    cnic: str = ""
    cnic_front: str = Field(default="", max_length=MAX_CNIC_FIELD_CHARS)
    cnic_back: str = Field(default="", max_length=MAX_CNIC_FIELD_CHARS)
    phone: str = ""
    service: str = ""
    status: str = "Docs Pending"
    fee: float = 0
    paid: float = 0
    note: str = ""
    updatedAt: str = ""


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                cnic TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                service TEXT DEFAULT '',
                status TEXT DEFAULT 'Docs Pending',
                fee REAL DEFAULT 0,
                paid REAL DEFAULT 0,
                note TEXT DEFAULT '',
                updatedAt TEXT DEFAULT ''
            )
        """)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(clients)")}
        if "cnic_front" not in columns:
            conn.execute("ALTER TABLE clients ADD COLUMN cnic_front TEXT DEFAULT ''")
        if "cnic_back" not in columns:
            conn.execute("ALTER TABLE clients ADD COLUMN cnic_back TEXT DEFAULT ''")
        conn.commit()


def row_to_client(row):
    return {key: row[key] for key in row.keys()}


def upsert_client(conn: sqlite3.Connection, client: dict):
    if not client.get("id"):
        client["id"] = None
    conn.execute("""
        INSERT INTO clients (id, name, cnic, cnic_front, cnic_back, phone, service, status, fee, paid, note, updatedAt)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            name=excluded.name,
            cnic=excluded.cnic,
            cnic_front=excluded.cnic_front,
            cnic_back=excluded.cnic_back,
            phone=excluded.phone,
            service=excluded.service,
            status=excluded.status,
            fee=excluded.fee,
            paid=excluded.paid,
            note=excluded.note,
            updatedAt=excluded.updatedAt
    """, (
        client.get("id"), client.get("name", ""), client.get("cnic", ""),
        client.get("cnic_front", ""), client.get("cnic_back", ""),
        client.get("phone", ""), client.get("service", ""), client.get("status", "Docs Pending"),
        client.get("fee", 0), client.get("paid", 0), client.get("note", ""),
        client.get("updatedAt", "")
    ))


init_db()


@app.get("/api/health")
def health():
    return {"status": "ok", "database": "SQLite Connected"}


@app.get("/api/clients", dependencies=[Depends(require_admin_token)])
def get_clients():
    with connect() as conn:
        rows = conn.execute("SELECT * FROM clients ORDER BY rowid DESC").fetchall()
    return [row_to_client(row) for row in rows]


@app.post("/api/clients", status_code=201, dependencies=[Depends(require_admin_token)])
def create_client(client: Client):
    data = client.model_dump()
    with connect() as conn:
        if data.get("id"):
            upsert_client(conn, data)
            conn.commit()
            row = conn.execute("SELECT * FROM clients WHERE id = ?", (data["id"],)).fetchone()
        else:
            cur = conn.execute("""
                INSERT INTO clients (name, cnic, cnic_front, cnic_back, phone, service, status, fee, paid, note, updatedAt)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (data["name"], data["cnic"], data["cnic_front"], data["cnic_back"], data["phone"], data["service"], data["status"], data["fee"], data["paid"], data["note"], data["updatedAt"]))
            conn.commit()
            row = conn.execute("SELECT * FROM clients WHERE id = ?", (cur.lastrowid,)).fetchone()
    return row_to_client(row)


@app.put("/api/clients/{client_id}", dependencies=[Depends(require_admin_token)])
def update_client(client_id: int, client: Client):
    data = client.model_dump()
    data["id"] = client_id
    with connect() as conn:
        row = conn.execute("SELECT id FROM clients WHERE id = ?", (client_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Client not found")
        upsert_client(conn, data)
        conn.commit()
        updated = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
    return row_to_client(updated)


@app.delete("/api/clients/{client_id}", dependencies=[Depends(require_admin_token)])
def delete_client(client_id: int):
    with connect() as conn:
        result = conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
        conn.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Client not found")
    return {"deleted": True, "id": client_id}


@app.post("/api/clients/sync", dependencies=[Depends(require_admin_token)])
def sync_clients(clients: list[Client]):
    with connect() as conn:
        for client in clients:
            upsert_client(conn, client.model_dump())
        conn.commit()
        rows = conn.execute("SELECT * FROM clients ORDER BY rowid DESC").fetchall()
    return [row_to_client(row) for row in rows]


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html")


@app.get("/{filename}")
def static_files(filename: str):
    path = (ROOT / filename).resolve()
    if ROOT in path.parents and path.is_file():
        return FileResponse(path)
    raise HTTPException(status_code=404, detail="Not found")
