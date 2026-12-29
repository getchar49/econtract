import os
from urllib.parse import urlsplit, urlunsplit


def get_econtract_base_url() -> str:
    return (os.getenv("ECONTRACT_BASE_URL") or "").strip().rstrip("/")


def get_econtract_api_base_url() -> str:
    api_base = (os.getenv("ECONTRACT_API_BASE_URL") or "").strip().rstrip("/")
    if api_base:
        return api_base
    web_base = get_econtract_base_url()
    return f"{web_base}/service" if web_base else ""


def resolve_econtract_api_url(env_var: str, default_path: str = "") -> str:
    raw = (os.getenv(env_var) or default_path).strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        return raw.rstrip("/")
    api_base = get_econtract_api_base_url()
    if not api_base:
        return ""
    return f"{api_base}/{raw.lstrip('/')}".rstrip("/")


def resolve_econtract_web_url(path: str) -> str:
    raw = (path or "").strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        return raw
    base = get_econtract_base_url()
    return f"{base}/{raw.lstrip('/')}" if base else ""


def rewrite_url_origin(url: str, target_base: str) -> str:
    parsed = urlsplit(url)
    target = urlsplit(target_base.rstrip("/"))
    if not target.scheme or not target.netloc:
        return url
    path = f"{target.path.rstrip('/')}{parsed.path}"
    return urlunsplit((target.scheme, target.netloc, path, parsed.query, parsed.fragment))
