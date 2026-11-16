import re
from hashlib import sha256
from secrets import token_urlsafe
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel, Field

from ..models import DesignError
from .database import connect, setting

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY = PASSWORDS.hash(token_urlsafe(32))


class Login(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256, repr=False)


class Redeem(BaseModel):
    code: str = Field(max_length=100, repr=False)
    password: str = Field(min_length=12, max_length=256, repr=False)


class PasswordChange(BaseModel):
    currentPassword: str = Field(max_length=256, repr=False)
    newPassword: str = Field(min_length=12, max_length=256, repr=False)


def digest(token):
    return sha256(token.encode()).hexdigest()


def username_key(username):
    key = username.strip().casefold()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,63}", key):
        raise DesignError("invalid_params", "Tên tài khoản cần từ 3 đến 64 ký tự ASCII.")
    return key


def public(user):
    return {key: user[key] for key in ("id", "username", "admin")}


def start_session(conn, user):
    token = token_urlsafe(48)
    conn.execute("INSERT INTO sessions VALUES (%s,%s,now() + interval '30 days')",
                 (digest(token), user["id"]))
    return {"user": public(user), "token": token}


def authenticate(conn, authorization):
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) > 180:
        raise DesignError("unauthorized", "Hãy đăng nhập Studio.")
    token = digest(authorization[7:])
    user = conn.execute(
        """SELECT u.id,u.username,u.admin,s.token_hash FROM sessions s JOIN users u ON u.id=s.user_id
           WHERE s.token_hash=%s AND s.expires_at>now()""", (token,),
    ).fetchone()
    if not user:
        raise DesignError("unauthorized", "Phiên Studio đã hết hiệu lực. Hãy đăng nhập lại.")
    return user


def login(params: Login):
    key = params.username.strip().casefold()
    with connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE username=%s", (key,)).fetchone()
    try:
        PASSWORDS.verify(user["password_hash"] if user and user["password_hash"] else DUMMY, params.password)
    except VerifyMismatchError:
        raise DesignError("unauthorized", "Tên đăng nhập hoặc mật khẩu không đúng.") from None
    if not user or not user["password_hash"]:
        raise DesignError("unauthorized", "Tên đăng nhập hoặc mật khẩu không đúng.")
    with connect() as conn:
        current = conn.execute("SELECT * FROM users WHERE id=%s FOR UPDATE", (user["id"],)).fetchone()
        if current["password_epoch"] != user["password_epoch"]:
            raise DesignError("unauthorized", "Mật khẩu vừa thay đổi. Hãy đăng nhập lại.")
        return start_session(conn, current)


def issue_code(conn, user, purpose, code=None):
    code = code or token_urlsafe(32)
    conn.execute("DELETE FROM codes WHERE user_id=%s AND purpose=%s", (user, purpose))
    conn.execute("INSERT INTO codes VALUES (%s,%s,%s,now()+interval '24 hours')",
                 (digest(code), user, purpose))
    return code


def bootstrap():
    code = setting("BESS_BOOTSTRAP") or setting("BESS_STUDIO_BOOTSTRAP")
    if not code:
        return
    if len(code) < 32:
        raise RuntimeError("The Studio bootstrap secret requires at least 32 characters")
    with connect() as conn:
        conn.execute("INSERT INTO users(id,username,admin) VALUES (%s,'admin',true) ON CONFLICT DO NOTHING", (uuid4(),))
        user = conn.execute("SELECT id FROM users WHERE username='admin' AND admin AND password_hash IS NULL FOR UPDATE").fetchone()
        if user and not conn.execute("SELECT 1 FROM codes WHERE user_id=%s AND purpose='activate' AND expires_at>now()",
                                     (user["id"],)).fetchone():
            issue_code(conn, user["id"], "activate", code)


def redeem(params: Redeem, purpose):
    with connect() as conn:
        code = conn.execute(
            "SELECT user_id FROM codes WHERE code_hash=%s AND purpose=%s AND expires_at>now()",
            (digest(params.code), purpose),
        ).fetchone()
        if not code:
            raise DesignError("invalid_code", "Mã đã dùng, đã hết hạn hoặc không hợp lệ.")
        user = conn.execute("SELECT * FROM users WHERE id=%s FOR UPDATE", (code["user_id"],)).fetchone()
        consumed = conn.execute("DELETE FROM codes WHERE code_hash=%s AND expires_at>now()", (digest(params.code),))
        if consumed.rowcount != 1 or (purpose == "activate" and user["password_hash"]):
            raise DesignError("invalid_code", "Mã đã dùng, đã hết hạn hoặc không hợp lệ.")
        conn.execute("UPDATE users SET password_hash=%s,password_epoch=password_epoch+1 WHERE id=%s",
                     (PASSWORDS.hash(params.password), user["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id=%s", (user["id"],))
        return start_session(conn, user)


def change_password(conn, user, params: PasswordChange):
    current = conn.execute("SELECT password_hash FROM users WHERE id=%s FOR UPDATE", (user["id"],)).fetchone()
    try:
        PASSWORDS.verify(current["password_hash"], params.currentPassword)
    except VerifyMismatchError:
        raise DesignError("invalid_password", "Mật khẩu hiện tại không đúng.") from None
    conn.execute("UPDATE users SET password_hash=%s,password_epoch=password_epoch+1 WHERE id=%s",
                 (PASSWORDS.hash(params.newPassword), user["id"]))
    conn.execute("DELETE FROM sessions WHERE user_id=%s AND token_hash<>%s", (user["id"], user["token_hash"]))
