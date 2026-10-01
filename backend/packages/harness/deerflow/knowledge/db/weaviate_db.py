from dotenv import load_dotenv
load_dotenv()

import os
import weaviate
from weaviate.connect import ConnectionParams
from weaviate.classes.init import AdditionalConfig, Timeout
from contextlib import asynccontextmanager


# --- 1. BIẾN GLOBAL (Lưu giữ kết nối thực sự) ---
_global_client: weaviate.WeaviateAsyncClient = None

# Cấu hình Params
WEAVIATE_HOST = os.getenv("WEAVIATE_HOST")
WEAVIATE_PORT = os.getenv("WEAVIATE_PORT")
WEAVIATE_GRPC_PORT = os.getenv("WEAVIATE_GRPC_PORT")


# --- 2. HÀM QUẢN LÝ VÒNG ĐỜI (Dùng ở Main) ---
async def init_weaviate_engine():
    """Gọi 1 lần khi Start App"""
    global _global_client
    if _global_client is None:
        _global_client = weaviate.use_async_with_local(
            host=WEAVIATE_HOST,
            port=WEAVIATE_PORT,
            grpc_port=WEAVIATE_GRPC_PORT,
            skip_init_checks=True
        )
        await _global_client.connect()
        print("🚀 Weaviate Engine Started")

async def close_weaviate_engine():
    """Gọi 1 lần khi Stop App"""
    global _global_client
    if _global_client and _global_client.is_connected():
        await _global_client.close()
        print("🛑 Weaviate Engine Stopped")

# --- 3. SESSION CONTEXT MANAGER (Cái bạn cần) ---
@asynccontextmanager
async def WeaviateSessionLocal():
    """
    Giả lập hành vi của SessionLocal.
    Tự động Reconnect nếu kết nối bị rớt do để lâu.
    """
    global _global_client
    
    # 1. Lazy Init: Nếu chưa start engine thì start luôn (phòng hờ)
    if _global_client is None:
        await init_weaviate_engine()
        
    # 2. Reconnect Check: Nếu bị disconnect (do timeout/network), nối lại ngay
    if not _global_client.is_connected():
        print("⚠️ Weaviate Session detected disconnect. Reconnecting...")
        try:
            await _global_client.connect()
        except Exception:
            # Nếu lỗi nặng, reset client mới
            await _global_client.close()
            _global_client = None
            await init_weaviate_engine()

    # 3. Yield client để sử dụng
    try:
        yield _global_client
    finally:
        # 4. QUAN TRỌNG: Không close connection thật ở đây!
        # Vì ta muốn tái sử dụng cho request sau (Connection Pooling logic).
        # Chỉ pass để thoát context.
        pass