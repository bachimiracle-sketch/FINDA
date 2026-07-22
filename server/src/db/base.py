"""Declarative base for all ORM models.

Every model lives under src/models/, one file per aggregate, and imports
Base from here. No route or repository builds SQL as a string — see
ARCHITECTURE.md §2/§4/§10 for why (v1's `dashboard.py` f-string-interpolated
scope filters directly into `text()` queries).
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
