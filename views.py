import html
from typing import Optional

MESSAGES = {
    "reg_ok": ("ok", "Регистрация выполнена."),
    "reg_short": ("err", "Логин от 2 символов, пароль от 4 символов."),
    "reg_exists": ("err", "Такой логин уже занят."),
    "login_ok": ("ok", "Вход выполнен."),
    "login_err": ("err", "Неверный логин или пароль."),
    "logged_out": ("info", "Выход выполнен."),
    "no_access": ("err", "Доступно только администратору."),
    "min_ok": ("ok", "Минимальный порог цены применён."),
    "max_ok": ("ok", "Максимальный порог цены применён."),
    "disc_ok": ("ok", "Скидка применена."),
    "added_ok": ("ok", "Товар добавлен."),
    "cat_ok": ("ok", "Категория добавлена."),
    "man_ok": ("ok", "Производитель добавлен."),
    "bad_input": ("err", "Проверь введённые данные."),
}


def render_shop_page(
        products: list[dict],
        categories: list[dict],
        manufacturers: list[dict],
        current_user: Optional[dict],
        max_price_filter: str,
        msg_code: str,
) -> str:
    """Собирает HTML-страницу каталога и панели управления."""
    is_admin = bool(current_user and current_user.get("role_name") == "Admin")

    banner_html = ""
    if msg_code in MESSAGES:
        kind, text = MESSAGES[msg_code]
        banner_html = f'<div class="banner {kind}">{html.escape(text)}</div>'

    rows_html = ""
    for item in products:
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
            <input type="number" step="any" name="min_price" placeholder="Минимальный порог цены" required>
            <button type="submit" class="btn-primary">Заменить минимальное</button>
          </form>

          <form method="post" class="row-form">
            <input type="hidden" name="action" value="max_price_cap">
            <input type="number" step="any" name="max_price_cap" placeholder="Максимальный порог цены" required>
            <button type="submit" class="btn-primary">Заменить максимальное</button>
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

    return f"""<!doctype html>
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
        <input type="number" step="any" name="max_price" value="{html.escape(max_price_filter)}" placeholder="Максимальная цена">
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