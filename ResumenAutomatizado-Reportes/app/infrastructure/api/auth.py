import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(api_key: str | None = Security(API_KEY_HEADER)) -> None:
    """Valida la API key compartida desde el header ``X-API-Key``.

    Si ``settings.API_KEYS`` está vacío el control se desactiva (entornos de
    desarrollo/pruebas); en producción se exige una clave con comparación en
    tiempo constante.
    """
    keys = [k.strip() for k in settings.API_KEYS.split(",") if k.strip()]
    if not keys:
        return
    if not api_key or not any(secrets.compare_digest(api_key, k) for k in keys):
        raise HTTPException(status_code=401, detail="API key inválida o ausente")