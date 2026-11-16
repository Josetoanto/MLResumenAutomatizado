"""Utilidades de privacidad/red: bloquea sockets salientes por defecto.

Nota: esto no sustituye controles de SO/firewall, pero evita fugas accidentales
desde este proceso (descargas de modelos, llamadas HTTP, etc.).
"""
from __future__ import annotations

import os
import socket


class _BlockedSocket(socket.socket):
    def connect(self, *args, **kwargs):  # type: ignore[override]
        raise RuntimeError("Conexión de red bloqueada: el pipeline debe ejecutarse en modo offline/privado.")

    def connect_ex(self, *args, **kwargs):  # type: ignore[override]
        raise RuntimeError("Conexión de red bloqueada: el pipeline debe ejecutarse en modo offline/privado.")


def enable_offline_mode(block_network: bool = True) -> None:
    # Señales comunes para librerías (HF/transformers/telemetría) - solo lectura local
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("DO_NOT_TRACK", "1")
    if block_network:
        socket.socket = _BlockedSocket  # type: ignore[assignment]
