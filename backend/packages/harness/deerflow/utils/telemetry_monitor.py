# telemetry.py
import os
import time
import requests
from typing import Optional
from langfuse import get_client

# try imports (defensive)
try:
    from langfuse import Langfuse, observe
except Exception:
    Langfuse = None
    observe = None

# Simple TTL cache for health checks to avoid spamming host
_HEALTH_TTL_SECONDS = int(os.getenv("LANGFUSE_HEALTH_TTL", "2"))  # check at most every 2s

class TelemetryManager:
    client: Optional[object] = None
    host: str = os.getenv("LANGFUSE_HOST", "http://localhost:3000")
    public_key: Optional[str] = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key: Optional[str] = os.getenv("LANGFUSE_SECRET_KEY")
    _last_health_check: float = 0.0
    is_online: bool = False

    @staticmethod
    def _suppress_logs():
        import logging
        for logger_name in ["opentelemetry", "langfuse", "urllib3.connectionpool"]:
            logger = logging.getLogger(logger_name)
            logger.setLevel(logging.CRITICAL)
            logger.propagate = False

    @classmethod
    def init(cls, public_key: str = None, secret_key: str = None, host: str = None):
        if host:
            cls.host = host
        cls.public_key = public_key or cls.public_key
        cls.secret_key = secret_key or cls.secret_key

        # Try a one-time init if service reachable and SDK present
        if not cls._health_check_blocking(timeout=1.0):
            cls.client = None
            cls.is_online = False
            cls._suppress_logs()
            os.environ["LANGFUSE_TRACING"] = "false"
            print("⚠️ Langfuse offline at init. Telemetry suppressed.")
            return

        if Langfuse is None:
            cls.client = None
            cls.is_online = False
            print("⚠️ Langfuse SDK missing in runtime.")
            return

        try:
            cls.client = Langfuse(public_key=cls.public_key, secret_key=cls.secret_key, host=cls.host)
            cls.is_online = True
            print("✅ Langfuse client initialized.")
        except Exception as e:
            cls.client = None
            cls.is_online = False
            cls._suppress_logs()
            os.environ["LANGFUSE_TRACING"] = "false"
            print("⚠️ Langfuse init failed:", e)

    @classmethod
    def get_langfuse(cls):
        return cls.client

    @classmethod
    def _health_check_blocking(cls, timeout: float = 0.5) -> bool:
        """Direct health check to Langfuse public health endpoint."""
        try:
            r = requests.get(f"{cls.host}/api/public/health", timeout=timeout)
            ok = (r.status_code == 200)
        except Exception:
            ok = False
        
        if not ok:
            cls._suppress_logs()
            os.environ["LANGFUSE_TRACING"] = "false"
        else:
            cls._suppress_logs()
            os.environ["LANGFUSE_TRACING"] = "true"

        cls._last_health_check = time.time()
        cls.is_online = ok
        return ok

    @classmethod
    def health_check_cached(cls) -> bool:
        """Return cached health state if within TTL, otherwise refresh quickly."""
        now = time.time()
        if now - cls._last_health_check > _HEALTH_TTL_SECONDS:
            # quick attempt: very short timeout so requests return fast if offline
            try:
                r = requests.get(f"{cls.host}/api/public/health", timeout=0.3)
                cls.is_online = (r.status_code == 200)
            except Exception:
                cls.is_online = False
            
            if not cls.is_online:
                cls._suppress_logs()
                os.environ["LANGFUSE_TRACING"] = "false"
                
            cls._last_health_check = now
        return cls.is_online

    @classmethod
    def refresh_and_maybe_init_client(cls):
        """Call when health toggles from offline->online to create client lazily."""
        if not cls.health_check_cached():
            return False
        if cls.client is None and Langfuse is not None:
            try:
                cls.client = Langfuse(public_key=cls.public_key, secret_key=cls.secret_key, host=cls.host)
                cls.is_online = True
            except Exception:
                cls.client = None
                cls.is_online = False
        return cls.is_online

    @classmethod
    def get_callbacks(cls):
        """Return callbacks list for LangGraph config (keep same pattern)."""
        if not (cls.public_key and cls.secret_key):
            return []
        if not cls.health_check_cached():
            return []
        # many installations expose CallbackHandler; try defensively:
        try:
            from langfuse.langchain import CallbackHandler
            return [CallbackHandler()]
        except Exception:
            return []

    

# safe observe decorator factory (no-op when offline or observe missing)
def safe_observe(as_type: str | None = None, name: str | None = None):
    def _noop(func):
        return func
    if observe is None:
        return _noop

    def _decorator(func):
        if not TelemetryManager.health_check_cached():
            return func
        try:
            return observe(as_type=as_type, name=name)(func)
        except Exception:
            return func
    return _decorator

