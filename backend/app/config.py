from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Census Bureau API — register at https://api.census.gov/data/key_signup.html
    census_api_key: str = ""

    # FRED (St. Louis Fed) — register at https://fred.stlouisfed.org/docs/api/api_key.html
    fred_api_key: str = ""

    # Anthropic — register at https://console.anthropic.com/
    anthropic_api_key: str = ""

    # The only place Claude models are chosen. Override with CHAT_MODEL /
    # SENTIMENT_MODEL to switch or roll back without a code change. The requests
    # are written for Opus 5.5+ and Sonnet 5.5+; older models may reject them.
    chat_model: str = "claude-opus-5-6"
    sentiment_model: str = "claude-sonnet-5-6"

    database_url: str = "sqlite+aiosqlite:///./fiscal_futures.db"

    @field_validator("database_url", mode="before")
    @classmethod
    def fix_db_url_scheme(cls, v: str) -> str:
        if isinstance(v, str) and v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v

    # In production, set to an absolute path on a persistent volume (e.g. /data)
    # The database_url env var should point there too
    data_dir: str = "."

    app_env: str = "development"

    jwt_secret_key: str = ""
    jwt_expire_days: int = 7

    # Shows "View demo" on the sign-in page: read-only, no password, no AI chat.
    # Turning it off also ends demo sessions that are already open.
    demo_enabled: bool = False

    # GitHub fine-grained PAT with Actions read/write on the repo below.
    # CEFConnect blocks Railway's IP, so the "Run Now" button dispatches the
    # GitHub Actions data push instead of fetching in-process.
    github_dispatch_token: str = ""
    github_repo: str = "wlees2/muniquant"


settings = Settings()
