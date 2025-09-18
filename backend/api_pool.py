"""Compatibility wrapper for API connection pooling utilities."""

from backend.api.api_pool import APIConnectionPool, get_global_pool, close_global_pool

__all__ = ["APIConnectionPool", "get_global_pool", "close_global_pool"]
