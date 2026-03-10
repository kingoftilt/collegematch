"""
CollegeMatch — FastAPI бэкенд
Запуск локально: uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

from fastapi import FastAPI, HTTPException, Depends, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from typing import Optional, List, Dict
import sqlite3, os, uuid, shutil, hashlib, secrets, json
from datetime import datetime

app = FastAPI(title="CollegeMatch API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads", exist_ok=True)
os.makedirs("static",  exist_ok=True)

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
app.mount("/static",  StaticFiles(directory="static"),  name="static")

DATABASE = "collegematch.db"


# ─────────────────────────────────────────
# БД
# ─────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()

    # Пользователи
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            login       TEXT UNIQUE NOT NULL,
            password    TEXT NOT NULL,          -- sha256 хэш
            token       TEXT UNIQUE,            -- сессионный токен
            name        TEXT DEFAULT '',
            age         INTEGER DEFAULT 0,
            gender      TEXT DEFAULT '',
            looking_for TEXT DEFAULT '',
            group_name  TEXT DEFAULT '',
            bio         TEXT DEFAULT '',
            photo1      TEXT DEFAULT '',
            photo2      TEXT DEFAULT '',
            photo3      TEXT DEFAULT '',
            telegram    TEXT DEFAULT '',
            is_active   INTEGER DEFAULT 1,
            onboarded   INTEGER DEFAULT 0,      -- заполнил анкету?
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Реакции
    c.execute("""
        CREATE TABLE IF NOT EXISTS reactions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            from_user   INTEGER NOT NULL,
            to_user     INTEGER NOT NULL,
            reaction    TEXT NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (from_user) REFERENCES users(id),
            FOREIGN KEY (to_user)   REFERENCES users(id),
            UNIQUE(from_user, to_user)
        )
    """)

    # Мэтчи
    c.execute("""
        CREATE TABLE IF NOT EXISTS matches (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user1       INTEGER NOT NULL,
            user2       INTEGER NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user1) REFERENCES users(id),
            FOREIGN KEY (user2) REFERENCES users(id)
        )
    """)

    # Сообщения чата
    c.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id    INTEGER NOT NULL,
            from_user   INTEGER NOT NULL,
            text        TEXT NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (match_id) REFERENCES matches(id),
            FOREIGN KEY (from_user) REFERENCES users(id)
        )
    """)

    conn.commit()
    conn.close()


init_db()


# ─────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────

def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()

def make_token() -> str:
    return secrets.token_hex(32)

def get_user_by_token(token: str, db: sqlite3.Connection):
    if not token:
        return None
    return db.execute("SELECT * FROM users WHERE token = ?", (token,)).fetchone()

def require_auth(token: str, db: sqlite3.Connection):
    user = get_user_by_token(token, db)
    if not user:
        raise HTTPException(status_code=401, detail="Не авторизован")
    return user


# ─────────────────────────────────────────
# СХЕМЫ
# ─────────────────────────────────────────

class RegisterIn(BaseModel):
    login: str
    password: str

class LoginIn(BaseModel):
    login: str
    password: str

class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None
    looking_for: Optional[str] = None
    group_name: Optional[str] = None
    bio: Optional[str] = None
    telegram: Optional[str] = None
    is_active: Optional[int] = None
    onboarded: Optional[int] = None

class ReactionIn(BaseModel):
    token: str
    to_user: int
    reaction: str  # 'like' | 'dislike'

class SendMessage(BaseModel):
    token: str
    match_id: int
    text: str


# ─────────────────────────────────────────
# АВТОРИЗАЦИЯ
# ─────────────────────────────────────────

@app.post("/auth/register")
def register(data: RegisterIn, db: sqlite3.Connection = Depends(get_db)):
    """Регистрация нового пользователя."""
    login = data.login.strip().lower()
    if len(login) < 3:
        raise HTTPException(400, "Логин минимум 3 символа")
    if len(data.password) < 4:
        raise HTTPException(400, "Пароль минимум 4 символа")

    existing = db.execute("SELECT id FROM users WHERE login = ?", (login,)).fetchone()
    if existing:
        raise HTTPException(409, "Логин уже занят")

    token = make_token()
    db.execute(
        "INSERT INTO users (login, password, token) VALUES (?,?,?)",
        (login, hash_pw(data.password), token)
    )
    db.commit()
    user = db.execute("SELECT * FROM users WHERE login = ?", (login,)).fetchone()
    return {"token": token, "user_id": user["id"], "onboarded": False}


@app.post("/auth/login")
def login(data: LoginIn, db: sqlite3.Connection = Depends(get_db)):
    """Вход по логину и паролю."""
    login = data.login.strip().lower()
    user = db.execute(
        "SELECT * FROM users WHERE login = ? AND password = ?",
        (login, hash_pw(data.password))
    ).fetchone()
    if not user:
        raise HTTPException(401, "Неверный логин или пароль")

    # Обновляем токен при каждом входе
    token = make_token()
    db.execute("UPDATE users SET token = ? WHERE id = ?", (token, user["id"]))
    db.commit()
    return {"token": token, "user_id": user["id"], "onboarded": bool(user["onboarded"])}


# ─────────────────────────────────────────
# ПРОФИЛЬ
# ─────────────────────────────────────────

@app.get("/me")
def get_me(token: str, db: sqlite3.Connection = Depends(get_db)):
    """Возвращает данные текущего пользователя."""
    user = require_auth(token, db)
    return dict(user)


@app.patch("/me")
def update_me(token: str, data: ProfileUpdate, db: sqlite3.Connection = Depends(get_db)):
    """Обновляет поля профиля."""
    user = require_auth(token, db)
    updates = {k: v for k, v in data.dict().items() if v is not None}
    if not updates:
        return {"message": "Нечего обновлять"}
    sql = "UPDATE users SET " + ", ".join(f"{k}=?" for k in updates) + " WHERE id=?"
    db.execute(sql, list(updates.values()) + [user["id"]])
    db.commit()
    return {"message": "Профиль обновлён"}


@app.post("/me/photo/{slot}")
async def upload_photo(slot: int, token: str, file: UploadFile = File(...),
                       db: sqlite3.Connection = Depends(get_db)):
    """Загружает фото в слот 1, 2 или 3."""
    if slot not in [1, 2, 3]:
        raise HTTPException(400, "Слот: 1, 2 или 3")
    user = require_auth(token, db)
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ["jpg", "jpeg", "png", "webp", "gif"]:
        raise HTTPException(400, "Только jpg/png/webp")
    fname = f"{uuid.uuid4()}.{ext}"
    fpath = f"uploads/{fname}"
    with open(fpath, "wb") as f:
        shutil.copyfileobj(file.file, f)
    db.execute(f"UPDATE users SET photo{slot}=? WHERE id=?", (f"/uploads/{fname}", user["id"]))
    db.commit()
    return {"url": f"/uploads/{fname}"}


# ─────────────────────────────────────────
# ПРОСМОТР АНКЕТ
# ─────────────────────────────────────────

@app.get("/browse")
def browse(token: str, gender_filter: str = "any", db: sqlite3.Connection = Depends(get_db)):
    """
    Алгоритм:
    1. Сначала те, кто лайкнул текущего пользователя
    2. Затем случайные
    Исключает уже просмотренных и незаполнившх анкету.
    """
    me = require_auth(token, db)
    gf = ""
    if gender_filter in ("male", "female"):
        gf = f"AND u.gender = '{gender_filter}'"

    rows = db.execute(f"""
        SELECT u.id, u.name, u.age, u.gender, u.group_name, u.bio,
               u.photo1, u.photo2, u.photo3, u.telegram,
               CASE WHEN r_in.from_user IS NOT NULL THEN 1 ELSE 0 END AS liked_me
        FROM users u
        LEFT JOIN reactions r_in
            ON r_in.from_user = u.id AND r_in.to_user = ? AND r_in.reaction = 'like'
        WHERE u.id != ?
          AND u.is_active = 1
          AND u.onboarded = 1
          {gf}
          AND u.id NOT IN (
              SELECT to_user FROM reactions WHERE from_user = ?
          )
        ORDER BY liked_me DESC, RANDOM()
        LIMIT 30
    """, (me["id"], me["id"], me["id"])).fetchall()

    return [dict(r) for r in rows]


# ─────────────────────────────────────────
# РЕАКЦИИ И МЭТЧИ
# ─────────────────────────────────────────

@app.post("/react")
def react(data: ReactionIn, db: sqlite3.Connection = Depends(get_db)):
    """Лайк или дизлайк. При взаимном лайке создаёт мэтч."""
    me = require_auth(data.token, db)

    try:
        db.execute(
            "INSERT INTO reactions (from_user, to_user, reaction) VALUES (?,?,?)",
            (me["id"], data.to_user, data.reaction)
        )
        db.commit()
    except sqlite3.IntegrityError:
        pass  # реакция уже есть — игнорируем

    is_match = False
    match_id = None

    if data.reaction == "like":
        mutual = db.execute(
            "SELECT id FROM reactions WHERE from_user=? AND to_user=? AND reaction='like'",
            (data.to_user, me["id"])
        ).fetchone()

        if mutual:
            existing = db.execute(
                "SELECT id FROM matches WHERE (user1=? AND user2=?) OR (user1=? AND user2=?)",
                (me["id"], data.to_user, data.to_user, me["id"])
            ).fetchone()
            if existing:
                match_id = existing["id"]
            else:
                cur = db.execute(
                    "INSERT INTO matches (user1, user2) VALUES (?,?)",
                    (me["id"], data.to_user)
                )
                db.commit()
                match_id = cur.lastrowid
            is_match = True

    return {"is_match": is_match, "match_id": match_id}


@app.get("/matches")
def get_matches(token: str, db: sqlite3.Connection = Depends(get_db)):
    """Список всех мэтчей с данными собеседника."""
    me = require_auth(token, db)
    rows = db.execute("""
        SELECT m.id as match_id, m.created_at,
               u.id, u.name, u.age, u.group_name, u.photo1, u.telegram
        FROM matches m
        JOIN users u ON (
            CASE WHEN m.user1 = ? THEN m.user2 ELSE m.user1 END = u.id
        )
        WHERE m.user1 = ? OR m.user2 = ?
        ORDER BY m.created_at DESC
    """, (me["id"], me["id"], me["id"])).fetchall()
    return [dict(r) for r in rows]


# ─────────────────────────────────────────
# ЧАТ (HTTP + WebSocket)
# ─────────────────────────────────────────

@app.get("/chat/{match_id}")
def get_chat(match_id: int, token: str, db: sqlite3.Connection = Depends(get_db)):
    """История сообщений мэтча."""
    me = require_auth(token, db)
    match = db.execute(
        "SELECT * FROM matches WHERE id=? AND (user1=? OR user2=?)",
        (match_id, me["id"], me["id"])
    ).fetchone()
    if not match:
        raise HTTPException(403, "Нет доступа к этому чату")

    msgs = db.execute("""
        SELECT m.id, m.from_user, m.text, m.created_at, u.name
        FROM messages m
        JOIN users u ON u.id = m.from_user
        WHERE m.match_id = ?
        ORDER BY m.created_at ASC
    """, (match_id,)).fetchall()
    return [dict(m) for m in msgs]


@app.post("/chat/send")
def send_message(data: SendMessage, db: sqlite3.Connection = Depends(get_db)):
    """Отправить сообщение в чат мэтча."""
    me = require_auth(data.token, db)
    match = db.execute(
        "SELECT * FROM matches WHERE id=? AND (user1=? OR user2=?)",
        (data.match_id, me["id"], me["id"])
    ).fetchone()
    if not match:
        raise HTTPException(403, "Нет доступа")
    if not data.text.strip():
        raise HTTPException(400, "Пустое сообщение")

    cur = db.execute(
        "INSERT INTO messages (match_id, from_user, text) VALUES (?,?,?)",
        (data.match_id, me["id"], data.text.strip())
    )
    db.commit()

    # Уведомляем через WebSocket если собеседник онлайн
    msg_data = {
        "id": cur.lastrowid,
        "from_user": me["id"],
        "name": me["name"],
        "text": data.text.strip(),
        "created_at": datetime.now().isoformat(),
        "match_id": data.match_id,
    }
    # Рассылаем всем подключённым в этом мэтче
    for uid in [match["user1"], match["user2"]]:
        if uid in ws_manager.connections:
            for ws in ws_manager.connections[uid]:
                try:
                    import asyncio
                    asyncio.create_task(ws.send_text(json.dumps(msg_data)))
                except Exception:
                    pass

    return msg_data


# ─────────────────────────────────────────
# WEBSOCKET МЕНЕДЖЕР
# ─────────────────────────────────────────

class WSManager:
    def __init__(self):
        # user_id -> список WebSocket соединений
        self.connections: Dict[int, List[WebSocket]] = {}

    def connect(self, user_id: int, ws: WebSocket):
        if user_id not in self.connections:
            self.connections[user_id] = []
        self.connections[user_id].append(ws)

    def disconnect(self, user_id: int, ws: WebSocket):
        if user_id in self.connections:
            self.connections[user_id].discard(ws) if hasattr(self.connections[user_id], 'discard') else None
            try:
                self.connections[user_id].remove(ws)
            except ValueError:
                pass

    async def send_to_user(self, user_id: int, data: dict):
        if user_id in self.connections:
            dead = []
            for ws in self.connections[user_id]:
                try:
                    await ws.send_text(json.dumps(data))
                except Exception:
                    dead.append(ws)
            for ws in dead:
                try:
                    self.connections[user_id].remove(ws)
                except ValueError:
                    pass

ws_manager = WSManager()


@app.websocket("/ws/{token}")
async def websocket_endpoint(websocket: WebSocket, token: str):
    """WebSocket для получения новых сообщений в реальном времени."""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    user = conn.execute("SELECT * FROM users WHERE token=?", (token,)).fetchone()
    conn.close()

    if not user:
        await websocket.close(code=4001)
        return

    await websocket.accept()
    ws_manager.connect(user["id"], websocket)

    try:
        while True:
            # Ждём ping от клиента, чтобы держать соединение
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(user["id"], websocket)


# ─────────────────────────────────────────
# РАЗДАЧА ФРОНТЕНДА (index.html)
# ─────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def root():
    if os.path.exists("static/index.html"):
        return FileResponse("static/index.html")
    return HTMLResponse("<h2>CollegeMatch API работает. Положи index.html в папку static/</h2>")


@app.get("/health")
def health():
    return {"status": "ok"}
