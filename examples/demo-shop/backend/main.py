from fastapi import FastAPI

from db import fetch_all, fetch_one
from pricing import calculate_total

app = FastAPI()


@app.get("/api/users/{user_id}")
def get_user(user_id: int):
    row = fetch_one("SELECT id, email, full_name FROM users WHERE id = %s", (user_id,))
    return {"id": row[0], "email": row[1], "full_name": row[2]}


@app.get("/api/orders")
def list_orders():
    rows = fetch_all("SELECT id, user_id, total_price, status FROM orders ORDER BY id DESC")
    return [{"id": r[0], "user_id": r[1], "total_price": r[2], "status": r[3]} for r in rows]


@app.post("/api/orders")
def create_order(payload: dict):
    total = calculate_total(payload["items"])
    row = fetch_one(
        "INSERT INTO orders (user_id, total_price, status) VALUES (%s, %s, 'pending') RETURNING id",
        (payload["user_id"], total),
    )
    return {"id": row[0], "total_price": total}
