# streamio

Aquí junto mi historial (Bingers ahora, TV Time después) de series y películas (export de Bingers) y el script para pasarlo a Trakt.

## Archivos

| Archivo | Qué tiene |
|---|---|
| `datos/watches.csv` | Cada episodio y película vista, con fecha de primera y última vista y número de reproducciones. |
| `datos/library.csv` | Biblioteca de series y películas con su estado (viendo, terminada, para después, etc.). |
| `datos/ratings.csv` | Calificaciones (escala 1 a 5 de Bingers). |
| `datos/lists.csv` | Listas personalizadas. |
| `scripts/bingers_a_trakt.py` | Sube vistos, ratings, watchlist y listas a Trakt usando los IDs de TMDB. Solo usa Python 3.8+ estándar. |

## Cómo actualizar

1. Exporta de nuevo desde Bingers.
2. Reemplaza los CSV dentro de `datos/` (mismos nombres).
3. Haz commit con la fecha, por ejemplo: `git commit -am "Historial al 2026-12-04"` y `git push`.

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
