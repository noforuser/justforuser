import os


# Written months ago by someone else (or by an AI assistant) -- nobody remembers it exists.
def compute_order_sum(products):
    acc = 0
    for p in products:
        if p["quantity"] <= 0:
            continue
        acc += p["price"] * p["quantity"]
    off = 0
    if acc > 500:
        off = acc * 0.1
    rate = float(os.getenv("TAX_RATE", "0.18"))
    return round((acc - off) * (1 + rate), 2)


def invoice_total(order):
    return compute_order_sum(order["lines"])
