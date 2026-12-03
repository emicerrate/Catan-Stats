"""Núcleo del registro de partidas de Catan: CSV + validación + estadísticas."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd

from catan_geom import geometria

DATA_DIR = Path(__file__).parent / "catan_data"
EXPORT_DIR = Path(__file__).parent / "data"
RECURSOS = ["madera", "ladrillo", "lana", "trigo", "mineral"]

COLS_PARTIDAS = ["partida_id", "fecha", "notas"]
COLS_JUGADORES = [
    "partida_id", "jugador", "orden_turno", "puntos", "ganador",
    "poblados", "ciudades", "rutas",
    "ruta_mas_larga", "longitud_ruta",
    "ejercito_mas_grande", "caballeros", "cartas_pv",
] + RECURSOS
COLS_TIRADAS = ["partida_id", "turno", "jugador", "dado1", "dado2", "suma", "recursos"]

COLS_TABLERO = ["partida_id", "fila", "col", "recurso", "numero"]
COLS_PUERTOS = ["partida_id", "posicion", "tipo"]
COLS_CONSTR = ["partida_id", "jugador", "construccion", "ubicacion", "detalle"]
CONSTRUCCIONES = ["poblado", "ciudad", "ruta"]
LIMITES_PIEZAS = {"poblado": 5, "ciudad": 4, "ruta": 15}
TERRENOS = RECURSOS + ["desierto"]
PUERTO_TIPOS = ["3:1"] + RECURSOS
NUMEROS = [2, 3, 4, 5, 6, 8, 9, 10, 11, 12]

# Composición estándar: juego base (3-4 jugadores) y con la extensión de 5-6 jugadores
_DISTRIB = {
    "base": ({"madera": 4, "ladrillo": 3, "lana": 4, "trigo": 4, "mineral": 3, "desierto": 1},
             {2: 1, 3: 2, 4: 2, 5: 2, 6: 2, 8: 2, 9: 2, 10: 2, 11: 2, 12: 1}, 9),
    "ext": ({"madera": 6, "ladrillo": 5, "lana": 6, "trigo": 6, "mineral": 5, "desierto": 2},
            {2: 2, 3: 3, 4: 3, 5: 3, 6: 3, 8: 3, 9: 3, 10: 3, 11: 3, 12: 2}, 11),
}


def pips(n) -> int:
    """Puntos de probabilidad de un número (los puntitos de la ficha): 6 y 8 valen 5, 2 y 12 valen 1."""
    return 6 - abs(7 - int(n))


# Probabilidad de cada suma con 2 dados
P_2D6 = {s: (6 - abs(s - 7)) / 36 for s in range(2, 13)}


# ---------------------------------------------------------------- CSV
def _ruta(nombre: str) -> Path:
    return DATA_DIR / f"{nombre}.csv"


def cargar(nombre: str, cols: list[str]) -> pd.DataFrame:
    p = _ruta(nombre)
    if not p.exists() or p.stat().st_size == 0:
        return pd.DataFrame(columns=cols)
    return pd.read_csv(p).reindex(columns=cols)  # agrega columnas nuevas si el CSV es viejo


def _anexar(nombre: str, cols: list[str], filas: list[dict]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    p = _ruta(nombre)
    if p.exists() and p.stat().st_size > 0:
        with open(p, encoding="utf-8") as f:
            encabezado = next(csv.reader(f))
        if encabezado != cols:  # migra un CSV de una versión anterior
            pd.read_csv(p).reindex(columns=cols).to_csv(p, index=False)
    nuevo = not p.exists() or p.stat().st_size == 0
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", restval="")
        if nuevo:
            w.writeheader()
        w.writerows(filas)


def siguiente_id() -> int:
    df = cargar("partidas", COLS_PARTIDAS)
    return 1 if df.empty else int(df["partida_id"].max()) + 1


# ---------------------------------------------------------------- Carga
def parsear_tiradas(texto: str, nombres: list[str]) -> list[dict]:
    """Cada tirada: suma ('8') o par ('3+5'), con recursos producidos opcionales ('8/3', '3+5/3').
    Se separan con espacios o comas. El jugador de cada tirada rota según el orden de turno."""
    filas = []
    for i, tok in enumerate(texto.replace(",", " ").split()):
        try:
            dados, _, rec = tok.partition("/")
            recursos = int(rec) if rec != "" else None
            if recursos is not None and not 0 <= recursos <= 60:
                raise ValueError
            if "+" in dados:
                a, b = dados.split("+")
                d1, d2 = int(a), int(b)
                if not (1 <= d1 <= 6 and 1 <= d2 <= 6):
                    raise ValueError
                s = d1 + d2
            else:
                d1 = d2 = None
                s = int(dados)
                if not 2 <= s <= 12:
                    raise ValueError
        except ValueError:
            raise ValueError(f"Tirada inválida: '{tok}' (posición {i + 1})") from None
        filas.append({"turno": i + 1, "jugador": nombres[i % len(nombres)],
                      "dado1": d1, "dado2": d2, "suma": s, "recursos": recursos})
    return filas


def ordenar_jugadores(jugadores: list[dict]) -> tuple[list[dict], list[str]]:
    """Ordena a los jugadores según la columna 'orden' (1 = juega primero). Devuelve (lista, errores)."""
    try:
        ordenes = [int(j["orden"]) for j in jugadores]
    except (KeyError, TypeError, ValueError):
        return jugadores, ["La columna orden tiene valores vacíos o inválidos."]
    if sorted(ordenes) != list(range(1, len(jugadores) + 1)):
        return jugadores, [f"La columna orden tiene que usar cada número de 1 a {len(jugadores)} una sola vez."]
    return sorted(jugadores, key=lambda j: int(j["orden"])), []


def validar_partida(jugadores: list[dict], ganador: str) -> tuple[list[str], list[str]]:
    """Devuelve (errores, avisos). Con errores no se guarda; los avisos son informativos."""
    err, avisos = [], []
    nombres = [str(j["jugador"]).strip() for j in jugadores]
    if not 2 <= len(jugadores) <= 6:
        err.append("Tiene que haber entre 2 y 6 jugadores.")
    if any(n == "" for n in nombres):
        err.append("Hay jugadores sin nombre.")
    if len(set(nombres)) != len(nombres):
        err.append("Hay nombres de jugador repetidos.")
    if ganador not in nombres:
        err.append("El ganador no está entre los jugadores.")
    if any(int(j["puntos"]) < 0 for j in jugadores):
        err.append("Hay puntos negativos.")
    if sum(bool(j["ruta_mas_larga"]) for j in jugadores) > 1:
        err.append("Solo un jugador puede tener la ruta más larga.")
    if sum(bool(j["ejercito_mas_grande"]) for j in jugadores) > 1:
        err.append("Solo un jugador puede tener el ejército más grande.")
    for j in jugadores:
        if bool(j["ruta_mas_larga"]) and int(j["longitud_ruta"]) < 5:
            avisos.append(f"{j['jugador']}: la ruta más larga necesita al menos 5 tramos.")
        if bool(j["ejercito_mas_grande"]) and int(j["caballeros"]) < 3:
            avisos.append(f"{j['jugador']}: el ejército más grande necesita al menos 3 caballeros.")
    gan = next((j for j in jugadores if str(j["jugador"]).strip() == ganador), None)
    if gan is not None:
        if int(gan["puntos"]) < 10:
            avisos.append("El ganador tiene menos de 10 puntos (¿variante con otro objetivo?).")
        if int(gan["puntos"]) < max(int(j["puntos"]) for j in jugadores):
            avisos.append("El ganador no es el de mayor puntaje.")
    return err, avisos


def guardar_partida(fecha: date | str, notas: str, jugadores: list[dict],
                    ganador: str, tiradas_texto: str = "",
                    tablero: dict | None = None,
                    construcciones: list[dict] | None = None) -> int:
    nombres = [str(j["jugador"]).strip() for j in jugadores]
    if construcciones and not tablero:
        raise ValueError("Para guardar construcciones hace falta cargar el tablero.")
    tiradas = parsear_tiradas(tiradas_texto, nombres) if tiradas_texto.strip() else []
    pid = siguiente_id()

    filas_j = []
    for orden, j in enumerate(jugadores, start=1):
        fila = {"partida_id": pid, "jugador": nombres[orden - 1], "orden_turno": orden,
                "ganador": int(nombres[orden - 1] == ganador)}
        for c in ["puntos", "poblados", "ciudades", "rutas", "longitud_ruta",
                  "caballeros", "cartas_pv"] + RECURSOS:
            fila[c] = int(j.get(c, 0) or 0)
        fila["ruta_mas_larga"] = int(bool(j.get("ruta_mas_larga")))
        fila["ejercito_mas_grande"] = int(bool(j.get("ejercito_mas_grande")))
        filas_j.append(fila)

    for t in tiradas:
        t["partida_id"] = pid

    _anexar("partidas", COLS_PARTIDAS,
            [{"partida_id": pid, "fecha": str(fecha), "notas": notas}])
    _anexar("jugadores_partida", COLS_JUGADORES, filas_j)
    if tiradas:
        _anexar("tiradas", COLS_TIRADAS, tiradas)
    if tablero:
        _anexar("tablero", COLS_TABLERO, [
            {"partida_id": pid, "fila": h["fila"] + 1, "col": h["col"] + 1,
             "recurso": h["recurso"], "numero": h["numero"]} for h in tablero["hexes"]])
        _anexar("puertos", COLS_PUERTOS, [
            {"partida_id": pid, "posicion": i + 1, "tipo": t} for i, t in enumerate(tablero["puertos"])])
    if construcciones:
        geom = geometria(filas_desde_hexes(tablero["hexes"]))
        _anexar("construcciones", COLS_CONSTR, [
            {"partida_id": pid, "jugador": c["jugador"], "construccion": c["construccion"],
             "ubicacion": c["ubicacion"], "detalle": _detalle(geom, c["construccion"], c["ubicacion"])}
            for c in construcciones])
    return pid


# ---------------------------------------------------------------- Estadísticas
def stats_generales() -> dict:
    p = cargar("partidas", COLS_PARTIDAS)
    j = cargar("jugadores_partida", COLS_JUGADORES)
    t = cargar("tiradas", COLS_TIRADAS)
    if p.empty:
        return {}
    gan = j[j["ganador"] == 1]
    out = {
        "Partidas": len(p),
        "Jugadores distintos": j["jugador"].nunique(),
        "Puntos prom. del ganador": round(gan["puntos"].mean(), 2) if not gan.empty else None,
    }
    if not t.empty:
        out["Turnos prom. por partida"] = round(t.groupby("partida_id").size().mean(), 1)
        out["Tiradas registradas"] = len(t)
    return out


def stats_jugadores() -> pd.DataFrame:
    j = cargar("jugadores_partida", COLS_JUGADORES)
    if j.empty:
        return pd.DataFrame()
    g = j.groupby("jugador")
    res = pd.DataFrame({
        "partidas": g.size(),
        "victorias": g["ganador"].sum(),
        "% victorias": (g["ganador"].mean() * 100).round(1),
        "puntos prom.": g["puntos"].mean().round(2),
        "puntos máx.": g["puntos"].max(),
        "poblados prom.": g["poblados"].mean().round(2),
        "ciudades prom.": g["ciudades"].mean().round(2),
        "rutas prom.": g["rutas"].mean().round(2),
        "% ruta más larga": (g["ruta_mas_larga"].mean() * 100).round(1),
        "% ejército": (g["ejercito_mas_grande"].mean() * 100).round(1),
        "caballeros prom.": g["caballeros"].mean().round(2),
        "cartas PV prom.": g["cartas_pv"].mean().round(2),
    })
    for r in RECURSOS:
        res[f"{r} prom."] = g[r].mean().round(1)
    res["recursos tot. prom."] = (g[RECURSOS].sum().sum(axis=1) / g.size()).round(1)
    return res.sort_values(["victorias", "% victorias"], ascending=False)


def stats_orden_turno() -> pd.DataFrame:
    j = cargar("jugadores_partida", COLS_JUGADORES)
    if j.empty:
        return pd.DataFrame()
    g = j.groupby("orden_turno")
    return pd.DataFrame({
        "partidas": g.size(),
        "victorias": g["ganador"].sum(),
        "% victorias": (g["ganador"].mean() * 100).round(1),
        "puntos prom.": g["puntos"].mean().round(2),
    })


def _tiradas(partida_id: int | None = None) -> pd.DataFrame:
    """Todas las tiradas, o solo las de una partida."""
    t = cargar("tiradas", COLS_TIRADAS)
    return t if partida_id is None else t[t["partida_id"] == partida_id]


def partidas_con_tiradas() -> list[tuple[int, str]]:
    """[(partida_id, fecha)] de las partidas que tienen tiradas cargadas."""
    t = cargar("tiradas", COLS_TIRADAS)
    p = cargar("partidas", COLS_PARTIDAS)
    p = p[p["partida_id"].isin(t["partida_id"].unique())].sort_values("partida_id")
    return [(int(r.partida_id), str(r.fecha)) for r in p.itertuples()]


def stats_dados(partida_id: int | None = None) -> tuple[pd.DataFrame | None, dict | None]:
    """Frecuencia observada vs esperada de las sumas + test chi-cuadrado de bondad de ajuste."""
    t = _tiradas(partida_id)
    if t.empty:
        return None, None
    n = len(t)
    sumas = list(range(2, 13))
    obs = t["suma"].value_counts().reindex(sumas, fill_value=0)
    esp = [n * P_2D6[s] for s in sumas]
    df = pd.DataFrame({
        "suma": sumas,
        "observado": obs.values,
        "esperado": [round(e, 2) for e in esp],
        "% obs.": [round(o / n * 100, 1) for o in obs.values],
        "% esp.": [round(P_2D6[s] * 100, 1) for s in sumas],
    })
    chi2 = sum((o - e) ** 2 / e for o, e in zip(obs.values, esp))
    try:
        from scipy.stats import chi2 as _chi2
        p = float(_chi2.sf(chi2, df=10))
    except ImportError:
        p = None
    return df, {"n": n, "chi2": round(chi2, 2), "p_valor": None if p is None else round(p, 4),
                "siete_obs_%": df.loc[df.suma == 7, "% obs."].iloc[0]}


def _moda_txt(serie: pd.Series) -> str:
    return ", ".join(str(int(m)) for m in serie.mode().tolist())


def stats_descriptivos_dados(partida_id: int | None = None) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Media, mediana, moda, varianza y desvío de la suma de los dados (global y por jugador).
    La varianza y el desvío observados son muestrales (n-1); los teóricos son los de 2d6."""
    t = _tiradas(partida_id)
    if t.empty:
        return None, None
    s = t["suma"]
    var = s.var() if len(s) > 1 else float("nan")
    glob = pd.DataFrame({
        "observado": [str(len(s)), f"{s.mean():.3f}", f"{s.median():.1f}", _moda_txt(s),
                      f"{var:.3f}", f"{var ** 0.5:.3f}", str(int(s.min())), str(int(s.max()))],
        "teórico (2d6)": ["", "7.000", "7.0", "7", f"{35 / 6:.3f}", f"{(35 / 6) ** 0.5:.3f}", "2", "12"],
    }, index=["n", "media", "mediana", "moda", "varianza", "desvío estándar", "mínimo", "máximo"])

    g = t.groupby("jugador")["suma"]
    por_j = pd.DataFrame({
        "tiradas": g.size(),
        "media": g.mean().round(3),
        "mediana": g.median(),
        "desvío estándar": g.std().round(3),
        "% de 7": (g.apply(lambda x: (x == 7).mean()) * 100).round(1),
    })
    return glob, por_j


def stats_recursos_por_numero(partida_id: int | None = None) -> pd.DataFrame | None:
    """Recursos producidos por cada número de dado (solo tiradas con el dato cargado)."""
    t = _tiradas(partida_id).dropna(subset=["recursos"])
    if t.empty:
        return None
    g = t.groupby("suma")["recursos"]
    df = pd.DataFrame({"tiradas con dato": g.size(), "recursos totales": g.sum(),
                       "promedio": g.mean().round(2), "mediana": g.median()})
    return df.reindex(range(2, 13))


def evolucion(metrica: str) -> pd.DataFrame | None:
    """Serie por jugador a lo largo de las partidas (índice = partida_id)."""
    j = cargar("jugadores_partida", COLS_JUGADORES)
    if j.empty:
        return None
    j = j.copy()
    j["recursos_totales"] = j[RECURSOS].sum(axis=1)

    def pv(col):
        return j.pivot_table(index="partida_id", columns="jugador", values=col, aggfunc="sum").sort_index()

    jugo = pv("puntos").notna()
    if metrica == "Puntos por partida":
        return pv("puntos")
    if metrica == "Puntos promedio acumulado":
        return pv("puntos").expanding().mean().where(jugo)
    if metrica == "Victorias acumuladas":
        return pv("ganador").fillna(0).cumsum()
    if metrica == "% de victorias acumulado":
        wins = pv("ganador").fillna(0).cumsum()
        jugadas = jugo.cumsum()
        return (wins / jugadas.where(jugadas > 0) * 100).where(jugo)
    if metrica == "Recursos totales por partida":
        return pv("recursos_totales")
    raise ValueError(metrica)


METRICAS_EVOLUCION = ["Puntos por partida", "Puntos promedio acumulado", "Victorias acumuladas",
                      "% de victorias acumulado", "Recursos totales por partida"]


def evolucion_media_dados(partida_id: int | None = None) -> pd.DataFrame | None:
    """Media acumulada de la suma de los dados, tirada a tirada (converge a 7 si los dados son justos)."""
    t = _tiradas(partida_id)
    if t.empty:
        return None
    t = t.sort_values(["partida_id", "turno"]).reset_index(drop=True)
    out = pd.DataFrame({"media acumulada": t["suma"].expanding().mean()})
    out["esperado"] = 7.0
    out.index = out.index + 1
    out.index.name = "tirada"
    return out


# ---------------------------------------------------------------- Tablero
def validar_tablero(tablero: dict) -> tuple[list[str], list[str]]:
    """tablero = {"forma": "base"|"ext"|"custom", "hexes": [{fila,col,recurso,numero}], "puertos": [tipo]}.
    Los errores impiden guardar; los avisos comparan con la composición estándar (puede haber variantes)."""
    err, av = [], []
    hexes, puertos, forma = tablero["hexes"], tablero["puertos"], tablero.get("forma", "custom")
    if any(h["recurso"] is None for h in hexes):
        err.append(f"Faltan {sum(h['recurso'] is None for h in hexes)} hexágonos por definir.")
    if any(h["recurso"] not in (None, "desierto") and h["numero"] is None for h in hexes):
        err.append("Hay hexágonos con recurso que no tienen número.")
    if any(h["recurso"] == "desierto" and h["numero"] is not None for h in hexes):
        err.append("El desierto no lleva número.")
    if any(p is None for p in puertos):
        err.append("Faltan puertos por definir.")
    if err or forma not in _DISTRIB:
        return err, av

    rec_esp, num_esp, n_puertos = _DISTRIB[forma]
    rec_obs = {k: sum(h["recurso"] == k for h in hexes) for k in rec_esp}
    dif = [f"{k}: {rec_obs[k]} (estándar {v})" for k, v in rec_esp.items() if rec_obs[k] != v]
    if dif:
        av.append("Terrenos distintos del estándar → " + ", ".join(dif))
    num_obs = {k: sum(h["numero"] == k for h in hexes) for k in num_esp}
    dif = [f"{k}: {num_obs[k]} (estándar {v})" for k, v in num_esp.items() if num_obs[k] != v]
    if dif:
        av.append("Fichas de número distintas del estándar → " + ", ".join(dif))
    if len(puertos) != n_puertos:
        av.append(f"Cargaste {len(puertos)} puertos (estándar {n_puertos}).")
    return err, av


def stats_tablero() -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Resumen por material (promedio por partida) y pips por material en cada partida."""
    t = cargar("tablero", COLS_TABLERO)
    if t.empty:
        return None, None
    t = t.copy()
    t["pips"] = t["numero"].map(lambda n: 0 if pd.isna(n) else pips(n))
    n_part = t["partida_id"].nunique()
    r = t[t["recurso"].isin(RECURSOS)]
    g = r.groupby("recurso")
    resumen = pd.DataFrame({
        "hexágonos prom.": (g.size() / n_part).round(2),
        "pips prom.": (g["pips"].sum() / n_part).round(2),
        "pips por hexágono": g["pips"].mean().round(2),
        "6 u 8 prom.": (r[r["numero"].isin([6, 8])].groupby("recurso").size() / n_part).round(2),
    }).reindex(RECURSOS).fillna(0)
    por_partida = (r.pivot_table(index="partida_id", columns="recurso", values="pips", aggfunc="sum", fill_value=0)
                   .reindex(columns=RECURSOS, fill_value=0))
    por_partida["total"] = por_partida.sum(axis=1)
    return resumen, por_partida


def stats_puertos() -> pd.DataFrame | None:
    p = cargar("puertos", COLS_PUERTOS)
    if p.empty:
        return None
    n_part = p["partida_id"].nunique()
    g = p.groupby("tipo").size()
    return pd.DataFrame({"total": g, "prom. por partida": (g / n_part).round(2)}).sort_values("total", ascending=False)


def stats_activaciones() -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Cuántas veces 'salió' cada material: por cada tirada, los hexágonos de ese material con ese número.
    Compara lo observado con lo esperado (tiradas x pips / 36). No descuenta el bloqueo del ladrón.
    Solo usa partidas que tienen tablero y tiradas cargados."""
    tab = cargar("tablero", COLS_TABLERO).dropna(subset=["numero"])
    tir = cargar("tiradas", COLS_TIRADAS)
    comunes = sorted(set(tab["partida_id"]) & set(tir["partida_id"]))
    if not comunes:
        return None, None
    filas = []
    for pid in comunes:
        h = tab[tab["partida_id"] == pid]
        sumas = tir.loc[tir["partida_id"] == pid, "suma"].astype(int)
        cnt, n = sumas.value_counts(), len(sumas)
        fila = {"partida_id": pid, "tiradas": n}
        for r in RECURSOS:
            nums = h.loc[h["recurso"] == r, "numero"].astype(int)
            fila[f"{r} obs."] = int(sum(cnt.get(k, 0) for k in nums))
            fila[f"{r} esp."] = round(n * sum(pips(k) for k in nums) / 36, 1)
        filas.append(fila)
    por_partida = pd.DataFrame(filas)
    resumen = pd.DataFrame({
        "observadas": [int(por_partida[f"{r} obs."].sum()) for r in RECURSOS],
        "esperadas": [round(por_partida[f"{r} esp."].sum(), 1) for r in RECURSOS],
    }, index=RECURSOS)
    resumen["diferencia %"] = ((resumen["observadas"] - resumen["esperadas"])
                               / resumen["esperadas"].where(resumen["esperadas"] > 0) * 100).round(1)
    return resumen, por_partida


# ---------------------------------------------------------------- Exportación
# Cada partida se exporta a UN CSV en formato largo: las filas de todas las secciones apiladas en una
# sola tabla, con la columna "seccion" que indica a cuál pertenece cada fila.
SECCIONES = {
    "partida": ("partidas", COLS_PARTIDAS),
    "jugadores": ("jugadores_partida", COLS_JUGADORES),
    "tiradas": ("tiradas", COLS_TIRADAS),
    "tablero": ("tablero", COLS_TABLERO),
    "puertos": ("puertos", COLS_PUERTOS),
    "construcciones": ("construcciones", COLS_CONSTR),
}
COLS_EXPORT = ["partida_id", "seccion"] + list(dict.fromkeys(
    c for _, cols in SECCIONES.values() for c in cols if c != "partida_id"))


def _enteros_donde_se_pueda(df: pd.DataFrame) -> pd.DataFrame:
    """Evita que los enteros se escriban como 10.0 al mezclar secciones con huecos."""
    for c in df.columns:
        s = pd.to_numeric(df[c], errors="coerce")
        if s.notna().any() and s.notna().sum() == df[c].notna().sum() and (s.dropna() % 1 == 0).all():
            df[c] = s.astype("Int64")
    return df


def partida_a_df(pid: int) -> pd.DataFrame:
    filas = []
    for sec, (nombre, cols) in SECCIONES.items():
        df = cargar(nombre, cols)
        for fila in df[df["partida_id"] == pid].to_dict("records"):
            filas.append({**fila, "seccion": sec})
    return _enteros_donde_se_pueda(pd.DataFrame(filas, columns=COLS_EXPORT))


def _nombre_archivo(pid: int, fecha) -> str:
    fecha = re.sub(r"[^0-9A-Za-z_-]", "", str(fecha))
    return f"partida_{int(pid):03d}_{fecha}.csv" if fecha else f"partida_{int(pid):03d}.csv"


def listar_exportables() -> list[tuple[int, str]]:
    p = cargar("partidas", COLS_PARTIDAS)
    return [(int(r.partida_id), _nombre_archivo(r.partida_id, r.fecha)) for r in p.itertuples()]


def exportar_carpeta(destino: Path | str = EXPORT_DIR) -> list[Path]:
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    rutas = []
    for pid, nombre in listar_exportables():
        ruta = destino / nombre
        partida_a_df(pid).to_csv(ruta, index=False, encoding="utf-8-sig")
        rutas.append(ruta)
    return rutas


def exportar_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for pid, nombre in listar_exportables():
            z.writestr(f"data/{nombre}", partida_a_df(pid).to_csv(index=False).encode("utf-8-sig"))
    return buf.getvalue()


def leer_partida_csv(ruta: Path | str) -> dict[str, pd.DataFrame]:
    """Lee un CSV exportado y devuelve {seccion: DataFrame} con las columnas originales de cada tabla."""
    df = pd.read_csv(ruta)
    return {sec: df[df["seccion"] == sec][cols].reset_index(drop=True)
            for sec, (_, cols) in SECCIONES.items() if (df["seccion"] == sec).any()}


# ---------------------------------------------------------------- Construcciones en el mapa
def filas_desde_hexes(hexes: list[dict]) -> list[int]:
    """Hexágonos por fila a partir de la lista del formulario (fila/col desde 0)."""
    n = max(h["fila"] for h in hexes) + 1
    return [sum(h["fila"] == i for h in hexes) for i in range(n)]


def _detalle(geom: dict, construccion: str, ubicacion: int) -> str:
    """Texto autoexplicativo para el CSV: hexágonos que toca un vértice, o vértices que une una arista."""
    if construccion == "ruta":
        a, b = geom["aristas"][ubicacion]["v"]
        return f"v{a}-v{b}"
    return ",".join(f"f{i}c{j}" for i, j in geom["vertices"][ubicacion]["hexes"])


def validar_construcciones(constr: list[dict], filas: list[int], jugadores: list[dict]) -> tuple[list[str], list[str]]:
    """Errores: ids inexistentes o lugares ocupados dos veces. Avisos: regla de distancia, piezas de más
    y diferencias con los conteos de la tabla de jugadores."""
    err, av = [], []
    geom = geometria(filas)
    nv, ne = len(geom["vertices"]), len(geom["aristas"])
    nombres = {str(j["jugador"]).strip() for j in jugadores}
    en_v, en_e = {}, {}
    for c in constr:
        u, quien = c["ubicacion"], c["jugador"]
        if quien not in nombres:
            err.append(f"El jugador '{quien}' no está en la partida.")
            continue
        if c["construccion"] == "ruta":
            if u not in geom["aristas"]:
                err.append(f"La arista {u} no existe (hay {ne}).")
            elif u in en_e:
                err.append(f"La arista {u} tiene dos rutas ({en_e[u]} y {quien}).")
            else:
                en_e[u] = quien
        else:
            if u not in geom["vertices"]:
                err.append(f"El vértice {u} no existe (hay {nv}).")
            elif u in en_v:
                err.append(f"El vértice {u} tiene dos construcciones ({en_v[u]} y {quien}).")
            else:
                en_v[u] = quien
    if err:
        return err, av

    for v in sorted(en_v):
        for w in sorted(geom["vecinos"][v]):
            if v < w and w in en_v:
                av.append(f"Los vértices {v} y {w} están pegados: rompe la regla de distancia.")
    for j in jugadores:
        n = str(j["jugador"]).strip()
        propias = [c for c in constr if c["jugador"] == n]
        if not propias:
            continue
        for tipo, col in (("poblado", "poblados"), ("ciudad", "ciudades"), ("ruta", "rutas")):
            cargadas = sum(c["construccion"] == tipo for c in propias)
            if cargadas > LIMITES_PIEZAS[tipo]:
                av.append(f"{n}: {cargadas} {col} superan las {LIMITES_PIEZAS[tipo]} piezas del juego.")
            if cargadas != int(j.get(col, 0) or 0):
                av.append(f"{n}: cargaste {cargadas} {col} en el mapa pero la tabla dice {int(j.get(col, 0) or 0)}.")
    return err, av


def stats_construcciones() -> pd.DataFrame | None:
    """Producción esperada de cada jugador según dónde construyó: pips por material (poblado = 1x, ciudad = 2x),
    hexágonos distintos que toca y piezas puestas. Usa las ubicaciones finales, sin el momento en que se construyó."""
    tab = cargar("tablero", COLS_TABLERO)
    con = cargar("construcciones", COLS_CONSTR)
    jug = cargar("jugadores_partida", COLS_JUGADORES)
    comunes = sorted(set(tab["partida_id"]) & set(con["partida_id"]))
    if not comunes:
        return None
    filas = []
    for pid in comunes:
        t = tab[tab["partida_id"] == pid]
        geom = geometria(t.groupby("fila").size().sort_index().tolist())
        terreno = {(int(r.fila), int(r.col)): (r.recurso, r.numero) for r in t.itertuples()}
        for quien, g in con[con["partida_id"] == pid].groupby("jugador", sort=False):
            pts, tocados = {r: 0 for r in RECURSOS}, set()
            for c in g[g["construccion"].isin(["poblado", "ciudad"])].itertuples():
                mult = 2 if c.construccion == "ciudad" else 1
                for hx in geom["vertices"][int(c.ubicacion)]["hexes"]:
                    rec, num = terreno[hx]
                    if rec in RECURSOS and pd.notna(num):
                        pts[rec] += mult * pips(num)
                        tocados.add(hx)
            fila = {"partida_id": pid, "jugador": quien}
            fila.update({f"{r} pips": pts[r] for r in RECURSOS})
            fila["pips totales"] = sum(pts.values())
            fila["hexágonos"] = len(tocados)
            for tipo, col in (("poblado", "poblados"), ("ciudad", "ciudades"), ("ruta", "rutas")):
                fila[col] = int((g["construccion"] == tipo).sum())
            filas.append(fila)
    df = pd.DataFrame(filas)
    gan = jug[["partida_id", "jugador", "ganador"]]
    return df.merge(gan, on=["partida_id", "jugador"], how="left")


def stats_dados_por_partida() -> pd.DataFrame | None:
    """Una fila por partida con las medidas de la suma de los dados, para compararlas."""
    t = cargar("tiradas", COLS_TIRADAS)
    if t.empty:
        return None
    g = t.groupby("partida_id")["suma"]
    df = pd.DataFrame({
        "tiradas": g.size(),
        "media": g.mean().round(3),
        "mediana": g.median(),
        "moda": g.apply(_moda_txt),
        "desvío estándar": g.std().round(3),
        "% de 7": (g.apply(lambda x: (x == 7).mean()) * 100).round(1),
    })
    fechas = cargar("partidas", COLS_PARTIDAS).set_index("partida_id")["fecha"]
    df.insert(0, "fecha", df.index.map(fechas))
    return df
