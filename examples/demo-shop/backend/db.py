import os

import psycopg


def get_conn():
    return psycopg.connect(os.getenv("DATABASE_URL"))


def fetch_one(sql, params):
    with get_conn() as conn:
        return conn.execute(sql, params).fetchone()


def fetch_all(sql, params=()):
    with get_conn() as conn:
        return conn.execute(sql, params).fetchall()
