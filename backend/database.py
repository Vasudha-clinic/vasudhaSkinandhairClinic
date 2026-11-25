"""Supabase (PostgreSQL) access for the public form submissions.

Uses the Supabase Transaction Pooler connection string from DATABASE_URL.
Kept entirely server-side; the browser never talks to Supabase.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

load_dotenv(Path(__file__).parent / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL", "")

engine = None
SessionLocal = None

if DATABASE_URL:
    _async_url = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
    engine = create_async_engine(
        _async_url,
        pool_size=5,
        max_overflow=2,
        pool_timeout=20,
        pool_recycle=1800,
        pool_pre_ping=False,
        echo=False,
        connect_args={
            "statement_cache_size": 0,  # required for Supabase transaction pooler
            "command_timeout": 30,
            "timeout": 30,
        },
    )
    SessionLocal = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )


async def dispose_engine() -> None:
    if engine is not None:
        await engine.dispose()


__all__ = ["DATABASE_URL", "SessionLocal", "dispose_engine", "text"]
