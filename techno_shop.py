from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
from typing import Optional
import html
import pymysql

from auth import create_session, destroy_session, get_current_user, hash_password, verify_password
from catalog import (
    add_product,
    apply_discount_db,
    cap_prices_above_db,
    fetch_products,
    filter_by_max_price,
    raise_prices_below_db,
)
from config import COOKIE_AUTH
from db import (
    add_category,
    add_manufacturer,
    create_user,
    ensure_default_roles,
    fetch_categories,
    fetch_manufacturers,
    find_user_by_login,
    get_role_id,
)
from views import render_shop_page


class ShopHandler(BaseHTTPRequestHandler):
    """HTTP-обработчик запросов приложения."""

    def _redirect(self, url: str, extra_headers: Optional[dict] = None) -> None:
        body = f'<meta http-equiv="refresh" content="0;url={html.escape(url)}">'
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_POST(self) -> None:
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
            if find_user_by_login(login):
                self._redirect("/?msg=reg_exists")
                return

            user_role_id = get_role_id("User")
            new_user_id = create_user(login, hash_password(password), user_role_id)
            token = create_session(new_user_id)
            self._redirect(
                "/?msg=reg_ok",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}={token}; Path=/; HttpOnly"},
            )
            return

        if action == "login":
            login = form.get("login", [""])[0].strip()
            password = form.get("password", [""])[0]
            user = find_user_by_login(login)
            if not user or not verify_password(password, user["password"]):
                self._redirect("/?msg=login_err")
                return

            token = create_session(int(user["id"]))
            self._redirect(
                "/?msg=login_ok",
                extra_headers={"Set-Cookie": f"{COOKIE_AUTH}={token}; Path=/; HttpOnly"},
            )
            return

        if action == "logout":
            destroy_session(self.headers)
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
            elif action == "max_price_cap":
                val = float(form.get("max_price_cap", ["0"])[0])
                cap_prices_above_db(val)
                msg = "max_ok"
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
                add_product(model, price, warranty, category_id, manufacturer_id)
                msg = "added_ok"
            elif action == "add_category":
                name = form.get("name", [""])[0].strip()
                if not name:
                    raise ValueError("Пустое название категории")
                add_category(name)
                msg = "cat_ok"
            elif action == "add_manufacturer":
                name = form.get("name", [""])[0].strip()
                if not name:
                    raise ValueError("Пустое название производителя")
                add_manufacturer(name)
                msg = "man_ok"
            else:
                msg = "unknown"
        except (ValueError, pymysql.MySQLError):
            msg = "bad_input"

        self._redirect(f"/?msg={msg}")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        current_user = get_current_user(self.headers)

        all_products = fetch_products()
        categories = fetch_categories()
        manufacturers = fetch_manufacturers()

        max_price_filter = params.get("max_price", [""])[0].strip()
        shown_items = all_products
        if max_price_filter:
            try:
                shown_items = filter_by_max_price(all_products, float(max_price_filter))
            except ValueError:
                max_price_filter = ""

        msg_code = params.get("msg", [""])[0]
        page = render_shop_page(
            products=shown_items,
            categories=categories,
            manufacturers=manufacturers,
            current_user=current_user,
            max_price_filter=max_price_filter,
            msg_code=msg_code,
        )

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode("utf-8"))

    def log_message(self, format: str, *args) -> None:
        return


if __name__ == "__main__":
    ensure_default_roles()
    server = HTTPServer(("127.0.0.1", 8000), ShopHandler)
    print("Сервер запущен: http://127.0.0.1:8000")
    server.serve_forever()