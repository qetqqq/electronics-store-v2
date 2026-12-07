from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Union
from db import get_connection


def _to_money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_price(value) -> Union[int, float]:
    """Убирает .00 у целых значений цены."""
    dec = _to_money(value)
    if dec == dec.to_integral_value():
        return int(dec)
    return float(dec)


def fetch_products() -> list[dict]:
    """Загружает товары с названиями категории и производителя."""
    with get_connection() as conn:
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


def add_product(
        model: str,
        price: float,
        warranty_months: Optional[int],
        category_id: int,
        manufacturer_id: int,
) -> None:
    """Добавляет товар в таблицу products."""
    if not model or price < 0 or category_id <= 0 or manufacturer_id <= 0:
        raise ValueError("Некорректные данные товара")

    price_dec = _to_money(price)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO products (model, price, warranty_months, category_id, manufacturer_id)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (model, price_dec, warranty_months, category_id, manufacturer_id),
            )


def raise_prices_below_db(min_price: float) -> None:
    """Поднимает цену товаров ниже min_price до заданного порога."""
    min_dec = _to_money(min_price)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE products SET price = %s WHERE price < %s",
                (min_dec, min_dec),
            )


def cap_prices_above_db(max_price: float) -> None:
    """Снижает цену товаров выше max_price до заданного максимума."""
    if max_price < 0:
        raise ValueError("Максимальная цена не может быть отрицательной")
    max_dec = _to_money(max_price)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE products SET price = %s WHERE price > %s",
                (max_dec, max_dec),
            )


def apply_discount_db(
        discount_percent: float,
        min_price_to_discount: float = 0,
        round_to_int: bool = True,
) -> None:
    """Применяет скидку в процентах к товарам с ценой не ниже min_price_to_discount."""
    if not 0 <= discount_percent <= 100:
        raise ValueError("Скидка должна быть от 0 до 100%")

    min_dec = _to_money(min_price_to_discount)
    factor = Decimal("1") - (Decimal(str(discount_percent)) / Decimal("100"))

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, price FROM products WHERE price >= %s",
                (min_dec,),
            )
            for row in cur.fetchall():
                new_price = Decimal(str(row["price"])) * factor
                quant = Decimal("1") if round_to_int else Decimal("0.01")
                final_price = new_price.quantize(quant, rounding=ROUND_HALF_UP)
                cur.execute(
                    "UPDATE products SET price = %s WHERE id = %s",
                    (final_price, row["id"]),
                )


def filter_by_max_price(products: list[dict], max_price: float) -> list[dict]:
    """Фильтрует товары по бюджету и сортирует по возрастанию цены."""
    max_dec = Decimal(str(max_price))
    filtered = [item for item in products if Decimal(str(item["price"])) <= max_dec]
    return sorted(filtered, key=lambda item: Decimal(str(item["price"])))