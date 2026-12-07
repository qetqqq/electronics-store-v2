import os

DB_CONFIG = {
    "host": os.environ.get("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.environ.get("MYSQL_PORT", "3306")),
    "user": os.environ.get("MYSQL_USER", "root"),
    "password": os.environ.get("MYSQL_PASSWORD", "1234"),
    "database": os.environ.get("MYSQL_DATABASE", "tech_shop_db"),
    "charset": "utf8mb4",
    "autocommit": True,
}

COOKIE_AUTH = "ts_session"
SESSIONS: dict[str, int] = {}