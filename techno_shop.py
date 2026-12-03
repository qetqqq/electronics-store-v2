def raise_prices_below(products: list[dict], min_price: int | float) -> list[dict]:
    """Поднимает цену каждого товара до min_price, если она меньше порога."""
    for item in products:
        if item["price"] < min_price:
            item["price"] = min_price
    return products


if __name__ == "__main__":
    sample_items = [
        {"name": "Cable", "price": 100},
        {"name": "Adapter", "price": 200},
        {"name": "Hub", "price": 800},
    ]
    print(raise_prices_below(sample_items, 500))