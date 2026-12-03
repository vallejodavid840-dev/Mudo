# Voz oficial de David (R.T) en Suno

- **Voz a usar SIEMPRE:** `DAVID1`  -  `voice_id = da732e81-c478-455c-ac39-d6bf179da601` (voz propia del usuario, privada).
- Es la voz de David de **R.T**; se usa en todas las canciones y en los álbumes.
- **No usar** la otra voz que aparece en la cuenta (`"David "`, id `c68ac760-87f4-4e3b-a806-177a36516d2c`) salvo que el usuario lo pida.
- Al generar con `audio-create`, pasar `voice_id` (una voz siempre canta). Pedir permiso al usuario antes de cada generación (gasta créditos).
- Regla de trabajo: el usuario confirmó el 2026-12-03 que "DAVID1" es la voz buena; el nombre "David2" que dijo no existe en la cuenta.
- Estado: la canción "Hoy nadie me dice que no" ya la generó el propio usuario con esta voz; no se regenera.

---

# Voces de los integrantes de R.T en Suno (grabadas por ellos mismos)

| Integrante | Nombre en Suno | voice_id |
|---|---|---|
| David (voz oficial) | DAVID1 | `da732e81-c478-455c-ac39-d6bf179da601` |
| Alex | ALEX | `83ce1fe5-9bd4-46a5-94a4-4b40ef03a150` |
| Denis | Denis | `726a8bcb-2f74-4f73-98ae-575ed45872e5` |
| Jairo | JAIRO | `d0d4fe6c-483c-418e-ac18-1f78d3321ef7` |
| Sebastián | SEBASTIAN | `d98fb743-068f-42bf-9313-d717b3bf4c91` |

(La voz "David " con espacio, id `c68ac760-...`, no se usa.)

## REGLA (pedida por el usuario el 2026-12-03): cada voz debe sonar como SU propia voz, distinta a las demás
En la prueba "Ya ni me acuerdo de ti" las 4 voces se parecían entre sí. Para evitarlo en las próximas canciones:
1. Usar siempre el `voice_id` del integrante que canta.
2. Subir `controls.audio_influence` (parecido con la voz subida) a un valor alto, 0.8-0.9 (el plan tiene `controls.advanced`).
3. No describir la voz en el prompt de estilo ("young, natural, neutral accent..."): una descripción igual para todos las vuelve parecidas. Dejar que mande la voz grabada. Solo género, instrumentos, tempo y "solo voice, no harmonies, no backing vocals, no choir".
4. Si aun así suenan iguales, probar `style_influence` más bajo y regenerar una sola vez para comparar antes de gastar en las demás.
5. El usuario juzga si suenan distintas; Claude no oye audio (puede pedir a Suno `audio-listen` para describir la voz, sin costo).
