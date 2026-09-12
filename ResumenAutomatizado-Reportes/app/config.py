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

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
