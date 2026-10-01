from fastapi import Header, Query

def get_bot_id(
    bot_id: str | None = Query(default=None),
    x_bot_id: str | None = Header(default=None, alias="X-Bot-Id"),
) -> str:
    """Extract bot_id from query parameter or X-Bot-Id header. 
    Falls back to 'default' if neither is provided.
    """
    return bot_id or x_bot_id or "default"
