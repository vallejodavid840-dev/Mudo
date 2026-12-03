"""Busca géneros en la taxonomía guardada (data_ref/music_genres). Uso: python tools_buscar_genero.py corrido tumbado"""
import csv, sys, pathlib
base = pathlib.Path(__file__).parent / "data_ref" / "music_genres"
q = " ".join(sys.argv[1:]).lower().strip()
if not q: sys.exit("uso: python tools_buscar_genero.py <texto>")
nodes = {r["key"]: r for r in csv.DictReader(open(base / "nodes.csv", encoding="utf-8"))}
alias = {}
for r in csv.DictReader(open(base / "aliases.csv", encoding="utf-8")): alias.setdefault(r["node"], []).append(r["name"])
hits = [k for k, n in nodes.items() if q in n["name"].lower() or q in k or any(q in a.lower() for a in alias.get(k, []))]
for k in hits[:30]:
    n = nodes[k]; print(f"{n['name']}  [{k}]  padres: {n['parents'] or '-'}  alias: {', '.join(alias.get(k, [])[:4]) or '-'}")
print(f"({len(hits)} resultados)")
