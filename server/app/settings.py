from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    gemini_api_key: str = ""
    # The free tier allows far fewer requests a day on the bigger Flash models.
    gemini_model: str = "gemini-3.5-flash-lite"
    # Used when the main model is overloaded or out of quota. Empty turns this off.
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    embedding_size: int = 768

    # Empty means a SQLite file in ./data. Set a postgresql:// URL when deploying.
    database_url: str = ""
    data_dir: Path = ROOT / "data"

    # If set, new accounts need this code. Stops strangers spending your quota.
    signup_code: str = ""
    # Set to true behind https.
    secure_cookies: bool = False

    max_upload_mb: int = 10
    max_chunks: int = 400
    max_documents: int = 20

    @property
    def postgres(self) -> bool:
        return self.database_url.startswith(("postgres://", "postgresql://"))


settings = Settings()
