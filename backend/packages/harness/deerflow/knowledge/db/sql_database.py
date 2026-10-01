from dotenv import load_dotenv
load_dotenv()

import os

from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
)

from sqlalchemy.pool import AsyncAdaptedQueuePool

from sqlalchemy.dialects.mysql.base import MySQLDialect

# --- BẮT ĐẦU ĐOẠN PATCH CHO MARIADB ---
def patched_get_isolation_level(self, connection):
    # Trả về thẳng mức isolation bạn muốn dùng để chặn lệnh SELECT @@transaction_isolation
    return "READ COMMITTED" 

MySQLDialect.get_isolation_level = patched_get_isolation_level

ASYNC_POSTGRES_URI = os.getenv("ASYNC_POSTGRES_URI")
ASYNC_MARIA_URI = os.getenv("ASYNC_MARIA_URI")


engine = create_async_engine(
    ASYNC_POSTGRES_URI,  # postgresql+psycopg://...
    poolclass=AsyncAdaptedQueuePool,
    echo=False,
    pool_size=50,            # Giảm xuống cho RAG workload
    max_overflow=20,         
    pool_timeout=120,        
    pool_recycle=1800,       # 30 phút
    pool_pre_ping=True,
    
    connect_args={
        "connect_timeout": 60,  # 60 giây để connect
        "options": " ".join([
            "-c statement_timeout=300000",                    # 5 phút per statement
            "-c idle_in_transaction_session_timeout=900000",  # 15 phút idle timeout
            "-c tcp_keepalives_idle=600",                     # 10 phút keepalive
            "-c tcp_keepalives_interval=30",                  # 30 giây interval
            "-c tcp_keepalives_count=3"                       # 3 retries
        ])
    }
)
SessionPostgres = async_sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)


engine_maria = create_async_engine(
    ASYNC_MARIA_URI,  # mysql+asyncmy://...
    poolclass=AsyncAdaptedQueuePool,
    echo=False,

    pool_size=50,
    max_overflow=20,
    pool_timeout=120,
    pool_recycle=1800,      # recycle connection sau 30 phút
    pool_pre_ping=True,

    connect_args={
        "connect_timeout": 60,
        "charset": "utf8mb4"
    }
)
SessionMaria = async_sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine_maria,
    expire_on_commit=False
)
