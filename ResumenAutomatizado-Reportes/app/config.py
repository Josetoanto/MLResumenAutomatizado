from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./resumen_reportes.db"
    MLFLOW_TRACKING_URI: str = "http://localhost:5000"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OCR_ENGINE: str = "tesseract"
    MODELO_NOMBRE: str = "resumen-plantilla"
    MODELO_STAGE: str = "latest"
    MAX_PDF_SIZE_MB: int = 50
    API_KEYS: str = ""
    ALLOWED_ORIGINS: str = "*"
    RATE_LIMIT_ENABLED: bool = False
    RATE_LIMIT_PER_MINUTE: int = 120
    RATE_LIMIT_IA_PER_MINUTE: int = 30
    RATE_LIMIT_REPORTES_PER_MINUTE: int = 20

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
