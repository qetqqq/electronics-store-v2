def raise_prices_below(products: list[dict], min_price: float) -> list[dict]:
    """Поднимает цену каждого товара до min_price, если она меньше порога."""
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
    """Применяет скидку в процентах к товарам с ценой не ниже min_price_to_discount."""
    if not 0 <= discount_percent <= 100:
        raise ValueError("Скидка должна быть в диапазоне от 0 до 100%")

    factor = 1 - (discount_percent / 100)
    for item in products:
        if item["price"] >= min_price_to_discount:
            new_price = item["price"] * factor
            item["price"] = round(new_price) if round_to_int else round(new_price, 2)
    return products


def filter_by_max_price(products: list[dict], max_price: float) -> list[dict]:
    """Возвращает товары с ценой не выше max_price, отсортированные по возрастанию цены."""
    filtered = [item for item in products if item["price"] <= max_price]
    return sorted(filtered, key=lambda item: item["price"])