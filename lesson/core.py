from contextlib import contextmanager
import re
import sqlite3
from uuid import uuid4


class Problem(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.status = status


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value):
        raise Problem('invalid-id', '标识须为 1 至 80 个字母、数字、连字符或下划线。')
    return value


def new_id():
    return uuid4().hex


def field(fields, name):
    values = fields.get(name, [])
    if len(values) != 1 or not values[0].strip():
        raise Problem('invalid-field', f'请提交一个有效的 {name} 字段。')
    return values[0].strip()


@contextmanager
def database(path):
    conn = sqlite3.connect(path, timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA foreign_keys = ON')
        yield conn
    finally:
        conn.close()


@contextmanager
def write_transaction(conn):
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        yield
