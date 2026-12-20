from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def _normalize_async_url(database_url: str) -> str:
    url = database_url.strip()
    if url.startswith("postgresql://"):
        return f"postgresql+asyncpg://{url.removeprefix('postgresql://')}"
    if url.startswith("postgres://"):
        return f"postgresql+asyncpg://{url.removeprefix('postgres://')}"
    return url


def _read_int_env(name: str, default: int, minimum: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer") from exc
    if value < minimum:
        raise ValueError(f"Environment variable {name} must be at least {minimum}")
    return value


def create_engine(
    database_url: str | None = None,
    pool_size: int | None = None,
    max_overflow: int | None = None,
    pool_recycle_seconds: int | None = None,
    pool_timeout_seconds: int | None = None,
    echo: bool = False,
) -> AsyncEngine:
    resolved_url = (
        database_url if database_url is not None else os.getenv("DATABASE_URL", "")
    ).strip()
    if not resolved_url:
        raise RuntimeError("DATABASE_URL must be provided or set in the environment")

    resolved_pool_size = (
        pool_size
        if pool_size is not None
        else _read_int_env("DB_POOL_SIZE", default=10, minimum=1)
    )
    resolved_max_overflow = (
        max_overflow
        if max_overflow is not None
        else _read_int_env("DB_MAX_OVERFLOW", default=20, minimum=0)
    )
    resolved_pool_recycle = (
        pool_recycle_seconds
        if pool_recycle_seconds is not None
        else _read_int_env("DB_POOL_RECYCLE_SECONDS", default=1800, minimum=1)
    )
    resolved_pool_timeout = (
        pool_timeout_seconds
        if pool_timeout_seconds is not None
        else _read_int_env("DB_POOL_TIMEOUT_SECONDS", default=30, minimum=1)
    )

    return create_async_engine(
        _normalize_async_url(resolved_url),
        pool_size=max(1, resolved_pool_size),
        max_overflow=max(0, resolved_max_overflow),
        pool_pre_ping=True,
        pool_recycle=max(1, resolved_pool_recycle),
        pool_timeout=max(1, resolved_pool_timeout),
        echo=echo,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@asynccontextmanager
async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
