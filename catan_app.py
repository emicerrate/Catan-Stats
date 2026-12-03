"""Catan Stats con Streamlit.  Uso: streamlit run catan_app.py"""
from datetime import date

import pandas as pd
import streamlit as st

import catan_core as core
import catan_geom as geo

st.set_page_config(page_title="Catan Stats", page_icon="🎲", layout="wide")
st.title("🎲 Catan Stats")
pagina = st.sidebar.radio("Sección", ["Cargar partida", "Estadísticas", "Datos crudos", "Exportar"])

EMOJI = {"madera": "🌲", "ladrillo": "🧱", "lana": "🐑", "trigo": "🌾", "mineral": "⛰️", "desierto": "🏜️"}
COLORES = {"madera": "#2e7d32", "ladrillo": "#c0603a", "lana": "#9ccc65",
           "trigo": "#f2c94c", "mineral": "#90a4ae", "desierto": "#e6d3a3"}
FORMAS = {
    "Base (19 hexágonos, 9 puertos)": ([3, 4, 5, 4, 3], 9, "base"),
    "5-6 jugadores (30 hexágonos, 11 puertos)": ([3, 4, 5, 6, 5, 4, 3], 11, "ext"),
    "Personalizada": (None, None, "custom"),
}


def fmt_terreno(x):
    return "—" if x is None else EMOJI[x]


def fmt_puerto(x):
    if x is None:
        return "—"
    return "3:1 (cualquiera)" if x == "3:1" else f"2:1 {x} {EMOJI[x]}"


# ------------------------------------------------------------------ Tablero
def formulario_tablero(n_jugadores: int) -> dict:
    """Grilla hexágono por hexágono. Devuelve {"forma", "hexes", "puertos"} (puede estar incompleto)."""
    nombres = list(FORMAS)
    forma_txt = st.selectbox("Forma del tablero", nombres, index=1 if n_jugadores > 4 else 0,
                             key=f"forma_{n_jugadores > 4}")
    filas, n_puertos, forma = FORMAS[forma_txt]
    if filas is None:
        c1, c2 = st.columns(2)
        txt = c1.text_input("Hexágonos por fila, separados por coma", "3,4,5,4,3")
        try:
            filas = [int(x) for x in txt.split(",") if x.strip()]
            assert filas and all(1 <= k <= 8 for k in filas)
        except (ValueError, AssertionError):
            st.error("Ingresá números entre 1 y 8 separados por coma, por ejemplo 3,4,5,4,3.")
            return {"forma": forma, "filas": [], "hexes": [], "puertos": []}
        n_puertos = int(c2.number_input("Cantidad de puertos", 0, 20, 9))

    st.caption("Terrenos: " + " · ".join(f"{EMOJI[t]} {t}" for t in core.TERRENOS)
               + ". Cada recuadro es un hexágono: elegí su terreno y después aparece el selector del número. "
               "Cargá las filas de izquierda a derecha, de arriba hacia abajo.")
    mx = max(filas)
    hexes = []
    for i, k in enumerate(filas):
        pad = mx - k
        spec = ([pad] if pad else []) + [2] * k + ([pad] if pad else [])
        cols = st.columns(spec)
        off = 1 if pad else 0
        for j in range(k):
            with cols[off + j]:
                with st.container(border=True):  # un recuadro = un hexágono
                    rec = st.selectbox(f"Terreno fila {i + 1}, hex {j + 1}", [None] + core.TERRENOS,
                                       key=f"rec_{forma}_{i}_{j}", format_func=fmt_terreno,
                                       label_visibility="collapsed")
                    num = None
                    if rec == "desierto":
                        st.caption("sin número")
                    elif rec is not None:
                        num = st.selectbox(f"Número fila {i + 1}, hex {j + 1}", [None] + core.NUMEROS,
                                           key=f"num_{forma}_{i}_{j}",
                                           format_func=lambda x: "—" if x is None else str(x),
                                           label_visibility="collapsed")
                hexes.append({"fila": i, "col": j, "recurso": rec, "numero": num})

    st.markdown("**Puertos** (en sentido horario, empezando por la esquina superior izquierda)")
    puertos = []
    pcols = st.columns(4)
    for p in range(n_puertos):
        with pcols[p % 4]:
            puertos.append(st.selectbox(f"Puerto {p + 1}", [None] + core.PUERTO_TIPOS,
                                        key=f"puerto_{forma}_{p}", format_func=fmt_puerto))
    st.markdown("**Vista previa**")
    st.markdown(html_tablero(pd.DataFrame(hexes)), unsafe_allow_html=True)
    return {"forma": forma, "filas": filas, "hexes": hexes, "puertos": puertos}


def html_tablero(tab: pd.DataFrame) -> str:
    filas = []
    for _, g in tab.sort_values(["fila", "col"]).groupby("fila"):
        celdas = ""
        for _, h in g.iterrows():
            rec = None if pd.isna(h["recurso"]) else h["recurso"]
            num = "" if pd.isna(h["numero"]) else int(h["numero"])
            color_num = "#c62828" if num in (6, 8) else "#111"
            celdas += (
                f'<div style="width:78px;height:90px;margin:0 2px;background:{COLORES.get(rec, "#cfd8dc")};'
                'clip-path:polygon(50% 0%,100% 25%,100% 75%,50% 100%,0% 75%,0% 25%);display:flex;'
                'flex-direction:column;align-items:center;justify-content:center;font-family:sans-serif;">'
                f'<span style="font-size:22px">{EMOJI.get(rec, "❔")}</span>'
                f'<b style="font-size:18px;color:{color_num}">{num}</b></div>')
        filas.append(f'<div style="display:flex;justify-content:center;margin-top:-22px">{celdas}</div>')
    return '<div style="padding-top:22px">' + "".join(filas) + "</div>"


def formulario_construcciones(tablero: dict, nombres: list[str]) -> dict:
    """Mapas numerados + un campo por jugador y tipo de pieza. Devuelve {"items": [...], "errores": [...]}."""
    geom = geo.geometria(tablero["filas"])
    terr = {(h["fila"] + 1, h["col"] + 1): (h["recurso"], h["numero"]) for h in tablero["hexes"]}
    colores = {n: geo.COLORES_JUGADOR[i % 6] for i, n in enumerate(nombres)}
    nv, ne = len(geom["vertices"]), len(geom["aristas"])

    st.caption(f"Este tablero tiene {nv} vértices (para poblados y ciudades) y {ne} aristas (para rutas). "
               "Buscá el número de cada lugar en los mapas y escribilos separados por coma o espacio, "
               "por ejemplo: 5, 12, 30.")
    t1, t2 = st.tabs(["Vértices (poblados y ciudades)", "Aristas (rutas)"])
    with t1:
        st.image(geo.svg_mapa(terr, geom, "vertices"))
    with t2:
        st.image(geo.svg_mapa(terr, geom, "aristas"))

    items, errores = [], []
    campos = [("poblado", "Poblados (vértices)", nv),
              ("ciudad", "Ciudades (vértices)", nv),
              ("ruta", "Rutas (aristas)", ne)]
    for idx, nombre in enumerate(nombres):
        st.markdown(f"**{nombre}** · {geo.NOMBRES_COLOR[idx % 6]}")
        for col, (tipo, etiqueta, maximo) in zip(st.columns(3), campos):
            txt = col.text_input(etiqueta, key=f"constr_{tipo}_{idx}")
            try:
                for u in geo.parsear_ids(txt, maximo):
                    items.append({"jugador": nombre, "construccion": tipo, "ubicacion": u})
            except ValueError as e:
                errores.append(f"{nombre} · {etiqueta}: {e}")
    for e in errores:
        st.error(e)
    st.markdown("**Vista previa de las construcciones**")
    st.image(geo.svg_mapa(terr, geom, "partida", items, colores))
    return {"items": items, "errores": errores}


def svg_partida_guardada(pid: int) -> str | None:
    """Dibuja el tablero con las construcciones de una partida ya guardada (colores según el orden de turno)."""
    tab = core.cargar("tablero", core.COLS_TABLERO)
    con = core.cargar("construcciones", core.COLS_CONSTR)
    jug = core.cargar("jugadores_partida", core.COLS_JUGADORES)
    tab, con, jug = (d[d["partida_id"] == pid] for d in (tab, con, jug))
    if tab.empty or con.empty:
        return None
    geom = geo.geometria(tab.groupby("fila").size().sort_index().tolist())
    terr = {(int(r.fila), int(r.col)): (r.recurso, None if pd.isna(r.numero) else int(r.numero))
            for r in tab.itertuples()}
    orden = jug.sort_values("orden_turno")
    colores = {r.jugador: geo.COLORES_JUGADOR[(int(r.orden_turno) - 1) % 6] for r in orden.itertuples()}
    items = [{"jugador": r.jugador, "construccion": r.construccion, "ubicacion": int(r.ubicacion)}
             for r in con.itertuples()]
    return geo.svg_mapa(terr, geom, "partida", items, colores)


# ------------------------------------------------------------------ Páginas
def pagina_cargar():
    st.header("Nueva partida")
    c1, c2 = st.columns(2)
    fecha = c1.date_input("Fecha", date.today())
    n = int(c2.number_input("Cantidad de jugadores (2 a 6)", 2, 6, 4))

    st.caption("La columna **orden** define el turno: 1 juega primero, 2 segundo, y así. "
               "Para cambiar posiciones, editá esos números (no se pueden repetir). "
               "Las tiradas de dados se asignan siguiendo ese orden.")
    base = pd.DataFrame({
        "orden": list(range(1, n + 1)),
        "jugador": [f"Jugador {i + 1}" for i in range(n)],
        "puntos": 0, "poblados": 2, "ciudades": 0, "rutas": 2,
        "ruta_mas_larga": False, "longitud_ruta": 0,
        "ejercito_mas_grande": False, "caballeros": 0, "cartas_pv": 0,
        **{r: 0 for r in core.RECURSOS},
    })
    ed = st.data_editor(
        base, key=f"editor_{n}", hide_index=True, num_rows="fixed",
        column_config={"orden": st.column_config.NumberColumn(
            "orden", min_value=1, max_value=n, step=1, format="%d", help="Posición de turno (1 = primero)")})

    nombres = [str(x).strip() for x in ed["jugador"]]
    idx_mejor = int(ed["puntos"].idxmax()) if len(ed) else 0
    ganador = st.selectbox("Ganador", nombres, index=idx_mejor)
    notas = st.text_input("Notas (opcional)")
    tiradas = st.text_area(
        "Tiradas de dados en orden (opcional)",
        placeholder="Sumas: 6 8 7 4 ...   o pares: 3+3 4+4 1+6 ...",
        help="Opcional: agregá /N con los recursos que se repartieron en esa tirada. "
             "Ejemplos: 8/3 (salió 8 y se repartieron 3) · 3+5/3 · 7 (el 7 no reparte).",
    )

    usar_tablero = st.checkbox("Cargar el tablero de esta partida (hexágonos, números y puertos)")
    tablero = formulario_tablero(n) if usar_tablero else None

    constr = None
    if tablero is not None and tablero["hexes"]:
        if st.checkbox("Cargar dónde construyó cada jugador (poblados, ciudades y rutas)"):
            orden_ok, e_orden = core.ordenar_jugadores(ed.to_dict("records"))
            filas_j = ed.to_dict("records") if e_orden else orden_ok  # en orden de turno si es válido
            constr = formulario_construcciones(tablero, [str(j["jugador"]).strip() for j in filas_j])

    if st.button("Guardar partida", type="primary"):
        jugadores, errores = core.ordenar_jugadores(ed.to_dict("records"))
        if errores:
            for e in errores:
                st.error(e)
            return
        errores, avisos = core.validar_partida(jugadores, ganador)
        if tablero is not None:
            e_t, a_t = core.validar_tablero(tablero)
            errores += e_t
            avisos += a_t
        if constr is not None:
            if constr["errores"]:
                st.error("Hay errores en las construcciones (marcados arriba): corregilos para poder guardar.")
                return
            e_c, a_c = core.validar_construcciones(constr["items"], tablero["filas"], jugadores)
            errores += e_c
            avisos += a_c
        for a in avisos:
            st.warning(a)
        if errores:
            for e in errores:
                st.error(e)
            return
        try:
            pid = core.guardar_partida(fecha, notas, jugadores, ganador, tiradas, tablero,
                                       constr["items"] if constr else None)
        except ValueError as e:
            st.error(str(e))
            return
        st.success(f"Partida #{pid} guardada.")


def tab_mapa():
    resumen, por_partida = core.stats_tablero()
    if resumen is None:
        st.info("Todavía no hay tableros cargados. Marcá \"Cargar el tablero\" al cargar una partida.")
        return

    st.subheader("Tablero por material")
    st.caption("Pips = puntitos de la ficha (6 y 8 valen 5, 2 y 12 valen 1): miden cuánto produce un material.")
    st.bar_chart(resumen["pips prom."])
    st.dataframe(resumen)

    st.subheader("Pips por material en cada partida")
    st.dataframe(por_partida)

    st.subheader("Ver un tablero")
    tab = core.cargar("tablero", core.COLS_TABLERO)
    pid = st.selectbox("Partida", sorted(tab["partida_id"].unique()))
    st.markdown(html_tablero(tab[tab["partida_id"] == pid]), unsafe_allow_html=True)
    pu = core.cargar("puertos", core.COLS_PUERTOS)
    pu = pu[pu["partida_id"] == pid].sort_values("posicion")
    if not pu.empty:
        st.markdown("**Puertos (sentido horario):** " + " · ".join(
            f"{int(r.posicion)}. {fmt_puerto(r.tipo)}" for r in pu.itertuples()))

    puertos = core.stats_puertos()
    if puertos is not None:
        st.subheader("Puertos")
        st.dataframe(puertos)

    st.subheader("Construcciones en el mapa")
    prod = core.stats_construcciones()
    if prod is None:
        st.info("Todavía no hay partidas con construcciones cargadas. Marcá \"Cargar dónde construyó cada "
                "jugador\" al cargar una partida con tablero.")
    else:
        pid_c = st.selectbox("Partida", sorted(prod["partida_id"].unique()), key="pid_construcciones")
        svg = svg_partida_guardada(int(pid_c))
        if svg:
            st.image(svg)
        st.dataframe(prod[prod["partida_id"] == pid_c].drop(columns="partida_id"), hide_index=True)
        st.caption("Los pips miden la producción esperada de cada jugador (los puntitos de las fichas de los "
                   "hexágonos que toca; la ciudad cuenta doble). Usa las posiciones finales, no cuándo se construyó.")
        if len(prod) > 1 and prod["ganador"].notna().any():
            st.markdown("**Ganadores vs. el resto** (promedio de todas las partidas con construcciones)")
            res = (prod.assign(ganador=prod["ganador"].map({1: "ganador", 0: "no ganador"}))
                   .groupby("ganador")[["pips totales", "hexágonos", "poblados", "ciudades", "rutas"]].mean().round(2))
            st.dataframe(res)

    st.subheader("Cuántas veces salió cada material")
    resumen_a, por_partida_a = core.stats_activaciones()
    if resumen_a is None:
        st.info("Hace falta al menos una partida con tablero y tiradas cargados.")
    else:
        st.bar_chart(resumen_a[["observadas", "esperadas"]])
        st.dataframe(resumen_a)
        st.caption("Cada tirada suma una activación por cada hexágono del material con ese número. "
                   "La esperada es tiradas × pips / 36. No descuenta el hexágono bloqueado por el ladrón.")
        with st.expander("Detalle por partida"):
            st.dataframe(por_partida_a, hide_index=True)


def pagina_stats():
    st.header("Estadísticas")
    gen = core.stats_generales()
    if not gen:
        st.info("Todavía no hay partidas cargadas.")
        return

    cols = st.columns(len(gen))
    for col, (k, v) in zip(cols, gen.items()):
        col.metric(k, v)

    tab_j, tab_evo, tab_dados, tab_map = st.tabs(["Jugadores", "Evolución en el tiempo", "Dados", "Mapa"])

    with tab_j:
        st.subheader("Por jugador")
        st.dataframe(core.stats_jugadores())
        st.subheader("Por orden de turno")
        orden = core.stats_orden_turno()
        st.dataframe(orden)
        st.bar_chart(orden["% victorias"])

    with tab_evo:
        metrica = st.selectbox("Métrica", core.METRICAS_EVOLUCION)
        evo = core.evolucion(metrica)
        st.line_chart(evo)
        st.caption("El eje X es el número de partida (partida_id), en orden de carga.")
        with st.expander("Ver tabla"):
            st.dataframe(evo)
        media = core.evolucion_media_dados()
        if media is not None:
            st.subheader("Media acumulada de los dados")
            st.line_chart(media)
            st.caption("Con dados justos la curva tiende a 7 a medida que se acumulan tiradas.")

    with tab_dados:
        partidas_t = core.partidas_con_tiradas()
        if not partidas_t:
            st.info("No hay tiradas registradas.")
        else:
            etiquetas = {f"Partida #{pid} · {fecha}": pid for pid, fecha in partidas_t}
            sel = st.selectbox("Partida", ["Todas las partidas"] + list(etiquetas), key="alcance_dados")
            pid = etiquetas.get(sel)

            glob, por_jugador = core.stats_descriptivos_dados(pid)
            st.subheader("Medidas descriptivas de la suma de los dados")
            st.dataframe(glob)
            st.caption("Varianza y desvío observados: muestrales (n-1). Los teóricos corresponden a 2 dados de 6 caras.")

            st.subheader("Frecuencias")
            dados, test = core.stats_dados(pid)
            st.bar_chart(dados.set_index("suma")[["observado", "esperado"]])
            st.dataframe(dados, hide_index=True)
            st.write(f"n = {test['n']} · χ² = {test['chi2']} · p-valor = {test['p_valor']} (gl = 10)")
            if (dados["esperado"] < 5).any():
                st.caption("Con tan pocas tiradas, varias frecuencias esperadas son menores a 5 (por ejemplo el 2 y el 12): "
                           "el χ² es solo orientativo. Para una conclusión más confiable, mirá todas las partidas juntas.")
            else:
                st.caption("Un p-valor bajo (< 0.05) sugeriría dados sesgados.")

            st.subheader("Por jugador")
            st.dataframe(por_jugador)

            media = core.evolucion_media_dados(pid)
            st.subheader("Media acumulada")
            st.line_chart(media)
            st.caption("Con dados justos la curva tiende a 7 a medida que se acumulan tiradas.")

            st.subheader("Recursos producidos por número de dado")
            rec = core.stats_recursos_por_numero(pid)
            if rec is None:
                st.info("Ninguna tirada tiene recursos cargados. Agregá /N a cada tirada (por ejemplo 8/3) al cargar la partida.")
            else:
                st.bar_chart(rec["promedio"])
                st.dataframe(rec)

            if pid is not None:
                with st.expander("Ver las tiradas de esta partida"):
                    t = core.cargar("tiradas", core.COLS_TIRADAS)
                    st.dataframe(t[t["partida_id"] == pid].drop(columns="partida_id"), hide_index=True)

            comp = core.stats_dados_por_partida()
            if comp is not None and len(comp) > 1:
                st.subheader("Comparación entre partidas")
                st.dataframe(comp)

    with tab_map:
        tab_mapa()


def pagina_datos():
    st.header("Datos crudos")
    for nombre, cols in [("partidas", core.COLS_PARTIDAS),
                         ("jugadores_partida", core.COLS_JUGADORES),
                         ("tiradas", core.COLS_TIRADAS),
                         ("tablero", core.COLS_TABLERO),
                         ("puertos", core.COLS_PUERTOS),
                         ("construcciones", core.COLS_CONSTR)]:
        st.subheader(nombre)
        st.dataframe(core.cargar(nombre, cols), hide_index=True)


def pagina_exportar():
    st.header("Exportar datos")
    archivos = core.listar_exportables()
    if not archivos:
        st.info("Todavía no hay partidas para exportar.")
        return

    st.write("Se genera **un CSV por partida** dentro de una carpeta `data`. Cada archivo es una sola tabla "
             "en formato largo: tiene la columna `seccion` (partida, jugadores, tiradas, tablero, puertos, construcciones) que "
             "indica a qué tabla pertenece cada fila.")
    st.dataframe(pd.DataFrame({
        "archivo": [n for _, n in archivos],
        "filas": [len(core.partida_a_df(pid)) for pid, _ in archivos],
    }), hide_index=True)

    c1, c2 = st.columns(2)
    if c1.button("Guardar en la carpeta data/", type="primary"):
        rutas = core.exportar_carpeta()
        st.success(f"{len(rutas)} archivo(s) guardados en: {core.EXPORT_DIR}")
    c2.download_button("Descargar ZIP con la carpeta data", data=core.exportar_zip(),
                       file_name="data.zip", mime="application/zip")

    with st.expander("Cómo leer un CSV exportado con pandas"):
        st.code(
            "import pandas as pd\n\n"
            "df = pd.read_csv('data/partida_001_2026-11-21.csv')\n"
            "jugadores = df[df['seccion'] == 'jugadores'].dropna(axis=1, how='all')\n\n"
            "# o, para recuperar cada tabla con sus columnas originales:\n"
            "import catan_core as core\n"
            "tablas = core.leer_partida_csv('data/partida_001_2026-11-21.csv')\n"
            "tablas['tiradas']", language="python")


{"Cargar partida": pagina_cargar, "Estadísticas": pagina_stats, "Datos crudos": pagina_datos,
 "Exportar": pagina_exportar}[pagina]()
