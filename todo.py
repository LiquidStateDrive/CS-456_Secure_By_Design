#!/usr/bin/env python3
"""
Basic multi-user to-do website using only the standard library
(sqlite3 + http.server).

Run:   python3 todo_app.py
Open:  http://127.0.0.1:8000
"""

import argparse
import getpass
import hashlib
import hmac
import html
import os
import re
import secrets
import sqlite3
import sys
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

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
                password_hash TEXT NOT NULL,
                is_admin      INTEGER NOT NULL DEFAULT 0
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
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        if "is_admin" not in cols:
            conn.execute(
                "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0"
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
        "SELECT * FROM users WHERE username = ?", (username,)   # Parameterized to prevent injection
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


def validate_credentials(username: str, password: str):
    """Return an error string if username or password fails policy, else None."""
    if not USERNAME_RE.match(username):
        return "Username must be 3-32 letters, digits or underscores."
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"Password must be at least {PASSWORD_MIN_LENGTH} characters."
    if len(password) > PASSWORD_MAX_LENGTH:
        return f"Password must be at most {PASSWORD_MAX_LENGTH} characters."
    return None


def create_user(conn, username: str, password: str, is_admin: bool = False) -> int:
    """Create a user with a unique random salt and return the new user ID."""
    salt = secrets.token_hex(16)  # unique random salt per user
    pw_hash = hash_password(password, salt)
    cur = conn.execute(
        "INSERT INTO users (username, salt, password_hash, is_admin) VALUES (?, ?, ?, ?)",
        (username, salt, pw_hash, 1 if is_admin else 0),
    )
    return cur.lastrowid


def list_users_with_counts(conn):
    """Return all users ordered by ID, including each user's todo count."""
    return conn.execute(
        """SELECT u.id, u.username, u.is_admin,
                  COUNT(t.id) AS todo_count
           FROM users u
           LEFT JOIN todos t ON t.user_id = u.id
           GROUP BY u.id
           ORDER BY u.id ASC"""
    ).fetchall()


def get_user_profile(conn, user_id: int):
    """Return (user, todos, active_sessions) for user_id, or None if not found."""
    user = conn.execute(
        "SELECT id, username, is_admin FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if user is None:
        return None
    todos = conn.execute(
        """SELECT id, title, done, created_at
           FROM todos
           WHERE user_id = ?
           ORDER BY done, created_at DESC""",
        (user_id,),
    ).fetchall()
    active_sessions = conn.execute(
        "SELECT COUNT(*) AS cnt FROM sessions WHERE user_id = ? AND expires_at > ?",
        (user_id, time.time()),
    ).fetchone()["cnt"]
    return user, todos, active_sessions

# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------
STYLE = """
body{font-family:system-ui,sans-serif;max-width:640px;margin:2rem auto;padding:0 1rem;color:#222}
h1{font-size:1.5rem}
h2{font-size:1.15rem;margin-top:1.75rem}
form.inline{display:inline;margin:0}
input[type=text],input[type=password]{padding:.5rem;width:100%;box-sizing:border-box;margin:.25rem 0 .75rem}
button{padding:.45rem .9rem;cursor:pointer}
ul{list-style:none;padding:0}
li{display:flex;align-items:center;gap:.5rem;padding:.5rem 0;border-bottom:1px solid #ddd}
li .title{flex:1}
li.done .title{text-decoration:line-through;color:#888}
.error{background:#fde8e8;color:#9b1c1c;padding:.5rem .75rem;border-radius:4px}
.notice{background:#def7ec;color:#03543f;padding:.5rem .75rem;border-radius:4px}
header{display:flex;justify-content:space-between;align-items:center;gap:1rem}
.nav{display:flex;align-items:center;gap:.75rem}
.add{display:flex;gap:.5rem}.add input{margin:0}
label.check{display:flex;align-items:center;gap:.45rem;margin:0 0 .75rem;cursor:pointer}
table{width:100%;border-collapse:collapse;margin-top:.5rem}
th,td{text-align:left;padding:.5rem .4rem;border-bottom:1px solid #ddd}
.badge{display:inline-block;padding:.1rem .45rem;border-radius:999px;font-size:.8rem;background:#e5e7eb;color:#374151}
.badge.admin{background:#dbeafe;color:#1e40af;font-weight:600}
.muted{color:#666;font-size:.9rem}
.card{border:1px solid #ddd;border-radius:6px;padding:.75rem 1rem;margin:1rem 0}
.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:.5rem}
.meta div strong{display:block;font-size:.8rem;color:#666;font-weight:500}
.actions{display:flex;align-items:center;gap:.5rem}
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


def todos_page(username, csrf, todos, is_admin=False):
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
    admin_link = "<a href='/admin'>Admin</a>" if is_admin else ""
    return page("My To-Dos", f"""
        <header>
          <h1>{html.escape(username)}'s to-dos</h1>
          <div class="nav">
            {admin_link}
            <form class="inline" method="post" action="/logout">
              <input type="hidden" name="csrf" value="{c}">
              <button>Log out</button>
            </form>
          </div>
        </header>
        <form class="add" method="post" action="/add">
          <input type="hidden" name="csrf" value="{c}">
          <input type="text" name="title" placeholder="What needs doing?" required maxlength="200">
          <button>Add</button>
        </form>
        {listing}""")


ADMIN_NOTICES = {
    "added": "Account created.",
    "deleted": "Account deleted.",
}


def admin_page(username, csrf, current_user_id, users, error="", notice=""):
    c = html.escape(csrf)
    err = f"<p class='error'>{html.escape(error)}</p>" if error else ""
    msg = f"<p class='notice'>{html.escape(notice)}</p>" if notice else ""
    rows = []
    for u in users:
        is_self = u["id"] == current_user_id
        role_badge = (
            "<span class='badge admin'>Admin</span>"
            if u["is_admin"]
            else "<span class='badge'>User</span>"
        )
        you_tag = " <span class='muted'>(you)</span>" if is_self else ""
        profile_link = f"<a href='/admin/users/{u['id']}'>Profile</a>"
        if is_self:
            action = f"<div class='actions'>{profile_link} <span class='muted'>Current session</span></div>"
        else:
            action = (
                f"<div class='actions'>{profile_link} "
                "<form class='inline' method='post' action='/admin/delete'>"
                f"<input type='hidden' name='csrf' value='{c}'>"
                f"<input type='hidden' name='id' value='{u['id']}'>"
                "<button type='submit'>Delete</button>"
                "</form></div>"
            )
        rows.append(
            "<tr>"
            f"<td>{u['id']}</td>"
            f"<td><a href='/admin/users/{u['id']}'>{html.escape(u['username'])}</a>{you_tag}</td>"
            f"<td>{role_badge}</td>"
            f"<td>{u['todo_count']}</td>"
            f"<td>{action}</td>"
            "</tr>"
        )
    table_html = (
        "<table><thead><tr>"
        "<th>ID</th><th>Username</th><th>Role</th><th>To-dos</th><th>Action</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
        if rows
        else "<p>No accounts found.</p>"
    )
    return page("Admin — User Management", f"""
        <header>
          <h1>Admin ({html.escape(username)})</h1>
          <div class="nav">
            <a href="/">My To-Dos</a>
            <form class="inline" method="post" action="/logout">
              <input type="hidden" name="csrf" value="{c}">
              <button>Log out</button>
            </form>
          </div>
        </header>
        {err}{msg}
        <h2>Add account</h2>
        <form method="post" action="/admin/add">
          <input type="hidden" name="csrf" value="{c}">
          <label>Username
            <input type="text" name="username" required maxlength="32" autocomplete="off">
          </label>
          <label>Password
            <input type="password" name="password" required
                   minlength="{PASSWORD_MIN_LENGTH}" maxlength="{PASSWORD_MAX_LENGTH}"
                   autocomplete="new-password">
          </label>
          <label class="check">
            <input type="checkbox" name="is_admin" value="1">
            Grant admin privileges
          </label>
          <button type="submit">Add account</button>
        </form>
        <h2>All accounts ({len(users)})</h2>
        {table_html}""")


def admin_user_profile_page(
    admin_username, csrf, current_user_id, profile_user, todos, active_sessions
):
    c = html.escape(csrf)
    target_name = html.escape(profile_user["username"])
    is_self = profile_user["id"] == current_user_id
    role_badge = (
        "<span class='badge admin'>Admin</span>"
        if profile_user["is_admin"]
        else "<span class='badge'>User</span>"
    )
    done_count = sum(1 for t in todos if t["done"])
    pending_count = len(todos) - done_count

    if is_self:
        delete_block = "<p class='muted'>You are currently signed in to this account.</p>"
    else:
        delete_block = (
            "<form class='inline' method='post' action='/admin/delete'>"
            f"<input type='hidden' name='csrf' value='{c}'>"
            f"<input type='hidden' name='id' value='{profile_user['id']}'>"
            "<button type='submit'>Delete account</button>"
            "</form>"
        )

    items = []
    for t in todos:
        css = "done" if t["done"] else ""
        status = "Done" if t["done"] else "Pending"
        created = time.strftime("%Y-%m-%d %H:%M", time.localtime(t["created_at"]))
        items.append(
            f"<li class='{css}'>"
            f"<span class='title'>{html.escape(t['title'])}</span>"
            f"<span class='badge'>{status}</span>"
            f"<span class='muted'>{created}</span>"
            "</li>"
        )
    todo_list = (
        "<ul>" + "".join(items) + "</ul>"
        if items
        else "<p class='muted'>This user has no to-dos.</p>"
    )

    return page(f"Profile — {profile_user['username']}", f"""
        <header>
          <h1>User profile: {target_name}</h1>
          <div class="nav">
            <a href="/admin">All accounts</a>
            <a href="/">My To-Dos</a>
            <form class="inline" method="post" action="/logout">
              <input type="hidden" name="csrf" value="{c}">
              <button>Log out</button>
            </form>
          </div>
        </header>
        <p class="muted">Signed in as admin: {html.escape(admin_username)}</p>
        <div class="card">
          <div class="meta">
            <div><strong>User ID</strong>{profile_user['id']}</div>
            <div><strong>Username</strong>{target_name}{' (you)' if is_self else ''}</div>
            <div><strong>Role</strong>{role_badge}</div>
            <div><strong>Active sessions</strong>{active_sessions}</div>
            <div><strong>To-dos</strong>{len(todos)} ({pending_count} pending, {done_count} done)</div>
          </div>
        </div>
        {delete_block}
        <h2>To-do items ({len(todos)})</h2>
        {todo_list}""")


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
            """SELECT s.token_hash, s.user_id, s.csrf_token, u.username, u.is_admin
               FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (_hash_token(morsel.value), time.time()),
        ).fetchone()

    # ---- GET ----
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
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
                    todos_page(
                        sess["username"],
                        sess["csrf_token"],
                        todos,
                        is_admin=bool(sess["is_admin"]),
                    )
                )
            if path == "/admin" or path.startswith("/admin/users/"):
                if not sess:
                    return self.redirect("/login")
                if not sess["is_admin"]:
                    return self.send_page(
                        page("Forbidden", "<h1>403 Forbidden</h1><p>Admin privileges required.</p>"),
                        403,
                    )
                if path == "/admin":
                    query = parse_qs(parsed.query)
                    notice = ADMIN_NOTICES.get(query.get("notice", [""])[0], "")
                    users = list_users_with_counts(conn)
                    return self.send_page(
                        admin_page(
                            sess["username"],
                            sess["csrf_token"],
                            sess["user_id"],
                            users,
                            notice=notice,
                        )
                    )
                raw_id = path[len("/admin/users/"):]
                if not (raw_id.isascii() and raw_id.isdigit()):
                    return self.send_page(page("Not found", "<h1>404</h1>"), 404)
                profile = get_user_profile(conn, int(raw_id))
                if profile is None:
                    return self.send_page(page("Not found", "<h1>404</h1>"), 404)
                profile_user, user_todos, active_sessions = profile
                return self.send_page(
                    admin_user_profile_page(
                        sess["username"],
                        sess["csrf_token"],
                        sess["user_id"],
                        profile_user,
                        user_todos,
                        active_sessions,
                    )
                )
            if path in ("/login", "/register"):
                if sess:
                    return self.redirect("/")
                return self.send_page(auth_page(path[1:]))
        self.send_page(page("Not found", "<h1>404</h1>"), 404)

    # ---- POST ----
    def do_POST(self):
        path = urlparse(self.path).path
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

            if path in ("/admin/add", "/admin/delete"):
                if not sess["is_admin"]:
                    return self.send_page(
                        page("Forbidden", "<h1>403 Forbidden</h1><p>Admin privileges required.</p>"),
                        403,
                    )
                if path == "/admin/add":
                    return self.handle_admin_add(conn, sess, form)
                return self.handle_admin_delete(conn, sess, form)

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
        err = validate_credentials(username, password)
        if err:
            return self.send_page(auth_page("register", err), 400)

        with db() as conn:
            try:
                user_id = create_user(conn, username, password, is_admin=False)
            except sqlite3.IntegrityError:
                return self.send_page(
                    auth_page("register", "That username is taken."), 409)
            cookie = create_session(conn, user_id)
        self.redirect("/", [("Set-Cookie", cookie)])

    def _render_admin_error(self, conn, sess, error, status):
        users = list_users_with_counts(conn)
        return self.send_page(
            admin_page(
                sess["username"],
                sess["csrf_token"],
                sess["user_id"],
                users,
                error=error,
            ),
            status,
        )

    def handle_admin_add(self, conn, sess, form):
        username = form.get("username", "").strip()
        password = form.get("password", "")
        is_admin = form.get("is_admin") == "1"
        err = validate_credentials(username, password)
        if err:
            return self._render_admin_error(conn, sess, err, 400)

        try:
            create_user(conn, username, password, is_admin=is_admin)
        except sqlite3.IntegrityError:
            return self._render_admin_error(conn, sess, "That username is taken.", 409)
        return self.redirect("/admin?notice=added")

    def handle_admin_delete(self, conn, sess, form):
        try:
            target_id = int(form.get("id", ""))
        except ValueError:
            return self._render_admin_error(conn, sess, "Invalid user ID.", 400)

        if target_id == sess["user_id"]:
            return self._render_admin_error(
                conn,
                sess,
                "You cannot delete your own account while logged in.",
                400,
            )

        cur = conn.execute("DELETE FROM users WHERE id = ?", (target_id,))
        if cur.rowcount == 0:
            return self._render_admin_error(conn, sess, "User not found.", 404)
        return self.redirect("/admin?notice=deleted")


# --------------------------------------------------------------------------
# CLI & server entrypoint
# --------------------------------------------------------------------------
def _cli_create_admin(username_arg=None):
    username = (username_arg or input("Admin username: ")).strip()
    password = getpass.getpass("Admin password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Error: passwords do not match.", file=sys.stderr)
        return 1
    err = validate_credentials(username, password)
    if err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    with db() as conn:
        try:
            create_user(conn, username, password, is_admin=True)
        except sqlite3.IntegrityError:
            print(f"Error: username '{username}' already exists.", file=sys.stderr)
            return 1
    print(f"Created admin account '{username}'.")
    return 0


def _cli_set_admin(username, is_admin):
    with db() as conn:
        cur = conn.execute(
            "UPDATE users SET is_admin = ? WHERE username = ?",
            (1 if is_admin else 0, username.strip()),
        )
        if cur.rowcount == 0:
            print(f"Error: user '{username}' not found.", file=sys.stderr)
            return 1
    action = "Granted admin privileges to" if is_admin else "Revoked admin privileges from"
    print(f"{action} '{username.strip()}'.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Basic multi-user to-do web app")
    parser.add_argument(
        "--create-admin",
        action="store_true",
        help="Create a new admin user interactively",
    )
    parser.add_argument(
        "--username",
        help="Username for --create-admin",
    )
    parser.add_argument(
        "--grant-admin",
        metavar="USERNAME",
        help="Grant admin privileges to an existing user",
    )
    parser.add_argument(
        "--revoke-admin",
        metavar="USERNAME",
        help="Revoke admin privileges from an existing user",
    )
    args = parser.parse_args()

    init_db()
    if args.create_admin:
        raise SystemExit(_cli_create_admin(args.username))
    if args.grant_admin:
        raise SystemExit(_cli_set_admin(args.grant_admin, True))
    if args.revoke_admin:
        raise SystemExit(_cli_set_admin(args.revoke_admin, False))

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Serving on http://{HOST}:{PORT}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")


if __name__ == "__main__":
    main()
