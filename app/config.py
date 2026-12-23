"""Application configuration loaded from environment variables."""

import os
from pathlib import Path
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_bool(value: str, default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'twiggy.db'}")
    confirmation_ttl_seconds: int = int(os.getenv("CONFIRMATION_TTL_SECONDS", "300"))
    high_value_threshold_inr: int = int(os.getenv("HIGH_VALUE_THRESHOLD_INR", "2000"))
    auth_token_ttl_seconds: int = int(os.getenv("AUTH_TOKEN_TTL_SECONDS", "604800"))
    eval_token_ttl_seconds: int = int(os.getenv("EVAL_TOKEN_TTL_SECONDS", "604800"))
    simulator_tick_seconds: int = int(os.getenv("SIMULATOR_TICK_SECONDS", "10"))
    simulator_enabled: bool = _parse_bool(os.getenv("SIMULATOR_ENABLED", "true"))
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    twiggy_api_base_url: str = os.getenv("TWIGGY_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    mcp_server_url: str = os.getenv(
        "MCP_SERVER_URL",
        f"{os.getenv('TWIGGY_API_BASE_URL', 'http://127.0.0.1:8000').rstrip('/')}/mcp",
    )
    data_dir: Path = BASE_DIR / "data"
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
        if origin.strip()
    )


# Default city center coordinates used for ETA calculation when a user has not set custom lat/lng.
CITY_DEFAULT_COORDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

settings = Settings()
