import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage

import streamlit as st
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_FILE_PATH = os.path.join(BASE_DIR, "auth_users.json")
PASSWORD_ITERATIONS = 600_000
USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
VALID_ROLES = {"administrador", "operador"}

load_dotenv(os.path.join(BASE_DIR, "pass.env"), override=False)


def _normalize_username(username):
    return str(username or "").strip().lower()


def _get_setting(name, default=""):
    value = os.getenv(name)
    if value is not None:
        return value
    try:
        return str(st.secrets.get(name, default))
    except FileNotFoundError:
        return default


def _load_users():
    if not os.path.exists(USERS_FILE_PATH):
        return {}
    with open(USERS_FILE_PATH, "r", encoding="utf-8") as file:
        users = json.load(file)
    if not isinstance(users, dict):
        raise ValueError("El archivo local de usuarios no tiene un formato válido.")
    return users


def _save_users(users):
    temporary_path = f"{USERS_FILE_PATH}.tmp"
    with open(temporary_path, "w", encoding="utf-8") as file:
        json.dump(users, file, indent=2, ensure_ascii=False)
    os.replace(temporary_path, USERS_FILE_PATH)


def _password_record(password):
    password = str(password or "")
    if len(password) < 12:
        raise ValueError("La contraseña debe tener al menos 12 caracteres.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return {
        "salt": salt.hex(),
        "hash": digest.hex(),
        "iterations": PASSWORD_ITERATIONS,
    }


def _verify_password(password, record):
    try:
        salt = bytes.fromhex(record["salt"])
        expected_hash = bytes.fromhex(record["hash"])
        iterations = int(record["iterations"])
    except (KeyError, TypeError, ValueError):
        return False
    if iterations < 1:
        return False
    actual_hash = hashlib.pbkdf2_hmac(
        "sha256", str(password or "").encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(actual_hash, expected_hash)


def initialize_bootstrap_admin():
    """Create the first administrator only from explicitly configured environment values."""
    users = _load_users()
    if users:
        return False

    username = _normalize_username(_get_setting("ADMIN_INITIAL_USERNAME"))
    password = _get_setting("ADMIN_INITIAL_PASSWORD")
    if not username and not password:
        return False
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError(
            "ADMIN_INITIAL_USERNAME debe tener 3-32 caracteres: letras, números, "
            "punto, guion o guion bajo."
        )

    users[username] = {
        "role": "administrador",
        "active": True,
        "password": _password_record(password),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _save_users(users)
    return True


def authenticate(username, password):
    normalized = _normalize_username(username)
    user = _load_users().get(normalized)
    if not user or not user.get("active", False):
        return None
    if not _verify_password(password, user.get("password", {})):
        return None
    return {"username": normalized, "role": user.get("role")}


def get_active_user(username):
    normalized = _normalize_username(username)
    if not normalized:
        return None
    user = _load_users().get(normalized)
    if not user or not user.get("active", False):
        return None
    if user.get("role") not in VALID_ROLES:
        return None
    return {"username": normalized, "role": user["role"]}


def is_admin(username):
    user = get_active_user(username)
    return bool(user and user["role"] == "administrador")


def list_users():
    users = _load_users()
    return [
        {
            "username": username,
            "role": user.get("role", "operador"),
            "active": bool(user.get("active", False)),
        }
        for username, user in sorted(users.items())
    ]


def create_user(username, password, role):
    normalized = _normalize_username(username)
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError(
            "El usuario debe tener 3-32 caracteres: letras, números, punto, "
            "guion o guion bajo."
        )
    if role not in VALID_ROLES:
        raise ValueError("El rol seleccionado no es válido.")

    users = _load_users()
    if normalized in users:
        raise ValueError("Ese nombre de usuario ya existe.")
    users[normalized] = {
        "role": role,
        "active": True,
        "password": _password_record(password),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _save_users(users)


def set_user_password(username, new_password, admin_only=False):
    normalized = _normalize_username(username)
    users = _load_users()
    user = users.get(normalized)
    if not user or not user.get("active", False):
        raise ValueError("No se encontró un usuario activo para actualizar.")
    if admin_only and user.get("role") != "administrador":
        raise ValueError("La recuperación por correo está reservada al administrador.")
    user["password"] = _password_record(new_password)
    _save_users(users)


def hash_recovery_code(code):
    return hashlib.sha256(str(code or "").encode("utf-8")).hexdigest()


def verify_recovery_code(code, expected_hash):
    return hmac.compare_digest(hash_recovery_code(code), str(expected_hash))


def send_admin_recovery_code(username):
    """Send a one-time recovery code to ADMIN_EMAIL only for an active admin."""
    normalized = _normalize_username(username)
    user = _load_users().get(normalized)
    if not user or not user.get("active", False) or user.get("role") != "administrador":
        return None

    host = _get_setting("SMTP_HOST").strip()
    port_value = _get_setting("SMTP_PORT").strip()
    smtp_user = _get_setting("SMTP_USER").strip()
    smtp_password = _get_setting("SMTP_PASSWORD")
    mail_from = _get_setting("MAIL_FROM").strip() or smtp_user
    admin_email = _get_setting("ADMIN_EMAIL").strip()
    if not all((host, port_value, smtp_user, smtp_password, mail_from, admin_email)):
        raise ValueError(
            "Configurá SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, "
            "y ADMIN_EMAIL en pass.env o en las variables del servidor. "
            "MAIL_FROM es opcional."
        )
    try:
        port = int(port_value)
    except ValueError as exc:
        raise ValueError("SMTP_PORT debe ser un número de puerto válido.") from exc
    if not 1 <= port <= 65535:
        raise ValueError("SMTP_PORT debe estar entre 1 y 65535.")

    code = f"{secrets.randbelow(1_000_000):06d}"
    message = EmailMessage()
    message["Subject"] = "Código para recuperar el acceso al dashboard"
    message["From"] = mail_from
    message["To"] = admin_email
    message.set_content(
        "Se solicitó recuperar la contraseña de administrador del dashboard.\n\n"
        f"Código de un solo uso: {code}\n"
        "El código vence en 10 minutos. Si no solicitaste esta recuperación, "
        "ignorá este mensaje."
    )

    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=15) as server:
            server.login(smtp_user, smtp_password)
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(smtp_user, smtp_password)
            server.send_message(message)
    return code
