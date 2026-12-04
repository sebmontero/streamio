# streamio

Mi historial de series y películas, propio y sin depender de ninguna app. Une Bingers (lo que uso hoy) con TV Time (lo que usé hasta julio 2026).

## Base de datos propia (`base/`)

Los CSV de `base/` son la fuente de verdad: se leen en GitHub y Git muestra cada cambio. `streamio.db` es la misma información en SQLite, para consultas (se abre con [DB Browser for SQLite](https://sqlitebrowser.org/)).

| Archivo | Qué tiene |
|---|---|
| `base/vistas.csv` | Un evento por cada vez que viste un episodio o película, incluidas las revisiones. Columnas: `visto_en`, `tipo`, `tmdb_id`, `titulo`, `temporada`, `episodio`, `revision` (1 = repetida), `precision` (exacta / carga_masiva / sin_fecha), `fuente` (de dónde salió la fecha). |
| `base/titulos.csv` | Series y películas con IDs TMDB/TVDB, título original, año, estado (watching, stopped, for_later, following), favorito y fechas. |
| `base/calificaciones.csv` | Notas de Bingers (1 a 5). |
| `base/listas.csv` | Listas personalizadas. |
| `base/pendientes.csv` | Lo que no se pudo identificar con TMDB. |
| `base/streamio.db` | SQLite con las tablas anteriores y las vistas `episodios_vistos`, `peliculas_vistas` y `resumen_series`. |

`carga_masiva` = episodios marcados en bloque el 7-8 abr 2019 al empezar con TV Time: se sabe que se vieron, no cuándo.

### Regenerar después de un export nuevo de Bingers

```bash
python scripts/unir_fuentes.py --bingers datos --tvtime-json datos-tvtime/tvtime-series-2026-07-08.json \
    --tvtime-revisiones datos-tvtime/revisiones.csv --excluir datos-tvtime/excluir.csv \
    --fechas correcciones/fechas.csv --salida base
python scripts/construir_db.py base
```

Reglas: Bingers es la base. Antes del 6 jul 2026 se usa la fecha de TV Time (Bingers las importó corridas unas horas). Las revisiones vienen de TV Time. Series en `datos-tvtime/excluir.csv` no entran. Fechas recuperadas a mano van en `correcciones/fechas.csv`.

## Fuentes originales

## Archivos

| Archivo | Qué tiene |
|---|---|
| `datos/watches.csv` | Cada episodio y película vista, con fecha de primera y última vista y número de reproducciones. |
| `datos/library.csv` | Biblioteca de series y películas con su estado (viendo, terminada, para después, etc.). |
| `datos/ratings.csv` | Calificaciones (escala 1 a 5 de Bingers). |
| `datos/lists.csv` | Listas personalizadas. |
| `datos-tvtime/` | Export de TV Time (8 jul 2026): series, películas y revisiones (sin datos personales del GDPR). |
| `scripts/unir_fuentes.py`, `scripts/construir_db.py` | Generan `base/` desde las fuentes. Solo Python estándar. |
| `scripts/bingers_a_trakt.py` | Sube vistos, ratings, watchlist y listas a Trakt usando los IDs de TMDB. Solo usa Python 3.8+ estándar. |

## Cómo actualizar

1. Exporta de nuevo desde Bingers.
2. Reemplaza los CSV dentro de `datos/` (mismos nombres).
3. Regenera `base/` con los dos comandos de arriba.
4. Haz commit con la fecha, por ejemplo: `git commit -am "Historial al 2026-12-04"` y `git push`.

El historial de Git queda como registro de cada export.

## Usar el script

El Client ID de Trakt no va en el repo. Defínelo como variable de entorno:

```bash
export TRAKT_CLIENT_ID="tu_client_id"          # PowerShell: $env:TRAKT_CLIENT_ID="tu_client_id"
python scripts/bingers_a_trakt.py datos --auth-start     # te da el enlace para autorizar
python scripts/bingers_a_trakt.py datos --auth-code CODIGO
python scripts/bingers_a_trakt.py datos                  # PRUEBA: no escribe nada en Trakt
python scripts/bingers_a_trakt.py datos --subir          # carga real
```

Por defecto es una prueba; solo sube si agregas `--subir`. El token de sesión se guarda en `~/.bingers_trakt_state.json`, fuera del repo. Trakt no se puede alcanzar desde la nube, así que corre en tu computador.

## Enriquecer con géneros, sinopsis y notas (`scripts/enriquecer.py`)

Completa cada título con datos de TMDB (géneros, sinopsis, países, cadena, duración, estreno, póster, nota) y, si hay claves, notas de IMDb, Rotten Tomatoes, Metacritic (OMDb) y Trakt. Escribe `base/metadatos.csv`; `construir_db.py` lo agrega a la SQLite como tabla `metadatos` y vista `catalogo`.

Las claves van como variables de entorno en tu computador, nunca en el repo:

```bash
export TMDB_API_KEY="..."       # obligatoria (PowerShell: $env:TMDB_API_KEY="...")
export OMDB_API_KEY="..."       # opcional
export TRAKT_CLIENT_ID="..."    # opcional
python scripts/enriquecer.py base --solo 20   # prueba
python scripts/enriquecer.py base             # completo (se puede interrumpir y repetir)
python scripts/enriquecer.py base --rehacer   # volver a consultar todo
python scripts/enriquecer.py base --notas     # solo agregar notas de OMDb/Trakt (reanudable; si OMDb agota sus 1.000 consultas diarias, repetir al día siguiente)
python scripts/construir_db.py base
```
Las notas cambian con el tiempo: cada fila guarda `consultado_en`. Datos de TMDB: este producto usa la API de TMDB pero no está avalado ni certificado por TMDB.

## Automatización (GitHub Actions)

El repo se actualiza solo, en dos sentidos:

- **Trakt → repo (todos los días, 06:00 de Chile):** Trakt es el registro diario porque Stremio le avisa lo que ves. El flujo descarga tu historial (`datos-trakt/historial.csv`, solo lectura) y suma a `base/` lo visto desde el 4 dic 2026. No borra ni cambia nada anterior, y no duplica.
- **Bingers → repo (cuando subes un export):** reemplaza los CSV de `datos/`, haz commit y el flujo cruza el export con lo que ya hay, sin duplicar. Lo que merece revisión queda en `base/conflictos.csv`:
  - `solo_bingers_reciente`: Bingers lo tiene y Trakt no (candidato a subir a Trakt a mano).
  - `trakt_antiguo_no_en_base`: Trakt tiene un visto anterior al corte que `base/` no tiene.

**Nada se sube a Trakt solo.** Si quieres pasar lo de Bingers a Trakt: pestaña Actions → "Actualizar base desde Trakt y Bingers" → Run workflow → marca "OPCIONAL y manual".

Configuración, una sola vez (Settings → Secrets and variables → Actions → Secrets):

| Secreto | Qué es |
|---|---|
| `TRAKT_CLIENT_ID` | Client ID de tu app de Trakt |
| `TRAKT_ACCESS_TOKEN` | Token de tu sesión: haz el login en tu computador (`bingers_a_trakt.py --auth-start` / `--auth-code`) y copia el valor `token` de `~/.bingers_trakt_state.json` |

Sin los secretos, `base/` se regenera igual y solo se omite Trakt. Si el token vence, la ejecución sale en rojo con un aviso: repite el login y actualiza el secreto.

Para cambiar la fecha de corte de Trakt: `python scripts/unir_trakt.py base datos-trakt/historial.csv --desde AAAA-MM-DD`.
