#!/usr/bin/env python3
"""Busca un género en la taxonomía: python3 buscar_genero.py "corrido tumbado"
Muestra clave, nombre, padres, ancestros hasta la raíz e hijos. Solo biblioteca estándar."""
import csv, sys, re, unicodedata
from pathlib import Path
D = Path(__file__).parent
norm = lambda s: re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", s).lower().replace("&", "and"))
nodes = {r["key"]: r for r in csv.DictReader(open(D/"nodes.csv", encoding="utf-8"))}
parents, children = {}, {}
for r in csv.DictReader(open(D/"links.csv", encoding="utf-8")):
    parents.setdefault(r["child"], set()).add(r["parent"]); children.setdefault(r["parent"], set()).add(r["child"])
alias = {}
for r in csv.DictReader(open(D/"aliases.csv", encoding="utf-8")):
    alias.setdefault(r["normal"], r["node"])
q = " ".join(sys.argv[1:])
if not q: sys.exit(__doc__)
k = alias.get(norm(q)) or next((k for k, n in nodes.items() if norm(n["name"]) == norm(q)), None)
if not k:
    hits = [k for k, n in nodes.items() if norm(q) in norm(n["name"]) or norm(q) in k.replace("-", "")]
    print("Sin coincidencia exacta. Parecidos:", ", ".join(f"{h} ({nodes[h]['name']})" for h in hits[:30]) or "ninguno"); sys.exit()
def up(x, seen):
    for p in sorted(parents.get(x, ())):
        if p not in seen: seen.append(p); up(p, seen)
    return seen
print(f"{k}: {nodes[k]['name']}")
print("Padres:", ", ".join(sorted(parents.get(k, ()))) or "-")
print("Ancestros:", ", ".join(up(k, [])) or "-")
print("Hijos:", ", ".join(sorted(children.get(k, ()))) or "-")
