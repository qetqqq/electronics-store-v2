from http.server import HTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse
from typing import Optional
import hashlib
import hmac
import html
import json
import os
import secrets
import time


DATA_FILE = "shop_data.json"
COOKIE_AUTH = "ts_session"

# Стартовый каталог, если shop_data.json ещё не создан
DEFAULT_CATALOG = [
    {"id": 1, "name": "Cable", "price": 100},
    {"id": 2, "name": "Adapter", "price": 200},
    {"id": 3, "name": "Hub", "price": 800},
    {"id": 4, "name": "Keyboard", "price": 1500},
]


def hash_password(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    """Хеширует пароль с солью через PBKDF2."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return salt, digest.hex()


def verify_password(password: str, salt: str, expected_hex: str) -> bool:
    """Сравнивает хеш пароля безопасно."""
    _, actual_hex = hash_password(password, salt)
    return hmac.compare_digest(actual_hex, expected_hex)


def load_state() -> dict:
    """Загружает пользователей, товары, отзывы и сессии из JSON."""
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            data.setdefault("users", {})
            data.setdefault("products", [item.copy() for item in DEFAULT_CATALOG])
            data.setdefault("comments", [])
            data.setdefault("sessions", {})
            data.setdefault("next_product_id", 5)
            data.setdefault("next_comment_id", 1)
            return data

    return {
        "users": {},
        "products": [item.copy() for item in DEFAULT_CATALOG],
        "comments": [],
        "sessions": {},
        "next_product_id": 5,
        "next_comment_id": 1,
    }


def save_state(state: dict) -> None:
    """Сохраняет состояние магазина в shop_data.json."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


STATE = load_state()


def raise_prices_below(products: list[dict], min_price: float) -> list[dict]:
    """Поднимает цену каждого товара до min_price, если она ниже порога."""
    for item in products:
        if item["price"] < min_price:
            item["price"] = min_price
    return products


def apply_discount(
        products: list[dict],
        discount_percent: float,
        min_price_to_discount: float = 0,
        round_to_int: bool = True,
) -> list[dict]:
    """Снижает цену товаров на discount_percent для позиций от min_price_to_discount."""
    if not 0 <= discount_percent <= 100:
        raise ValueError("Скидка должна быть от 0 до 100%")

    factor = 1 - (discount_percent / 100)
    for item in products:
        if item["price"] >= min_price_to_discount:
            new_price = item["price"] * factor
            item["price"] = round(new_price) if round_to_int else round(new_price, 2)
    return products


def filter_by_max_price(products: list[dict], max_price: float) -> list[dict]:
    """Возвращает товары не дороже max_price, отсортированные по цене."""
    filtered = [item for item in products if item["price"] <= max_price]
    return sorted(filtered, key=lambda item: item["price"])


def get_current_user(headers) -> Optional[dict]:
    """Возвращает текущего пользователя по cookie сессии или None."""
    cookie_header = headers.get("Cookie")
    if not cookie_header:
        return None
    cookie = SimpleCookie()
    cookie.load(cookie_header)
    morsel = cookie.get(COOKIE_AUTH)
    if morsel is None:
        return None

    username = STATE["sessions"].get(morsel.value)
    if not username:
        return None
    return STATE["users"].get(username)


class ShopHandler(BaseHTTPRequestHandler):
    """Обработчик запросов для веб-версии магазина."""

    def _redirect(self, url: str, extra_headers: Optional[dict] = None) -> None:
        """Перенаправляет на нужный адрес после POST-запроса."""
        body = f'<meta http-equiv="refresh" content="0;url={html.escape(url)}">'
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_POST(self) -> None:
        """Обрабатывает вход, регистрацию, отзывы и управление каталогом."""
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8")
        form = parse_qs(raw_body)
        action = form.get("action", [""])[0]

        # Регистрация: первый аккаунт получает роль admin
        if action == "register":
            username = form.get("username", [""])[0].strip()
            password = form.get("password", [""])[0]
            if len(username) < 2 or len(password) < 4:
                self._redirect("/?msg=reg_short")
                return
            if username in STATE["users"]:
                self._redirect("/?msg=reg_exists")
                return

            salt, pw_hash = hash_password(password)
            role = "admin" if len(STATE["users"]) == 0 else "user"
            STATE["users"][username] = {
                "username": username,
                "salt": salt,
                "password_hash": pw_hash,
                "role": role,
            }
            token = secrets.token_hex(24)
            STATE["sessions"][token] = username
            save_state(STATE)
            self._redirect(
                "/?msg=reg_ok",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}={token}; Path=/; HttpOnly"},
            )
            return

        # Вход
        if action == "login":
            username = form.get("username", [""])[0].strip()
            password = form.get("password", [""])[0]
            user = STATE["users"].get(username)
            if not user or not verify_password(password, user["salt"], user["password_hash"]):
                self._redirect("/?msg=login_err")
                return

            token = secrets.token_hex(24)
            STATE["sessions"][token] = username
            save_state(STATE)
            self._redirect(
                "/?msg=login_ok",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}={token}; Path=/; HttpOnly"},
            )
            return

        # Выход
        if action == "logout":
            cookie_header = self.headers.get("Cookie")
            if cookie_header:
                cookie = SimpleCookie()
                cookie.load(cookie_header)
                morsel = cookie.get(COOKIE_AUTH)
                if morsel and morsel.value in STATE["sessions"]:
                    del STATE["sessions"][morsel.value]
                    save_state(STATE)
            self._redirect(
                "/?msg=logged_out",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}=; Path=/; Max-Age=0"},
            )
            return

        current_user = get_current_user(self.headers)

        # Новый отзыв к товару
        if action == "add_comment":
            if not current_user:
                self._redirect("/?msg=need_login")
                return
            try:
                product_id = int(form.get("product_id", ["0"])[0])
            except ValueError:
                self._redirect("/?msg=bad_input")
                return
            text = form.get("text", [""])[0].strip()
            product_exists = any(p["id"] == product_id for p in STATE["products"])
            if not text or not product_exists:
                self._redirect("/?msg=empty_comment")
                return

            STATE["comments"].append(
                {
                    "id": STATE["next_comment_id"],
                    "product_id": product_id,
                    "author": current_user["username"],
                    "text": text,
                    "created_at": time.strftime("%d.%m %H:%M"),
                }
            )
            STATE["next_comment_id"] += 1
            save_state(STATE)
            self._redirect("/?msg=comment_ok")
            return

        # Удаление отзыва (своего или любого для админа)
        if action == "delete_comment":
            if not current_user:
                self._redirect("/?msg=need_login")
                return
            try:
                comment_id = int(form.get("comment_id", ["0"])[0])
            except ValueError:
                self._redirect("/?msg=bad_input")
                return
            target = next((c for c in STATE["comments"] if c["id"] == comment_id), None)
            if target and (target["author"] == current_user["username"] or current_user["role"] == "admin"):
                STATE["comments"] = [c for c in STATE["comments"] if c["id"] != comment_id]
                save_state(STATE)
                self._redirect("/?msg=comment_del")
            else:
                self._redirect("/?msg=no_access")
            return

        # Действия админа
        if not current_user or current_user.get("role") != "admin":
            self._redirect("/?msg=no_access")
            return

        try:
            if action == "reset":
                STATE["products"] = [item.copy() for item in DEFAULT_CATALOG]
                STATE["next_product_id"] = 5
                msg = "reset_ok"
            elif action == "min_price":
                val = float(form.get("min_price", ["0"])[0])
                raise_prices_below(STATE["products"], val)
                msg = "min_ok"
            elif action == "discount":
                disc = float(form.get("discount", ["0"])[0])
                min_disc_raw = form.get("min_disc", [""])[0].strip()
                min_disc = float(min_disc_raw) if min_disc_raw else 0.0
                apply_discount(STATE["products"], disc, min_disc)
                msg = "disc_ok"
            elif action == "add_product":
                name = form.get("name", [""])[0].strip()
                price = float(form.get("price", ["0"])[0])
                if not name or price < 0:
                    raise ValueError("Некорректный товар")
                clean_price = round(price, 2) if price % 1 else int(price)
                STATE["products"].append(
                    {"id": STATE["next_product_id"], "name": name, "price": clean_price}
                )
                STATE["next_product_id"] += 1
                msg = "added_ok"
            else:
                msg = "unknown"
        except ValueError:
            msg = "bad_input"

        save_state(STATE)
        self._redirect(f"/?msg={msg}")

    def do_GET(self) -> None:
        """Рендерит страницу магазина в нежно-розовом оформлении."""
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        current_user = get_current_user(self.headers)
        is_admin = bool(current_user and current_user.get("role") == "admin")

        max_price_val = params.get("max_price", [""])[0].strip()
        shown_items = STATE["products"]
        if max_price_val:
            try:
                shown_items = filter_by_max_price(STATE["products"], float(max_price_val))
            except ValueError:
                max_price_val = ""

        messages = {
            "reg_ok": ("ok", "Аккаунт создан! Если ты первая — у тебя теперь права админа."),
            "reg_short": ("err", "Имя от 2 символов, пароль от 4 символов."),
            "reg_exists": ("err", "Такое имя уже занято, попробуй другое."),
            "login_ok": ("ok", "С возвращением! Ты вошла в аккаунт."),
            "login_err": ("err", "Неверное имя или пароль."),
            "logged_out": ("info", "Ты вышла из аккаунта."),
            "need_login": ("err", "Сначала войди или зарегистрируйся, чтобы оставить отзыв."),
            "no_access": ("err", "Это действие доступно только администратору."),
            "min_ok": ("ok", "Минимальная цена обновлена."),
            "disc_ok": ("ok", "Скидка применена."),
            "reset_ok": ("info", "Каталог вернулся к исходным товарам."),
            "added_ok": ("ok", "Новый товар добавлен."),
            "comment_ok": ("ok", "Отзыв добавлен."),
            "comment_del": ("info", "Отзыв удалён."),
            "empty_comment": ("err", "Напиши текст отзыва и выбери товар."),
            "bad_input": ("err", "Проверь числа в форме (скидка от 0 до 100)."),
        }
        msg_code = params.get("msg", [""])[0]
        banner_html = ""
        if msg_code in messages:
            kind, text = messages[msg_code]
            banner_html = f'<div class="banner {kind}">{html.escape(text)}</div>'

        cards_html = ""
        for item in shown_items:
            pid = item["id"]
            item_comments = [c for c in STATE["comments"] if c["product_id"] == pid]
            if item_comments:
                comments_list_html = ""
                for c in item_comments:
                    can_del = bool(
                        current_user
                        and (c["author"] == current_user["username"] or is_admin)
                    )
                    del_btn = ""
                    if can_del:
                        del_btn = f"""
                        <form method="post" class="inline-form">
                          <input type="hidden" name="action" value="delete_comment">
                          <input type="hidden" name="comment_id" value="{c['id']}">
                          <button type="submit" class="btn-del" title="Удалить">×</button>
                        </form>
                        """
                    comments_list_html += f"""
                    <div class="comment-item">
                      <div class="comment-top">
                        <span class="comment-author">{html.escape(c['author'])}</span>
                        <span class="comment-meta">{html.escape(c['created_at'])} {del_btn}</span>
                      </div>
                      <p class="comment-text">{html.escape(c['text'])}</p>
                    </div>
                    """
            else:
                comments_list_html = '<p class="no-comments">Отзывов пока нет — напиши первой.</p>'

            cards_html += f"""
            <article class="product-card">
              <div class="product-head">
                <span class="product-name">{html.escape(str(item['name']))}</span>
                <span class="product-price">{html.escape(str(item['price']))} ₽</span>
              </div>
              <div class="comments-box">
                {comments_list_html}
              </div>
            </article>
            """

        if not cards_html:
            cards_html = '<div class="card empty">Под такой бюджет ничего не нашлось.</div>'

        if STATE["products"]:
            all_options = "".join(
                f'<option value="{p["id"]}">{html.escape(str(p["name"]))}</option>'
                for p in STATE["products"]
            )
            comment_form_html = f"""
            <section class="card">
              <h2>Оставить отзыв</h2>
              <form method="post" class="row-form">
                <input type="hidden" name="action" value="add_comment">
                <select name="product_id" required>{all_options}</select>
                <input type="text" name="text" placeholder="Как тебе штучка? Напиши отзыв..." required>
                <button type="submit" class="btn-primary">Отправить</button>
              </form>
            </section>
            """
        else:
            comment_form_html = ""

        if current_user:
            role_label = "админ" if is_admin else "покупатель"
            header_account = f"""
            <div class="user-pill">
              <span>{html.escape(current_user['username'])} · <em>{role_label}</em></span>
              <form method="post" class="inline-form">
                <input type="hidden" name="action" value="logout">
                <button type="submit" class="btn-soft">Выйти</button>
              </form>
            </div>
            """
            auth_section = ""
        else:
            header_account = '<div class="user-pill"><span>Гость</span></div>'
            first_hint = (
                "Первый зарегистрированный аккаунт автоматически станет админом."
                if len(STATE["users"]) == 0
                else "Войди в свой аккаунт или создай новый."
            )
            auth_section = f"""
            <section class="card">
              <h2>Вход или регистрация</h2>
              <p class="hint">{first_hint}</p>
              <div class="two-cols">
                <form method="post" class="stack-form">
                  <div class="form-title">Вход</div>
                  <input type="hidden" name="action" value="login">
                  <input type="text" name="username" placeholder="Имя пользователя" required>
                  <input type="password" name="password" placeholder="Пароль" required>
                  <button type="submit" class="btn-primary">Войти</button>
                </form>

                <form method="post" class="stack-form">
                  <div class="form-title">Регистрация</div>
                  <input type="hidden" name="action" value="register">
                  <input type="text" name="username" placeholder="Придумай имя" required>
                  <input type="password" name="password" placeholder="Пароль (от 4 символов)" required>
                  <button type="submit" class="btn-accent">Создать аккаунт</button>
                </form>
              </div>
            </section>
            """

        if is_admin:
            admin_section = """
            <section class="card admin-card">
              <h2>Управление ценами и каталогом</h2>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="min_price">
                <input type="number" step="any" name="min_price" placeholder="Поднять цены ниже (напр. 500)" required>
                <button type="submit" class="btn-primary">Поднять до порога</button>
              </form>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="discount">
                <input type="number" step="any" name="discount" placeholder="Скидка % (0–100)" required>
                <input type="number" step="any" name="min_disc" placeholder="От цены (необяз.)">
                <button type="submit" class="btn-accent">Сделать скидку</button>
              </form>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="add_product">
                <input type="text" name="name" placeholder="Название товара" required>
                <input type="number" step="any" name="price" placeholder="Цена ₽" required>
                <button type="submit" class="btn-primary">Добавить товар</button>
              </form>

              <form method="post" class="row-form">
                <input type="hidden" name="action" value="reset">
                <button type="submit" class="btn-soft">Вернуть базовый каталог</button>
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
  <title>Techno Shop</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: linear-gradient(180deg, #fff5f8 0%, #fde8ef 100%);
      color: #3b1f2b;
      min-height: 100vh;
      padding: 28px 16px 60px;
    }}
    .wrap {{
      max-width: 780px;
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
      font-size: 28px;
      color: #831843;
    }}
    .subtitle {{
      margin: 4px 0 0;
      color: #9d4b6c;
      font-size: 14px;
    }}
    h2 {{
      margin: 0 0 12px;
      font-size: 18px;
      color: #831843;
    }}
    .card {{
      background: #ffffff;
      border: 1px solid #f7c6d7;
      border-radius: 18px;
      padding: 20px;
      margin-bottom: 16px;
      box-shadow: 0 8px 24px rgba(190, 24, 93, 0.07);
    }}
    .admin-card {{
      background: #fff9fb;
      border-color: #f49cbb;
    }}
    .user-pill {{
      background: #ffffff;
      border: 1px solid #f4a8c2;
      border-radius: 999px;
      padding: 7px 14px;
      font-size: 13px;
      color: #831843;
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
      gap: 16px;
    }}
    .stack-form {{
      display: flex;
      flex-direction: column;
      gap: 10px;
      background: #fff7fa;
      padding: 14px;
      border-radius: 14px;
      border: 1px solid #fbd5e2;
    }}
    .form-title {{
      font-weight: 600;
      color: #9d174d;
      font-size: 15px;
    }}
    input, select {{
      background: #fff9fb;
      border: 1px solid #f3b6cb;
      color: #3b1f2b;
      padding: 10px 12px;
      border-radius: 11px;
      font-size: 14px;
      flex: 1;
      min-width: 140px;
    }}
    input:focus, select:focus {{
      outline: none;
      border-color: #ec4899;
      box-shadow: 0 0 0 3px rgba(236, 72, 153, 0.15);
    }}
    button {{
      border: none;
      border-radius: 11px;
      padding: 10px 16px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
    }}
    .btn-primary {{
      background: #ec4899;
      color: #ffffff;
    }}
    .btn-primary:hover {{ background: #db2777; }}
    .btn-accent {{
      background: #f472b6;
      color: #ffffff;
    }}
    .btn-accent:hover {{ background: #e855a2; }}
    .btn-soft {{
      background: #fce7f3;
      color: #9d174d;
      padding: 7px 12px;
      font-size: 13px;
    }}
    .btn-soft:hover {{ background: #fbcfe8; }}
    .btn-del {{
      background: transparent;
      color: #be185d;
      padding: 0 4px;
      font-size: 16px;
      line-height: 1;
    }}
    .btn-del:hover {{ color: #831843; }}
    .reset-link {{
      color: #9d4b6c;
      font-size: 14px;
      text-decoration: none;
      padding: 0 4px;
    }}
    .reset-link:hover {{ text-decoration: underline; }}
    .products-grid {{
      display: grid;
      gap: 14px;
      margin-bottom: 16px;
    }}
    .product-card {{
      background: #ffffff;
      border: 1px solid #f7c6d7;
      border-radius: 18px;
      padding: 18px 20px;
      box-shadow: 0 6px 20px rgba(190, 24, 93, 0.06);
    }}
    .product-head {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      padding-bottom: 12px;
      border-bottom: 1px dashed #f5c2d4;
    }}
    .product-name {{
      font-size: 18px;
      font-weight: 700;
      color: #4a192c;
    }}
    .product-price {{
      font-size: 17px;
      font-weight: 700;
      color: #db2777;
    }}
    .comments-box {{
      margin-top: 12px;
    }}
    .comment-item {{
      background: #fff5f8;
      border-radius: 12px;
      padding: 9px 12px;
      margin-bottom: 8px;
    }}
    .comment-item:last-child {{ margin-bottom: 0; }}
    .comment-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 12px;
      margin-bottom: 3px;
    }}
    .comment-author {{
      font-weight: 600;
      color: #9d174d;
    }}
    .comment-meta {{
      color: #a6637e;
      display: flex;
      align-items: center;
      gap: 6px;
    }}
    .comment-text {{
      margin: 0;
      font-size: 14px;
      color: #3b1f2b;
      word-break: break-word;
    }}
    .no-comments {{
      margin: 0;
      font-size: 13px;
      color: #a6637e;
    }}
    .hint {{
      margin: -4px 0 14px;
      font-size: 13px;
      color: #9d4b6c;
    }}
    .empty {{
      text-align: center;
      color: #9d4b6c;
    }}
    .banner {{
      padding: 12px 16px;
      border-radius: 14px;
      margin-bottom: 16px;
      font-size: 14px;
      font-weight: 500;
    }}
    .banner.ok {{ background: #dcfce7; border: 1px solid #86efac; color: #166534; }}
    .banner.err {{ background: #ffe4e6; border: 1px solid #fda4af; color: #9f1239; }}
    .banner.info {{ background: #fce7f3; border: 1px solid #f9a8d4; color: #9d174d; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Techno Shop</h1>
        <p class="subtitle">Магазинчик с фильтром по бюджету, аккаунтами и отзывами</p>
      </div>
      {header_account}
    </header>

    {banner_html}

    {auth_section}

    <section class="card">
      <h2>Подобрать по бюджету</h2>
      <form method="get" class="row-form">
        <input type="number" step="any" name="max_price" value="{html.escape(max_price_val)}" placeholder="Хватит до скольких ₽? (напр. 750)">
        <button type="submit" class="btn-primary">Показать</button>
        <a href="/" class="reset-link">Сбросить</a>
      </form>
    </section>

    <div class="products-grid">
      {cards_html}
    </div>

    {comment_form_html}

    {admin_section}
  </div>
</body>
</html>"""

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode("utf-8"))

    def log_message(self, format: str, *args) -> None:
        """Не печатает служебные логи каждого запроса."""
        return


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 8000), ShopHandler)
    print("Сайт запущен: http://127.0.0.1:8000")
    server.serve_forever()