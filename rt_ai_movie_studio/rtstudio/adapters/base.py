from __future__ import annotations
from pathlib import Path


class BackendError(Exception):
    pass


class Backend:
    name = "base"
    def available(self) -> tuple[bool, str]:
        return False, "no implementado"
    def run(self, kind: str, params: dict, out_dir: Path) -> list[Path]:
        raise NotImplementedError


def get_backend(settings, kind: str) -> Backend:
    name = settings.backends.get(kind)
    if name == "comfyui":
        from .comfyui import ComfyBackend
        return ComfyBackend(settings)
    if name == "command":
        from .command import CommandBackend
        return CommandBackend(settings)
    if name == "synthetic":
        from .synthetic import SyntheticBackend
        return SyntheticBackend(settings)
    raise BackendError(f"backend '{name}' desconocido para '{kind}'")
