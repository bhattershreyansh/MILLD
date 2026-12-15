from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _BACKEND_DIR.parent


class Settings(BaseSettings):
    OPENAI_API_KEY: str = ""
    OPENAI_CHAT_MODEL: str = "gpt-4o-mini"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    MILLD_WEBSITE_URL: str = ""
    GOOGLE_APPLICATION_CREDENTIALS: str = ""
    GOOGLE_SHEET_ID: str = ""
    GOOGLE_WORKSHEET_NAME: str = "Complaints"
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = ""
    FRONTEND_ORIGIN: str = "http://localhost:5173"
    DATA_DIR: str = "./data"
    DATABASE_URL: str = ""

    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), str(_BACKEND_DIR / ".env")),
        extra="ignore",
    )

    @property
    def data_path(self) -> Path:
        p = Path(self.DATA_DIR)
        if not p.is_absolute():
            p = (_REPO_ROOT / p).resolve()
        return p

    @property
    def resolved_database_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        db_file = self.data_path / "milld.db"
        return f"sqlite+aiosqlite:///{db_file}"


Config = Settings()
