"""CLI: python -m rtstudio serve | comfy-check"""
import argparse, json, logging, sys


def main():
    ap = argparse.ArgumentParser(prog="rtstudio")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve"); s.add_argument("--host", default="0.0.0.0"); s.add_argument("--port", type=int, default=8000)
    sub.add_parser("comfy-check", help="Verifica que ComfyUI tiene los nodos/modelos que usan las plantillas")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    from .config import Settings
    st = Settings.load()
    if a.cmd == "serve":
        import uvicorn
        from .app import create_app
        uvicorn.run(create_app(), host=a.host, port=a.port, log_level="info")
    elif a.cmd == "comfy-check":
        from .adapters.comfyui import ComfyBackend
        be = ComfyBackend(st)
        ok, msg = be.available()
        print(("OK " if ok else "FALLO ") + msg)
        if ok:
            for n in ("image_anime_sdxl", "video_wan22_i2v"):
                print(json.dumps(be.check_workflow(n), indent=2))
        sys.exit(0 if ok else 1)


main()
