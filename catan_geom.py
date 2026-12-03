"""Geometría del tablero de Catan: vértices (poblados/ciudades), aristas (rutas) y dibujo SVG.

Los hexágonos se acomodan en filas centradas (punta hacia arriba). A cada vértice y a cada arista se le
asigna un número de arriba hacia abajo y de izquierda a derecha; la numeración solo depende de la cantidad
de hexágonos por fila, así que es siempre la misma para la misma forma de tablero.
"""
from __future__ import annotations

import html
import math
import re

SQ3 = math.sqrt(3)

COLORES_TERRENO = {"madera": "#4f8f4a", "ladrillo": "#c9754c", "lana": "#a8d06b",
                   "trigo": "#f0cf5a", "mineral": "#9fb0ba", "desierto": "#e8d9aa"}
EMOJI = {"madera": "🌲", "ladrillo": "🧱", "lana": "🐑", "trigo": "🌾", "mineral": "⛰️", "desierto": "🏜️"}
COLORES_JUGADOR = ["#d32f2f", "#1976d2", "#f57c00", "#fafafa", "#2e7d32", "#6d4c41"]
NOMBRES_COLOR = ["rojo", "azul", "naranja", "blanco", "verde", "marrón"]


def _r(v: float) -> float:
    return round(v, 3)


def geometria(filas: list[int]) -> dict:
    """filas = cantidad de hexágonos de cada fila (de arriba hacia abajo). Los hexágonos se indican (fila, col), desde 1."""
    centros, hex_esquinas, vert_hexes, aristas_set = {}, {}, {}, set()
    for i, k in enumerate(filas, start=1):
        for j in range(1, k + 1):
            cx, cy = (j - (k + 1) / 2) * SQ3, (i - 1) * 1.5
            centros[(i, j)] = (cx, cy)
            claves = []
            for m in range(6):
                a = math.radians(60 * m - 30)
                p = (_r(cx + math.cos(a)), _r(cy + math.sin(a)))
                vert_hexes.setdefault(p, []).append((i, j))
                claves.append(p)
            hex_esquinas[(i, j)] = claves
            for m in range(6):
                aristas_set.add(frozenset((claves[m], claves[(m + 1) % 6])))

    orden = sorted(vert_hexes, key=lambda p: (p[1], p[0]))
    vid = {p: n for n, p in enumerate(orden, start=1)}
    vertices = {vid[p]: {"x": p[0], "y": p[1], "hexes": sorted(vert_hexes[p])} for p in orden}

    lista = []
    for e in aristas_set:
        a, b = tuple(e)
        lista.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, tuple(sorted((vid[a], vid[b])))))
    lista.sort(key=lambda t: (_r(t[1]), _r(t[0])))
    aristas = {n: {"v": t[2], "x": t[0], "y": t[1]} for n, t in enumerate(lista, start=1)}

    vecinos = {v: set() for v in vertices}
    for e in aristas.values():
        a, b = e["v"]
        vecinos[a].add(b)
        vecinos[b].add(a)
    return {"filas": list(filas), "centros": centros, "vertices": vertices, "aristas": aristas,
            "vecinos": vecinos, "hex_vertices": {h: [vid[p] for p in ps] for h, ps in hex_esquinas.items()}}


def parsear_ids(texto: str, maximo: int) -> list[int]:
    """'3, 7 12' -> [3, 7, 12]. Valida que cada id esté entre 1 y maximo."""
    ids = []
    for tok in re.split(r"[,\s;]+", texto.strip()):
        if not tok:
            continue
        if not tok.isdigit() or not 1 <= int(tok) <= maximo:
            raise ValueError(f"'{tok}' no es válido: usá números de 1 a {maximo}.")
        ids.append(int(tok))
    return ids


# ------------------------------------------------------------------ SVG
def svg_mapa(terrenos: dict, geom: dict, modo: str = "vertices", construcciones: list[dict] | None = None,
             colores: dict | None = None, escala: int = 54) -> str:
    """Dibuja el tablero.
    terrenos: {(fila, col): (recurso, numero)}
    modo: 'vertices' (numera los vértices), 'aristas' (numera las aristas) o 'partida' (dibuja las construcciones)
    construcciones: [{'jugador', 'construccion': poblado|ciudad|ruta, 'ubicacion': id}]
    colores: {jugador: color}  (también arma la leyenda)"""
    S, margen = escala, 24
    filas = geom["filas"]
    ancho_tab = max(filas) * SQ3 * S
    alto_tab = ((len(filas) - 1) * 1.5 + 2) * S
    n_leyenda = len(colores) if colores else 0
    alto_ley = 30 * math.ceil(n_leyenda / 3) + 10 if n_leyenda else 0
    ancho, alto = ancho_tab + 2 * margen, alto_tab + 2 * margen + alto_ley
    ox, oy = margen + ancho_tab / 2, margen + S

    def P(x, y):
        return ox + x * S, oy + y * S

    V, A = geom["vertices"], geom["aristas"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho:.0f}" height="{alto:.0f}" '
           f'viewBox="0 0 {ancho:.0f} {alto:.0f}" font-family="Arial, Helvetica, sans-serif">',
           f'<rect width="100%" height="100%" rx="14" fill="#cfe8f7"/>']

    for h, vids in geom["hex_vertices"].items():
        rec, num = terrenos.get(h, (None, None))
        pts = " ".join(f"{P(V[v]['x'], V[v]['y'])[0]:.1f},{P(V[v]['x'], V[v]['y'])[1]:.1f}" for v in vids)
        out.append(f'<polygon points="{pts}" fill="{COLORES_TERRENO.get(rec, "#d9dee2")}" '
                   'stroke="#7a6a3a" stroke-width="1.5"/>')
        cx, cy = P(*geom["centros"][h])
        out.append(f'<text x="{cx:.1f}" y="{cy - 14:.1f}" font-size="11" text-anchor="middle" fill="#1b1b1b">{rec or "?"}</text>')
        if num is not None:
            rojo = "#c62828" if int(num) in (6, 8) else "#222"
            out.append(f'<circle cx="{cx:.1f}" cy="{cy + 9:.1f}" r="12" fill="#fdf6e3" stroke="#8a7a55"/>')
            out.append(f'<text x="{cx:.1f}" y="{cy + 14:.1f}" font-size="13" font-weight="bold" '
                       f'text-anchor="middle" fill="{rojo}">{int(num)}</text>')

    if modo == "vertices":
        for vid, v in V.items():
            x, y = P(v["x"], v["y"])
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="9" fill="#fff" stroke="#333"/>')
            out.append(f'<text x="{x:.1f}" y="{y + 3.5:.1f}" font-size="10" text-anchor="middle" fill="#111">{vid}</text>')
    elif modo == "aristas":
        for eid, e in A.items():
            (x1, y1), (x2, y2) = P(V[e["v"][0]]["x"], V[e["v"][0]]["y"]), P(V[e["v"][1]]["x"], V[e["v"][1]]["y"])
            out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#444" stroke-width="2"/>')
        for eid, e in A.items():
            x, y = P(e["x"], e["y"])
            out.append(f'<rect x="{x - 11:.1f}" y="{y - 8:.1f}" width="22" height="16" rx="5" fill="#fff8c4" stroke="#a67c00"/>')
            out.append(f'<text x="{x:.1f}" y="{y + 3.5:.1f}" font-size="10" text-anchor="middle" fill="#111">{eid}</text>')
    elif modo == "partida" and construcciones:
        col = colores or {}
        for c in construcciones:                      # primero las rutas, para que queden debajo
            if c["construccion"] != "ruta" or c["ubicacion"] not in A:
                continue
            a, b = A[c["ubicacion"]]["v"]
            (x1, y1), (x2, y2) = P(V[a]["x"], V[a]["y"]), P(V[b]["x"], V[b]["y"])
            color = col.get(c["jugador"], "#999")
            out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#222" '
                       'stroke-width="13" stroke-linecap="round"/>')
            out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
                       'stroke-width="8" stroke-linecap="round"/>')
        for c in construcciones:
            if c["construccion"] == "ruta" or c["ubicacion"] not in V:
                continue
            x, y = P(V[c["ubicacion"]]["x"], V[c["ubicacion"]]["y"])
            color = col.get(c["jugador"], "#999")
            if c["construccion"] == "ciudad":
                forma = [(-14, 10), (-14, -3), (-5, -3), (-5, -13), (5, -13), (5, -3), (14, -3), (14, 10)]
            else:
                forma = [(-9, 9), (-9, -3), (0, -12), (9, -3), (9, 9)]
            pts = " ".join(f"{x + dx:.1f},{y + dy:.1f}" for dx, dy in forma)
            out.append(f'<polygon points="{pts}" fill="{color}" stroke="#111" stroke-width="1.8"/>')

    if colores:
        por_fila = 3
        for i, (nombre, color) in enumerate(colores.items()):
            x = margen + (i % por_fila) * (ancho - 2 * margen) / por_fila
            y = margen + alto_tab + 16 + (i // por_fila) * 30
            out.append(f'<circle cx="{x + 9:.1f}" cy="{y:.1f}" r="8" fill="{color}" stroke="#111" stroke-width="1.5"/>')
            out.append(f'<text x="{x + 24:.1f}" y="{y + 4:.1f}" font-size="13" fill="#111">{html.escape(str(nombre))}</text>')
    out.append("</svg>")
    return "".join(out)
