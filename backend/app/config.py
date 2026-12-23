from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://spend:spend@localhost:5434/spendledger"
    jwt_secret: str = "dev-secret-change-in-production-32bytes"
    jwt_expire_minutes: int = 60
    cookie_secure: bool = False  # True in production HTTPS, False on local http://

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()