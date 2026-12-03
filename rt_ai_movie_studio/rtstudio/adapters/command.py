"""Backend por comando externo (TTS, música, SFX en CPU/GPU). Plantilla = lista de argumentos
(sin shell, sin inyección). Ej. Piper:
 audio_commands.tts = ["piper","--model","/models/voz.onnx","--output_file","{out}","--text","{text}"]"""
from __future__ import annotations
import subprocess
from pathlib import Path
from .base import Backend, BackendError


class CommandBackend(Backend):
    name = "command"

    def __init__(self, settings):
        self.s = settings

    def available(self):
        return (bool(self.s.audio_commands), "comandos configurados" if self.s.audio_commands else
                "sin audio_commands en data/config.json")

    def run(self, kind, params, out_dir):
        tpl = self.s.audio_commands.get(kind)
        if not tpl:
            raise BackendError(f"backend de audio '{kind}' no configurado (audio_commands.{kind})")
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{kind}_{abs(hash(str(params))) % 10**8}.wav"
        vals = {"out": str(out), "text": "", "voice": "", "prompt": "", "duration": "5", **{k: str(v) for k, v in params.items()}}
        stdin = None
        if isinstance(tpl, dict):                      # {"argv": [...], "stdin": "{text}"}  (p.ej. Piper)
            stdin = tpl.get("stdin", "").format(**vals)
            tpl = tpl["argv"]
        argv = [a.format(**vals) for a in tpl]
        r = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=1800)
        if r.returncode != 0 or not out.exists():
            raise BackendError(f"{argv[0]} falló: {r.stderr[-500:]}")
        return [out]
