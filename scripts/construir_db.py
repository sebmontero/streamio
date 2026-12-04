#!/usr/bin/env python3
"""Construye streamio.db (SQLite) desde los CSV. Los CSV son la fuente de verdad;
la base se puede borrar y regenerar cuando quieras.

Uso: python construir_db.py DIR_CSV [streamio.db]
"""
import csv, os, sqlite3, sys

ESQUEMA = """
CREATE TABLE titulos(tipo TEXT, tmdb_id INTEGER, tvdb_id INTEGER, titulo TEXT, titulo_original TEXT,
  anio INTEGER, estado TEXT, favorito INTEGER, agregado_en TEXT, dejado_en TEXT, PRIMARY KEY(tipo, tmdb_id));
CREATE TABLE vistas(visto_en TEXT, tipo TEXT, tmdb_id INTEGER, titulo TEXT, temporada INTEGER, episodio INTEGER,
  revision INTEGER, precision TEXT, fuente TEXT);
CREATE TABLE calificaciones(tipo TEXT, tmdb_id INTEGER, temporada INTEGER, episodio INTEGER, titulo TEXT, nota_1a5 INTEGER);
CREATE TABLE listas(lista TEXT, descripcion TEXT, tipo TEXT, tmdb_id INTEGER, titulo TEXT);
CREATE TABLE pendientes(motivo TEXT, tvdb_id INTEGER, titulo TEXT, temporada INTEGER, episodio INTEGER, visto_en TEXT);
CREATE INDEX ix_vistas ON vistas(tipo, tmdb_id, temporada, episodio);
CREATE VIEW episodios_vistos AS
  SELECT tmdb_id, titulo, temporada, episodio, MIN(NULLIF(visto_en,'')) AS primera_vez, COUNT(*) AS veces
  FROM vistas WHERE tipo='episode' GROUP BY tmdb_id, temporada, episodio;
CREATE VIEW peliculas_vistas AS
  SELECT tmdb_id, titulo, MIN(NULLIF(visto_en,'')) AS primera_vez, COUNT(*) AS veces
  FROM vistas WHERE tipo='movie' GROUP BY tmdb_id;
CREATE VIEW resumen_series AS
  SELECT tmdb_id, titulo, COUNT(*) AS episodios, SUM(veces) AS reproducciones, MAX(primera_vez) AS ultimo
  FROM episodios_vistos GROUP BY tmdb_id ORDER BY ultimo DESC;
"""


def main():
    d = sys.argv[1]
    db = sys.argv[2] if len(sys.argv) > 2 else os.path.join(d, "streamio.db")
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    con.executescript(ESQUEMA)
    for tabla in ("titulos", "vistas", "calificaciones", "listas", "pendientes"):
        with open(os.path.join(d, tabla + ".csv"), encoding="utf-8", newline="") as f:
            filas = list(csv.DictReader(f))
        if filas:
            cols = list(filas[0].keys())
            con.executemany(f"INSERT INTO {tabla}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            [[r[c] if r[c] != "" else None for c in cols] for r in filas])
    meta = os.path.join(d, "metadatos.csv")
    if os.path.exists(meta):
        with open(meta, encoding="utf-8", newline="") as f:
            filas = list(csv.DictReader(f))
        cols = list(filas[0].keys())
        con.execute(f"CREATE TABLE metadatos({','.join(cols)})")
        con.executemany(f"INSERT INTO metadatos VALUES({','.join('?' * len(cols))})",
                        [[r[c] if r[c] != "" else None for c in cols] for r in filas])
        con.execute("CREATE VIEW catalogo AS SELECT t.tipo, t.titulo, t.anio, t.estado, t.favorito, m.generos, m.sinopsis, "
                    "m.paises, m.cadenas, m.tmdb_nota, m.imdb_nota, m.rotten_tomatoes, m.metacritic, m.trakt_nota "
                    "FROM titulos t LEFT JOIN metadatos m ON m.tipo=t.tipo AND m.tmdb_id=t.tmdb_id")
    con.commit()
    for q in ("SELECT COUNT(*) FROM episodios_vistos", "SELECT COUNT(*) FROM peliculas_vistas",
              "SELECT COUNT(*) FROM vistas WHERE revision=1"):
        print(q, "->", con.execute(q).fetchone()[0])
    con.close()


if __name__ == "__main__":
    main()
