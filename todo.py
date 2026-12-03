#!/usr/bin/env python3
"""
Basic multi-user to-do website using only the standard library
(sqlite3 + http.server).

Run:   python3 todo_app.py
Open:  http://127.0.0.1:8000
"""

import hashlib
import hmac
import html
import re
import secrets
import sqlite3
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

HOST, PORT = "127.0.0.1", 8000
DB_PATH = "todo.db"

SESSION_TTL = 180
COOKIE_NAME = "todo-session"
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 32
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")

PBKDF2_ITERATIONS = 600_000
MAX_BODY = 10_000


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT NOT NULL UNIQUE,
                salt          TEXT NOT NULL,
                password_hash TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_token TEXT NOT NULL,
                expires_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS todos (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title      TEXT NOT NULL,
                done       INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_todos_user ON todos(user_id);
            """
        )


# --------------------------------------------------------------------------
# Passwords and sessions
# --------------------------------------------------------------------------
def hash_password(password: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt_hex), PBKDF2_ITERATIONS
    ).hex()


# Used to burn the same CPU time when a username doesn't exist,
# so response timing doesn't reveal which usernames are registered.
_DUMMY_SALT = secrets.token_hex(16)
_DUMMY_HASH = hash_password("dummy", _DUMMY_SALT)


def verify_login(conn, username, password):
    """Return the user row if credentials are valid, else None."""
    user = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()
    if user is None:
        hmac.compare_digest(hash_password(password, _DUMMY_SALT), _DUMMY_HASH)
        return None
    candidate = hash_password(password, user["salt"])
    if hmac.compare_digest(candidate, user["password_hash"]):
        return user
    return None


def _hash_token(token: str) -> str:
    # Only a hash of the session token is stored, so a leaked DB can't be
    # used to hijack live sessions.
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id):
    """Create a session row; return the Set-Cookie header value."""
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, csrf_token, expires_at) "
        "VALUES (?, ?, ?, ?)",
        (_hash_token(token), user_id, secrets.token_urlsafe(16),
         time.time() + SESSION_TTL),
    )
    return (f"{COOKIE_NAME}={token}; HttpOnly; SameSite=Lax; Path=/; "
            f"Max-Age={SESSION_TTL}")


EXPIRED_COOKIE = f"{COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"

# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------
STYLE = """
body{font-family:system-ui,sans-serif;max-width:560px;margin:2rem auto;padding:0 1rem;color:#222}
h1{font-size:1.5rem}
form.inline{display:inline;margin:0}
input[type=text],input[type=password]{padding:.5rem;width:100%;box-sizing:border-box;margin:.25rem 0 .75rem}
button{padding:.45rem .9rem;cursor:pointer}
ul{list-style:none;padding:0}
li{display:flex;align-items:center;gap:.5rem;padding:.5rem 0;border-bottom:1px solid #ddd}
li .title{flex:1}
li.done .title{text-decoration:line-through;color:#888}
.error{background:#fde8e8;color:#9b1c1c;padding:.5rem .75rem;border-radius:4px}
header{display:flex;justify-content:space-between;align-items:center}
.add{display:flex;gap:.5rem}.add input{margin:0}
"""


def page(title, body):
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title><style>{STYLE}</style></head>"
        f"<body>{body}</body></html>"
    )


def auth_page(kind, error=""):
    is_login = kind == "login"
    heading = "Log in" if is_login else "Create account"
    other = (
        "<a href='/register'>Create an account</a>"
        if is_login else "<a href='/login'>Already have an account?</a>"
    )
    err = f"<p class='error'>{html.escape(error)}</p>" if error else ""
    autocomplete = "current-password" if is_login else "new-password"
    return page(heading, f"""
        <h1>{heading}</h1>{err}
        <form method="post" action="/{kind}">
          <label>Username
            <input type="text" name="username" required maxlength="32" autocomplete="username">
          </label>
          <label>Password
            <input type="password" name="password" required autocomplete="{autocomplete}">
          </label>
          <button type="submit">{heading}</button>
        </form>
        <p>{other}</p>""")


def todos_page(username, csrf, todos):
    c = html.escape(csrf)
    items = []
    for t in todos:
        css = "done" if t["done"] else ""
        label = "Undo" if t["done"] else "Done"
        items.append(f"""
        <li class="{css}">
          <span class="title">{html.escape(t['title'])}</span>
          <form class="inline" method="post" action="/toggle">
            <input type="hidden" name="csrf" value="{c}">
            <input type="hidden" name="id" value="{t['id']}">
            <button>{label}</button>
          </form>
          <form class="inline" method="post" action="/delete">
            <input type="hidden" name="csrf" value="{c}">
            <input type="hidden" name="id" value="{t['id']}">
            <button>Delete</button>
          </form>
        </li>""")
    listing = "<ul>" + "".join(items) + "</ul>" if items else "<p>Nothing to do yet.</p>"
    return page("My To-Dos", f"""
        <header>
          <h1>{html.escape(username)}'s to-dos</h1>
          <form class="inline" method="post" action="/logout">
            <input type="hidden" name="csrf" value="{c}">
            <button>Log out</button>
          </form>
        </header>
        <form class="add" method="post" action="/add">
          <input type="hidden" name="csrf" value="{c}">
          <input type="text" name="title" placeholder="What needs doing?" required maxlength="200">
          <button>Add</button>
        </form>
        {listing}""")


# --------------------------------------------------------------------------
# Request handler
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "TodoApp/1.0"

    # ---- helpers ----
    def send_page(self, body, status=200, extra_headers=()):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        for k, v in extra_headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, location, extra_headers=()):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        for k, v in extra_headers:
            self.send_header(k, v)
        self.end_headers()

    def read_form(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        if length > MAX_BODY:
            return None
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def current_session(self, conn):
        """Return a joined session+user row, or None."""
        jar = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        morsel = jar.get(COOKIE_NAME)
        if not morsel:
            return None
        return conn.execute(
            """SELECT s.token_hash, s.user_id, s.csrf_token, u.username
               FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (_hash_token(morsel.value), time.time()),
        ).fetchone()

    # ---- GET ----
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        with db() as conn:
            sess = self.current_session(conn)
            if path == "/":
                if not sess:
                    return self.redirect("/login")
                todos = conn.execute(
                    "SELECT id, title, done FROM todos WHERE user_id = ? "
                    "ORDER BY done, created_at DESC", (sess["user_id"],)
                ).fetchall()
                return self.send_page(
                    todos_page(sess["username"], sess["csrf_token"], todos))
            if path in ("/login", "/register"):
                if sess:
                    return self.redirect("/")
                return self.send_page(auth_page(path[1:]))
        self.send_page(page("Not found", "<h1>404</h1>"), 404)

    # ---- POST ----
    def do_POST(self):
        path = self.path.split("?", 1)[0]
        form = self.read_form()
        if form is None:
            return self.send_page(page("Error", "<h1>Request too large</h1>"), 413)

        if path == "/login":
            return self.handle_login(form)
        if path == "/register":
            return self.handle_register(form)

        # Everything below requires a session and a valid CSRF token.
        with db() as conn:
            sess = self.current_session(conn)
            if not sess:
                return self.redirect("/login")
            if not hmac.compare_digest(form.get("csrf", ""), sess["csrf_token"]):
                return self.send_page(page("Error", "<h1>Invalid CSRF token</h1>"), 403)

            uid = sess["user_id"]
            if path == "/logout":
                conn.execute("DELETE FROM sessions WHERE token_hash = ?",
                             (sess["token_hash"],))
                return self.redirect("/login", [("Set-Cookie", EXPIRED_COOKIE)])

            if path == "/add":
                title = form.get("title", "").strip()[:200]
                if title:
                    conn.execute(
                        "INSERT INTO todos (user_id, title, created_at) VALUES (?, ?, ?)",
                        (uid, title, time.time()))
                return self.redirect("/")

            if path in ("/toggle", "/delete"):
                try:
                    todo_id = int(form.get("id", ""))
                except ValueError:
                    return self.redirect("/")
                # "AND user_id = ?" is what keeps todos private per user.
                if path == "/toggle":
                    conn.execute(
                        "UPDATE todos SET done = 1 - done WHERE id = ? AND user_id = ?",
                        (todo_id, uid))
                else:
                    conn.execute(
                        "DELETE FROM todos WHERE id = ? AND user_id = ?",
                        (todo_id, uid))
                return self.redirect("/")

        self.send_page(page("Not found", "<h1>404</h1>"), 404)

    def handle_login(self, form):
        username = form.get("username", "").strip()
        password = form.get("password", "")
        with db() as conn:
            user = verify_login(conn, username, password)
            if not user:
                return self.send_page(
                    auth_page("login", "Invalid username or password."), 401)
            cookie = create_session(conn, user["id"])
        self.redirect("/", [("Set-Cookie", cookie)])

    def handle_register(self, form):
        username = form.get("username", "").strip()
        password = form.get("password", "")
        if not USERNAME_RE.match(username):
            return self.send_page(auth_page( "register", "Username must be 3-32 letters, digits or underscores."), 400)
        if len(password) < PASSWORD_MIN_LENGTH:
            return self.send_page(auth_page( "register", f"Password must be at least {PASSWORD_MIN_LENGTH} characters."), 400)
        if len(password) > PASSWORD_MAX_LENGTH:
            return self.send_page(auth_page("register", f"Password must be at most {PASSWORD_MAX_LENGTH} characters."), 400)

        salt = secrets.token_hex(16)  # unique random salt per user
        pw_hash = hash_password(password, salt)
        with db() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO users (username, salt, password_hash) VALUES (?, ?, ?)",
                    (username, salt, pw_hash))
            except sqlite3.IntegrityError:
                return self.send_page(
                    auth_page("register", "That username is taken."), 409)
            cookie = create_session(conn, cur.lastrowid)
        self.redirect("/", [("Set-Cookie", cookie)])


# --------------------------------------------------------------------------
if __name__ == "__main__":
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Serving on http://{HOST}:{PORT}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
