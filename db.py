from typing import Optional
import pymysql
from pymysql.cursors import DictCursor
from config import DB_CONFIG


def get_connection():
    """Возвращает подключение к MySQL с курсором в виде словарей."""
    params = dict(DB_CONFIG)
    params["cursorclass"] = DictCursor
    return pymysql.connect(**params)


def ensure_default_roles() -> None:
    """Гарантирует наличие ролей Admin и User в таблице roles."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT IGNORE INTO roles (name) VALUES ('Admin')")
            cur.execute("INSERT IGNORE INTO roles (name) VALUES ('User')")


def get_role_id(role_name: str) -> int:
    """Возвращает id роли по её названию."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM roles WHERE name = %s", (role_name,))
            row = cur.fetchone()
            if not row:
                raise RuntimeError(f"Роль '{role_name}' не найдена")
            return int(row["id"])


def find_user_by_login(login: str) -> Optional[dict]:
    """Ищет пользователя по логину."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, login, password, role_id FROM users WHERE login = %s",
                (login,),
            )
            return cur.fetchone()


def create_user(login: str, password_hash: str, role_id: int) -> int:
    """Создаёт пользователя и возвращает его id."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (login, password, role_id) VALUES (%s, %s, %s)",
                (login, password_hash, role_id),
            )
            return int(cur.lastrowid)


def get_user_with_role(user_id: int) -> Optional[dict]:
    """Возвращает пользователя вместе с названием роли."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.login, u.role_id, r.name AS role_name
                FROM users u
                JOIN roles r ON r.id = u.role_id
                WHERE u.id = %s
                """,
                (user_id,),
            )
            return cur.fetchone()


def fetch_categories() -> list[dict]:
    """Возвращает список категорий."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM categories ORDER BY id ASC")
            return list(cur.fetchall())


def fetch_manufacturers() -> list[dict]:
    """Возвращает список производителей."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM manufacturers ORDER BY id ASC")
            return list(cur.fetchall())


def add_category(name: str) -> None:
    """Добавляет новую категорию."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT IGNORE INTO categories (name) VALUES (%s)", (name,))


def add_manufacturer(name: str) -> None:
    """Добавляет нового производителя."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT IGNORE INTO manufacturers (name) VALUES (%s)", (name,))