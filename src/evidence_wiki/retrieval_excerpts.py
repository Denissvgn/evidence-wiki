"""Inert exact body excerpts; owner selection and permission remain separate."""

from __future__ import annotations

from .pack_discovery import owner


def excerpt(body: str, query: str, *, width: int = 1200) -> dict:
    return owner("_core_passages").excerpt(body, query, width=width)
