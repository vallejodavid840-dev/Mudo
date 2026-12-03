# Taxonomía de géneros (2,453 géneros y subgéneros)

Fuente: https://github.com/UniversalSyntropy/music-genre-taxonomy (el usuario la mandó "para tener acceso a muchos géneros").
Genre data from music-genre-taxonomy by music-genre-taxonomy contributors, licensed CC BY 4.0. Built from MusicBrainz, Discogs and Wikidata (CC0).

Archivos: `nodes.csv` (géneros), `links.csv` (padre→hijo), `aliases.csv` (nombres alternativos).
Buscar: `python3 analisis/taxonomia/buscar_genero.py "nombre del género"` → padres, ancestros e hijos.

## Para qué sirve al componer
- Cuando el usuario mande una canción: ubicar su género exacto y su rama (p. ej. corrido-tumbado → sierreño → regional-mexicano), y usar el subgénero más preciso al nombrar la carpeta en `analisis/<genero>/` y al escribir el prompt de estilo para Suno.
- Si el género no tiene carpeta propia, buscar el género PADRE o HERMANOS con fórmula ya guardada y partir de ahí.
- Solo da la clasificación y los nombres; el ritmo, la métrica y la letra de cada género salen de las referencias del usuario.
