from functools import lru_cache
import tiktoken


@lru_cache(maxsize=10)
def get_encoder(model_name: str) -> tiktoken.Encoding:
    """Lấy encoder cho model, có cache để tránh khởi tạo lại."""
    try:
        return tiktoken.encoding_for_model(model_name)
    except KeyError:
        # Fallback nếu model không được tiktoken nhận ra
        return tiktoken.get_encoding("cl100k_base")