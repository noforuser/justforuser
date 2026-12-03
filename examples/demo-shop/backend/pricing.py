import os


def calculate_total(items):
    """Order total with bulk discount and tax."""
    subtotal = 0
    for item in items:
        if item["quantity"] <= 0:
            continue
        subtotal += item["price"] * item["quantity"]
    discount = 0
    if subtotal > 500:
        discount = subtotal * 0.1
    tax_rate = float(os.getenv("TAX_RATE", "0.18"))
    return round((subtotal - discount) * (1 + tax_rate), 2)
