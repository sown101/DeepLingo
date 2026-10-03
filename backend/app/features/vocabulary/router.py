"""Retired legacy vocabulary HTTP surface (6B-1B).

No active Flutter V2/React caller uses this router. Handlers and unsafe authority
contracts were removed; this empty import facade cannot re-enable them on remount.
Use the authenticated learner-safe V3 APIs. No legacy HTTP compatibility is kept.
"""
from fastapi import APIRouter

router = APIRouter()
