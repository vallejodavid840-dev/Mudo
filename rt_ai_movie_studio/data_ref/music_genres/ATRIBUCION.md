# Taxonomía de géneros musicales (copia de referencia)

- Origen: https://github.com/UniversalSyntropy/music-genre-taxonomy (commit e2db791, 2026-11-17)
- Contenido: 2453 géneros y subgéneros en jerarquía, con ids de MusicBrainz, Discogs y Wikidata.
- Licencia de los datos: CC BY 4.0 (ver `LICENSE-docs`). Hay que dar crédito al autor original.
- Licencia del código del repositorio original: MIT (el código no se copió, solo los datos).

Archivos:
- `nodes.csv`: géneros (key, name, tag_level, parents, ids externos).
- `links.csv`: relaciones padre-hijo con su fuente.
- `aliases.csv`: nombres alternativos.
- `taxonomy.json`: todo en un solo archivo.
- `generos_lista.txt`: solo los nombres, uno por línea (derivado de `nodes.csv`).

Uso en el estudio: sirve para elegir y combinar etiquetas de género al escribir el cuadro "Style of Music" de Suno
(ver `docs/GUIA_SUNO.md`). Son nombres de género de una taxonomía abierta; Suno puede no reconocer todos igual.
