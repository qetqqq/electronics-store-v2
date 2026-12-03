from http.server import HTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse
from typing import Optional, Union
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import html
import os
import secrets
import pymysql


DB_CONFIG = {
    "host": os.environ.get("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.environ.get("MYSQL_PORT", "3306")),
    "user": os.environ.get("MYSQL_USER", "root"),
    "password": os.environ.get("MYSQL_PASSWORD", "1234"),
    "database": os.environ.get("MYSQL_DATABASE", "tech_shop_db"),
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
    "autocommit": True,
}

COOKIE_AUTH = "ts_session"
SESSIONS: dict[str, int] = {}


def hash_password(password: str) -> str:
    """Хеширует пароль с солью через PBKDF2-HMAC-SHA256."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    )
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored_password: str) -> bool:
    """Проверяет пароль (поддерживает и хеш pbkdf2, и исходный пароль)."""
    if stored_password.startswith("pbkdf2_sha256$"):
        parts = stored_password.split("$", 2)
        if len(parts) != 3:
            return False
        _, salt, expected_hex = parts
        actual_hex = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
        ).hex()
        return hmac.compare_digest(actual_hex, expected_hex)
    return hmac.compare_digest(password, stored_password)


def ensure_default_roles() -> None:
    """Добавляет роль User при необходимости, чтобы регистрация назначала её."""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT IGNORE INTO roles (name) VALUES ('Admin')")
            cur.execute("INSERT IGNORE INTO roles (name) VALUES ('User')")


def get_role_id(role_name: str) -> int:
    """Возвращает id роли по названию."""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM roles WHERE name = %s", (role_name,))
            row = cur.fetchone()
            if not row:
                raise RuntimeError(f"Роль '{role_name}' не найдена в БД")
            return int(row["id"])


def format_price(value) -> Union[int, float]:
    """Форматирует цену без лишних нулей после запятой."""
    dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if dec == dec.to_integral_value():
        return int(dec)
    return float(dec)


def fetch_categories() -> list[dict]:
    """Загружает категории товаров."""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM categories ORDER BY id ASC")
            return list(cur.fetchall())


def fetch_manufacturers() -> list[dict]:
    """Загружает производителей."""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM manufacturers ORDER BY id ASC")
            return list(cur.fetchall())


def fetch_products() -> list[dict]:
    """Загружает товары вместе с категорией и производителем."""
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    p.id,
                    p.model,
                    p.price,
                    p.warranty_months,
                    p.category_id,
                    p.manufacturer_id,
                    c.name AS category_name,
                    m.name AS manufacturer_name
                FROM products p
                JOIN categories c ON c.id = p.category_id
                JOIN manufacturers m ON m.id = p.manufacturer_id
                ORDER BY p.id ASC
                """
            )
            rows = cur.fetchall()

    return [
        {
            "id": r["id"],
            "model": r["model"],
            "price": format_price(r["price"]),
            "warranty_months": r["warranty_months"],
            "category_id": r["category_id"],
            "manufacturer_id": r["manufacturer_id"],
            "category_name": r["category_name"],
            "manufacturer_name": r["manufacturer_name"],
        }
        for r in rows
    ]


def raise_prices_below_db(min_price: float) -> None:
    """Поднимает цену товаров в products до min_price, если она ниже порога."""
    min_dec = Decimal(str(min_price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE products SET price = %s WHERE price < %s",
                (min_dec, min_dec),
            )


def apply_discount_db(
        discount_percent: float,
        min_price_to_discount: float = 0,
        round_to_int: bool = True,
) -> None:
    """Применяет скидку в процентах в products для товаров от min_price_to_discount."""
    if not 0 <= discount_percent <= 100:
        raise ValueError("Скидка должна быть в диапазоне от 0 до 100%")

    min_dec = Decimal(str(min_price_to_discount))
    factor = Decimal("1") - (Decimal(str(discount_percent)) / Decimal("100"))

    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, price FROM products WHERE price >= %s",
                (min_dec,),
            )
            rows = cur.fetchall()
            for row in rows:
                new_price = Decimal(str(row["price"])) * factor
                if round_to_int:
                    final_price = new_price.quantize(
                        Decimal("1"), rounding=ROUND_HALF_UP
                    )
                else:
                    final_price = new_price.quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                cur.execute(
                    "UPDATE products SET price = %s WHERE id = %s",
                    (final_price, row["id"]),
                )


def filter_by_max_price(products: list[dict], max_price: float) -> list[dict]:
    """Возвращает товары с ценой не выше max_price, отсортированные по цене."""
    max_dec = Decimal(str(max_price))
    filtered = [item for item in products if Decimal(str(item["price"])) <= max_dec]
    return sorted(filtered, key=lambda item: Decimal(str(item["price"])))


def get_current_user(headers) -> Optional[dict]:
    """Возвращает авторизованного пользователя по cookie сессии."""
    cookie_header = headers.get("Cookie")
    if not cookie_header:
        return None
    cookie = SimpleCookie()
    cookie.load(cookie_header)
    morsel = cookie.get(COOKIE_AUTH)
    if morsel is None:
        return None

    user_id = SESSIONS.get(morsel.value)
    if not user_id:
        return None

    with pymysql.connect(**DB_CONFIG) as conn:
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


class ShopHandler(BaseHTTPRequestHandler):
    """HTTP-обработчик запросов веб-приложения."""

    def _redirect(self, url: str, extra_headers: Optional[dict] = None) -> None:
        """Выполняет редирект после обработки POST-формы."""
        body = f'<meta http-equiv="refresh" content="0;url={html.escape(url)}">'
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_POST(self) -> None:
        """Обрабатывает авторизацию, регистрацию и действия администратора."""
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8")
        form = parse_qs(raw_body)
        action = form.get("action", [""])[0]

        if action == "register":
            login = form.get("login", [""])[0].strip()
            password = form.get("password", [""])[0]
            if len(login) < 2 or len(password) < 4:
                self._redirect("/?msg=reg_short")
                return

            user_role_id = get_role_id("User")
            pw_hash = hash_password(password)

            with pymysql.connect(**DB_CONFIG) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM users WHERE login = %s", (login,))
                    if cur.fetchone():
                        self._redirect("/?msg=reg_exists")
                        return
                    cur.execute(
                        "INSERT INTO users (login, password, role_id) VALUES (%s, %s, %s)",
                        (login, pw_hash, user_role_id),
                    )
                    new_user_id = cur.lastrowid

            token = secrets.token_hex(24)
            SESSIONS[token] = int(new_user_id)
            self._redirect(
                "/?msg=reg_ok",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}={token}; Path=/; HttpOnly"},
            )
            return

        if action == "login":
            login = form.get("login", [""])[0].strip()
            password = form.get("password", [""])[0]

            with pymysql.connect(**DB_CONFIG) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, login, password FROM users WHERE login = %s",
                        (login,),
                    )
                    user = cur.fetchone()

            if not user or not verify_password(password, user["password"]):
                self._redirect("/?msg=login_err")
                return

            token = secrets.token_hex(24)
            SESSIONS[token] = int(user["id"])
            self._redirect(
                "/?msg=login_ok",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}={token}; Path=/; HttpOnly"},
            )
            return

        if action == "logout":
            cookie_header = self.headers.get("Cookie")
            if cookie_header:
                cookie = SimpleCookie()
                cookie.load(cookie_header)
                morsel = cookie.get(COOKIE_AUTH)
                if morsel and morsel.value in SESSIONS:
                    del SESSIONS[morsel.value]
            self._redirect(
                "/?msg=logged_out",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}=; Path=/; Max-Age=0"},
            )
            return

        current_user = get_current_user(self.headers)
        is_admin = bool(current_user and current_user.get("role_name") == "Admin")
        if not is_admin:
            self._redirect("/?msg=no_access")
            return

        try:
            if action == "min_price":
                val = float(form.get("min_price", ["0"])[0])
                raise_prices_below_db(val)
                msg = "min_ok"
            elif action == "discount":
                disc = float(form.get("discount", ["0"])[0])
                min_disc_raw = form.get("min_disc", [""])[0].strip()
                min_disc = float(min_disc_raw) if min_disc_raw else 0.0
                apply_discount_db(disc, min_disc)
                msg = "disc_ok"
            elif action == "add_product":
                model = form.get("model", [""])[0].strip()
                price = float(form.get("price", ["0"])[0])
                warranty_raw = form.get("warranty_months", [""])[0].strip()
                warranty = int(warranty_raw) if warranty_raw else None
                category_id = int(form.get("category_id", ["0"])[0])
                manufacturer_id = int(form.get("manufacturer_id", ["0"])[0])

                if not model or price < 0 or category_id <= 0 or manufacturer_id <= 0:
                    raise ValueError("Некорректные данные товара")

                price_dec = Decimal(str(price)).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                with pymysql.connect(**DB_CONFIG) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO products (model, price, warranty_months, category_id, manufacturer_id)
                            VALUES (%s, %s, %s, %s, %s)
                            """,
                            (model, price_dec, warranty, category_id, manufacturer_id),
                        )
                msg = "added_ok"
            elif action == "add_category":
                name = form.get("name", [""])[0].strip()
                if not name:
                    raise ValueError("Пустое название категории")
                with pymysql.connect(**DB_CONFIG) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT IGNORE INTO categories (name) VALUES (%s)",
                            (name,),
                        )
                msg = "cat_ok"
            elif action == "add_manufacturer":
                name = form.get("name", [""])[0].strip()
                if not name:
                    raise ValueError("Пустое название производителя")
                with pymysql.connect(**DB_CONFIG) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT IGNORE INTO manufacturers (name) VALUES (%s)",
                            (name,),
                        )
                msg = "man_ok"
            else:
                msg = "unknown"
        except (ValueError, pymysql.MySQLError):
            msg = "bad_input"

        self._redirect(f"/?msg={msg}")

    def do_GET(self) -> None:
        """Формирует HTML-страницу с актуальными данными из tech_shop_db."""
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        current_user = get_current_user(self.headers)
        is_admin = bool(current_user and current_user.get("role_name") == "Admin")

        all_products = fetch_products()
        categories = fetch_categories()
        manufacturers = fetch_manufacturers()

        max_price_val = params.get("max_price", [""])[0].strip()
        shown_items = all_products
        if max_price_val:
            try:
                shown_items = filter_by_max_price(all_products, float(max_price_val))
            except ValueError:
                max_price_val = ""

        messages = {
            "reg_ok": ("ok", "Регистрация выполнена."),
            "reg_short": ("err", "Логин от 2 символов, пароль от 4 символов."),
            "reg_exists": ("err", "Такой логин уже занят."),
            "login_ok": ("ok", "Вход выполнен."),
            "login_err": ("err", "Неверный логин или пароль."),
            "logged_out": ("info", "Выход выполнен."),
            "no_access": ("err", "Доступно только администратору."),
            "min_ok": ("ok", "Минимальная цена обновлена в БД."),
            "disc_ok": ("ok", "Скидка применена в БД."),
            "added_ok": ("ok", "Товар добавлен в БД."),
            "cat_ok": ("ok", "Категория добавлена."),
            "man_ok": ("ok", "Производитель добавлен."),
            "bad_input": ("err", "Проверь введённые данные."),
        }
        msg_code = params.get("msg", [""])[0]
        banner_html = ""
        if msg_code in messages:
            kind, text = messages[msg_code]
            banner_html = f'<div class="banner {kind}">{html.escape(text)}</div>'

        rows_html = ""
        for item in shown_items:
            warranty_text = (
                f"{item['warranty_months']} мес."
                if item["warranty_months"] is not None
                else "—"
            )
            rows_html += f"""
            <tr>
              <td><strong>{html.escape(str(item['model']))}</strong></td>
              <td>{html.escape(str(item['category_name']))}</td>
              <td>{html.escape(str(item['manufacturer_name']))}</td>
              <td>{html.escape(warranty_text)}</td>
              <td class="price">{html.escape(str(item['price']))} ₽</td>
            </tr>
            """

        if not rows_html:
            rows_html = '<tr><td colspan="5" class="empty">Товаров по заданному бюджету не найдено.</td></tr>'

        if current_user:
            header_account = f"""
            <div class="user-pill">
              <span>{html.escape(current_user['login'])} ({html.escape(current_user['role_name'])})</span>
              <form method="post" class="inline-form">
                <input type="hidden" name="action" value="logout">
                <button type="submit" class="btn-soft">Выйти</button>
              </form>
            </div>
            """
            auth_section = ""
        else:
            header_account = '<div class="user-pill"><span>Гость</span></div>'
            auth_section = """
            <section class="card">
              <h2>Вход и регистрация</h2>
              <div class="two-cols">
                <form method="post" class="stack-form">
                  <div class="form-title">Вход</div>
                  <input type="hidden" name="action" value="login">
                  <input type="text" name="login" placeholder="Логин" required>
                  <input type="password" name="password" placeholder="Пароль" required>
                  <button type="submit" class="btn-primary">Войти</button>
                </form>

                <form method="post" class="stack-form">
                  <div class="form-title">Регистрация</div>
                  <input type="hidden" name="action" value="register">
                  <input type="text" name="login" placeholder="Логин" required>
                  <input type="password" name="password" placeholder="Пароль (от 4 символов)" required>
                  <button type="submit" class="btn-soft">Зарегистрироваться</button>
                </form>
              </div>
            </section>
            """

        if is_admin:
            cat_options = "".join(
                f'<option value="{c["id"]}">{html.escape(str(c["name"]))}</option>'
                for c in categories
            )
            man_options = "".join(
                f'<option value="{m["id"]}">{html.escape(str(m["name"]))}</option>'
                for m in manufacturers
            )
            admin_section = f"""
            <section class="card admin-card">
              <h2>Панель администратора</h2>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="min_price">
                <input type="number" step="any" name="min_price" placeholder="Минимальная цена" required>
                <button type="submit" class="btn-primary">Поднять цены</button>
              </form>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="discount">
                <input type="number" step="any" name="discount" placeholder="Скидка, %" required>
                <input type="number" step="any" name="min_disc" placeholder="От суммы (необязательно)">
                <button type="submit" class="btn-primary">Применить скидку</button>
              </form>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="add_product">
                <input type="text" name="model" placeholder="Модель товара" required>
                <input type="number" step="0.01" name="price" placeholder="Цена" required>
                <input type="number" name="warranty_months" placeholder="Гарантия (мес.)">
                <select name="category_id" required>{cat_options}</select>
                <select name="manufacturer_id" required>{man_options}</select>
                <button type="submit" class="btn-primary">Добавить товар</button>
              </form>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="add_category">
                <input type="text" name="name" placeholder="Новая категория" required>
                <button type="submit" class="btn-soft">Добавить категорию</button>
              </form>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="add_manufacturer">
                <input type="text" name="name" placeholder="Новый производитель" required>
                <button type="submit" class="btn-soft">Добавить производителя</button>
              </form>
            </section>
            """
        else:
            admin_section = ""

        page = f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Tech Shop</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #fff4f8;
      color: #2b1822;
      padding: 28px 16px 60px;
    }}
    .wrap {{
      max-width: 920px;
      margin: 0 auto;
    }}
    header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 20px;
    }}
    h1 {{
      margin: 0;
      font-size: 26px;
      color: #6b143b;
    }}
    .subtitle {{
      margin: 4px 0 0;
      color: #8c4a67;
      font-size: 14px;
    }}
    h2 {{
      margin: 0 0 12px;
      font-size: 18px;
      color: #6b143b;
    }}
    .card {{
      background: #ffffff;
      border: 1px solid #f4c2d5;
      border-radius: 14px;
      padding: 18px 20px;
      margin-bottom: 16px;
    }}
    .admin-card {{
      border-color: #e88fb2;
    }}
    .user-pill {{
      background: #ffffff;
      border: 1px solid #f4c2d5;
      border-radius: 999px;
      padding: 6px 14px;
      font-size: 13px;
      color: #6b143b;
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .inline-form {{ margin: 0; display: inline; }}
    .row-form {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      align-items: center;
    }}
    .row-form + .row-form {{ margin-top: 10px; }}
    .two-cols {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 14px;
    }}
    .stack-form {{
      display: flex;
      flex-direction: column;
      gap: 10px;
      background: #fff9fb;
      padding: 14px;
      border-radius: 12px;
      border: 1px solid #f8d7e4;
    }}
    .form-title {{
      font-weight: 600;
      color: #6b143b;
      font-size: 14px;
    }}
    input, select {{
      background: #ffffff;
      border: 1px solid #eab3c8;
      color: #2b1822;
      padding: 9px 12px;
      border-radius: 10px;
      font-size: 14px;
      flex: 1;
      min-width: 140px;
    }}
    input:focus, select:focus {{
      outline: none;
      border-color: #d6336c;
    }}
    button {{
      border: none;
      border-radius: 10px;
      padding: 9px 15px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
    }}
    .btn-primary {{
      background: #d6336c;
      color: #ffffff;
    }}
    .btn-primary:hover {{ background: #b82558; }}
    .btn-soft {{
      background: #fce3ed;
      color: #6b143b;
      padding: 7px 12px;
      font-size: 13px;
    }}
    .btn-soft:hover {{ background: #f9cade; }}
    .reset-link {{
      color: #8c4a67;
      font-size: 14px;
      text-decoration: none;
      padding: 0 4px;
    }}
    .reset-link:hover {{ text-decoration: underline; }}
    table {{
      width: 100%;
      border-collapse: collapse;
    }}
    th, td {{
      padding: 11px 12px;
      border-bottom: 1px solid #f9dce7;
      text-align: left;
      font-size: 14px;
    }}
    th {{
      color: #8c4a67;
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    tr:last-child td {{ border-bottom: none; }}
    .price, th:last-child {{
      text-align: right;
    }}
    .price {{
      font-weight: 700;
      color: #b82558;
      font-variant-numeric: tabular-nums;
    }}
    .empty {{
      text-align: center;
      color: #8c4a67;
      padding: 20px;
    }}
    .banner {{
      padding: 11px 15px;
      border-radius: 12px;
      margin-bottom: 16px;
      font-size: 14px;
    }}
    .banner.ok {{ background: #e6f7ed; border: 1px solid #9ad6b0; color: #1b5e34; }}
    .banner.err {{ background: #fde8ec; border: 1px solid #f2a7b5; color: #8a1932; }}
    .banner.info {{ background: #fce8f1; border: 1px solid #f3b5cf; color: #6b143b; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Tech Shop</h1>
        <p class="subtitle">Каталог товаров, категории, производители и управление ценами</p>
      </div>
      {header_account}
    </header>

    {banner_html}

    {auth_section}

    <section class="card">
      <h2>Фильтр по бюджету</h2>
      <form method="get" class="row-form">
        <input type="number" step="any" name="max_price" value="{html.escape(max_price_val)}" placeholder="Максимальная цена">
        <button type="submit" class="btn-primary">Применить</button>
        <a href="/" class="reset-link">Сбросить</a>
      </form>
    </section>

    <section class="card">
      <h2>Каталог</h2>
      <table>
        <thead>
          <tr>
            <th>Модель</th>
            <th>Категория</th>
            <th>Производитель</th>
            <th>Гарантия</th>
            <th>Цена</th>
          </tr>
        </thead>
        <tbody>
          {rows_html}
        </tbody>
      </table>
    </section>

    {admin_section}
  </div>
</body>
</html>"""

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode("utf-8"))

    def log_message(self, format: str, *args) -> None:
        """Отключает вывод каждого HTTP-запроса в консоль."""
        return


if __name__ == "__main__":
    ensure_default_roles()
    server = HTTPServer(("127.0.0.1", 8000), ShopHandler)
    print("Сервер запущен: http://127.0.0.1:8000")
    server.serve_forever()