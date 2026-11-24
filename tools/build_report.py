"""Genera el informe de Power BI (PBIR) con el estándar gerencial de noviembre de 2026.

Estándar (reemplaza el diseño anterior de la Fase 6):
  1. El título de la página es la conclusión (unas 12 palabras), sin subtítulo-párrafo.
  2. Sin recuadros de texto: a lo sumo una línea "Acción: …".
  3. Anotaciones dentro del gráfico: franjas, marcadores y el dato clave en color, el resto en gris.
  4. KPIs con dirección, color y comparación ("▼ 0,67 pp vs hace 12 meses").
  5. El detalle técnico va en tooltips de página y en drill-through.
  6. Tablas de 7 filas como máximo; el resto en una página de detalle.
  7. Líneas rectas (no spline) en las series mensuales.
  8. Recorrido de 4 páginas visibles; las demás quedan ocultas.
  9. Notas: página oculta a la que se llega con el botón "ⓘ Sobre los datos".

Las cifras de los títulos salen de reports/analisis/ y data/curated/ (versionados), no se escriben a mano.
El modelo (TMDL) no se genera aquí: las medidas del tablero las agrega tools/medidas_tablero.py.

Uso:
    python tools/build_report.py
"""

import csv
import json
import shutil
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "powerbi" / "sbs_credit_risk.Report"
DEFINITION = REPORT / "definition"
THEME = REPORT / "StaticResources" / "RegisteredResources" / "SBS_Risk.json"

INK, MUTED, LIGHT = "#0b0b0b", "#52514e", "#8a8984"
PANEL, GRID = "#f3f2ef", "#e4e3df"
BLUE, ORANGE, GREY = "#2a78d6", "#eb6834", "#b9b8b3"
W, H = 1280, 720

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "setiembre", "octubre",
         "noviembre", "diciembre"]


# ---------------------------------------------------------------------------------------------
# Cifras (de los archivos versionados de la Fase 5)
# ---------------------------------------------------------------------------------------------

def rows(path: str) -> list[dict]:
    with (ROOT / path).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(value: float, decimals: int = 2) -> str:
    text = f"{value:,.{decimals}f}"
    return text.replace(",", " ").replace(".", ",").replace("-", "−")


def signed(value: float, decimals: int = 2) -> str:
    return ("+" if value > 0 else "") + num(value, decimals)


def month_name(iso: str) -> str:
    y, m = iso[:4], int(iso[5:7])
    return f"{MESES[m - 1]} de {y}"


SISTEMA = rows("reports/analisis/p1_sistema.csv")
ULTIMO = SISTEMA[-1]
CORTE = month_name(ULTIMO["fecha"])
MORA = float(ULTIMO["morosidad"])
# Último año anterior con una morosidad igual o menor que la de hoy (sin contar los meses de 2026).
ANIO_ULTIMO = ULTIMO["fecha"][:4]
ANIO_MENOR = max(r["fecha"][:4] for r in SISTEMA if r["fecha"][:4] != ANIO_ULTIMO and float(r["morosidad"]) <= MORA + 0.005)
OCULTA = rows("reports/analisis/p4_mora_oculta.csv")
AJUSTADA = float(OCULTA[-1]["morosidad_ajustada"])
PICO_BRECHA = max(OCULTA, key=lambda r: float(r["brecha_pp"] or 0))

DESC = rows("reports/analisis/p2_descomposicion.csv")
SUBIDA = sum(float(r["aporte_total_pp"]) for r in DESC if r["desde"] == "2021-12" and r["hasta"] == "2024-05")
BAJADA = sum(float(r["aporte_total_pp"]) for r in DESC if r["desde"] == "2024-10")
BAJAN = sum(1 for r in DESC if r["desde"] == "2024-10" and float(r["aporte_total_pp"]) < 0)


def bank_shares() -> tuple[float, float, float]:
    """Peso de los 4 mayores bancos, y peso y aporte a los atrasados de Scotiabank, en el último mes."""
    last = ULTIMO["fecha"]
    saldo, atras = {}, {}
    for r in rows("data/curated/fact_cartera.csv"):
        if r["fecha"] == last:
            saldo[r["entidad_id"]] = saldo.get(r["entidad_id"], 0) + float(r["directos"])
            atras[r["entidad_id"]] = atras.get(r["entidad_id"], 0) + float(r["atrasados"])
    total, total_atras = sum(saldo.values()), sum(atras.values())
    top4 = sum(sorted(saldo.values(), reverse=True)[:4]) / total
    return top4, saldo["SCOTIABANK"] / total, atras["SCOTIABANK"] / total_atras


TOP4, SCOTIA_PESO, SCOTIA_APORTE = bank_shares()
MACRO = {(r["variable"], r["rezago_meses"]): float(r["correlacion"]) for r in rows("reports/analisis/p5_macro.csv")}


# ---------------------------------------------------------------------------------------------
# Piezas PBIR
# ---------------------------------------------------------------------------------------------

def lit(value: str) -> dict:
    return {"expr": {"Literal": {"Value": value}}}


def text(value: str) -> dict:
    return lit("'" + value.replace("'", "''") + "'")


def color(hex_code: str) -> dict:
    return {"solid": {"color": lit(f"'{hex_code}'")}}


def mref(name: str) -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "_Medidas"}}, "Property": name}}


def color_measure(name: str) -> dict:
    """Color que sale de una medida (formato condicional "fx")."""
    return {"solid": {"color": {"expr": mref(name)}}}


def measure(name: str, display: str | None = None) -> dict:
    p = {"field": mref(name), "queryRef": f"_Medidas.{name}", "nativeQueryRef": name}
    if display:
        p["displayName"] = display
    return p


def cref(entity: str, prop: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def column(entity: str, prop: str, display: str | None = None, active: bool = True) -> dict:
    p = {"field": cref(entity, prop), "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    if active:
        p["active"] = True
    return p


def sort_by(projection: dict, direction: str = "Descending") -> dict:
    return {"sort": [{"field": projection["field"], "direction": direction}]}


ALL_POINTS = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}


def container(title: str | None = None, background: str | None = None, tooltip_page: str | None = None) -> dict:
    objects = {
        "background": [{"properties": {"show": lit("true" if background else "false"),
                                       **({"color": color(background), "transparency": lit("0D")} if background else {})}}],
        "border": [{"properties": {"show": lit("false")}}],
        "dropShadow": [{"properties": {"show": lit("false")}}],
        "subTitle": [{"properties": {"show": lit("false")}}],
        "title": [{"properties": {"show": lit("false")}}],
    }
    if title:
        objects["title"] = [{"properties": {
            "show": lit("true"), "text": text(title), "fontSize": lit("11D"), "fontColor": color(INK),
            "bold": lit("false"), "fontFamily": text("Segoe UI Semibold")}}]
    if tooltip_page:
        objects["visualTooltip"] = [{"properties": {
            "show": lit("true"), "type": text("Canvas"), "section": text(tooltip_page)}}]
    return objects


def visual(name: str, x: int, y: int, w: int, h: int, body: dict) -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.12.0/schema.json",
        "name": name, "position": {"x": x, "y": y, "z": 0, "height": h, "width": w, "tabOrder": 0}, "visual": body,
    }


def textbox(name, x, y, w, h, paragraphs) -> dict:
    """paragraphs: lista de párrafos; cada uno, lista de (texto, tamaño, color, negrita)."""
    paras = []
    for runs in paragraphs:
        paras.append({"textRuns": [{"value": content, "textStyle": {
            "fontFamily": "Segoe UI Semibold" if bold else "Segoe UI", "fontSize": f"{size}pt", "color": hex_code}}
            for content, size, hex_code, bold in runs]})
    return visual(name, x, y, w, h, {
        "visualType": "textbox",
        "objects": {"general": [{"properties": {"paragraphs": paras}}]},
        "visualContainerObjects": container(),
    })


def page_title(conclusion: str, size: int = 20) -> dict:
    return textbox("titulo", 24, 14, 1040, 46, [[(conclusion, size, INK, True)]])


def action(sentence: str) -> dict:
    return textbox("accion", 24, 650, 1232, 26, [[("Acción: ", 11, INK, True), (sentence, 11, INK, False)]])


def footer() -> dict:
    return textbox("fuente", 24, 690, 900, 20, [[(
        f"Fuente: SBS (boletín de Banca Múltiple) y BCRP · Corte: {CORTE} · Elaboración propia", 8, LIGHT, False)]])


def button(name, x, y, w, h, label, target: str | None = None, back: bool = False) -> dict:
    link = {"show": lit("true"), "type": text("Back" if back else "PageNavigation")}
    if target:
        link["navigationSection"] = text(target)
    return visual(name, x, y, w, h, {
        "visualType": "actionButton",
        "objects": {
            "icon": [{"properties": {"shapeType": text("blank")}, "selector": {"id": "default"}}],
            "text": [{"properties": {"show": lit("true")}},
                     {"properties": {"text": text(label), "fontColor": color(MUTED), "fontSize": lit("10D"),
                                     "fontFamily": text("Segoe UI Semibold")}, "selector": {"id": "default"}}],
            "fill": [{"properties": {"show": lit("true")}},
                     {"properties": {"fillColor": color(PANEL), "transparency": lit("0D")}, "selector": {"id": "default"}},
                     {"properties": {"fillColor": color(GRID), "transparency": lit("0D")}, "selector": {"id": "hover"}}],
            "outline": [{"properties": {"show": lit("false")}}],
        },
        "visualContainerObjects": {**container(), "visualLink": [{"properties": link}]},
    })


def info_button() -> dict:
    return button("boton_notas", 1088, 18, 168, 34, "ⓘ  Sobre los datos", target="p6_notas")


def kpi(name, x, w, value_measure, label, comparison_measure=None, comparison_color=None, y=64) -> list[dict]:
    """Tarjeta con el valor y, debajo, la comparación con flecha y color."""
    value = visual(f"{name}_valor", x, y, w, 92, {
        "visualType": "card",
        "query": {"queryState": {"Values": {"projections": [measure(value_measure)]}}},
        "objects": {
            "labels": [{"properties": {"fontSize": lit("24D"), "color": color(INK),
                                       "fontFamily": text("Segoe UI Semibold"), "labelDisplayUnits": lit("1D")}}],
            "categoryLabels": [{"properties": {"show": lit("false")}}],
        },
        "visualContainerObjects": {**container(background=PANEL), "title": [{"properties": {
            "show": lit("true"), "text": text(label), "fontSize": lit("10D"), "fontColor": color(MUTED),
            "bold": lit("false"), "fontFamily": text("Segoe UI")}}]},
    })
    out = [value]
    if comparison_measure:
        out.append(visual(f"{name}_comparacion", x, y + 88, w, 44, {
            "visualType": "card",
            "query": {"queryState": {"Values": {"projections": [measure(comparison_measure)]}}},
            "objects": {
                "labels": [{"properties": {"fontSize": lit("11D"),
                                           "color": color_measure(comparison_color) if comparison_color else color(MUTED),
                                           "fontFamily": text("Segoe UI Semibold")}}],
                "categoryLabels": [{"properties": {"show": lit("false")}}],
            },
            "visualContainerObjects": container(background=PANEL),
        }))
    return out


def axes(value_start=None, value_end=None, value_show=True, secondary=False, legend=True, log_x=False) -> dict:
    value_axis = {"showAxisTitle": lit("false"), "gridlineColor": color(GRID), "labelColor": color(MUTED),
                  "fontSize": lit("9D"), "show": lit("true" if value_show else "false")}
    if value_start is not None:
        value_axis["start"] = lit(f"{value_start}D")
        value_axis["end"] = lit(f"{value_end}D")
    if secondary:
        # Las líneas van al eje secundario: se fija con el mismo rango que el primario y se oculta.
        value_axis.update({"secShow": lit("false"), "secStart": lit(f"{value_start}D"), "secEnd": lit(f"{value_end}D")})
    category_axis = {"showAxisTitle": lit("false"), "gridlineShow": lit("false"), "labelColor": color(MUTED),
                     "fontSize": lit("9D")}
    if log_x:
        # Escala logarítmica: necesita un mínimo mayor que cero (0,1 % de la cartera).
        category_axis.update({"axisScale": text("log"), "start": lit("0.001D"), "end": lit("0.5D")})
    return {
        "categoryAxis": [{"properties": category_axis}],
        "valueAxis": [{"properties": value_axis}],
        "legend": [{"properties": {"show": lit("true" if legend else "false"), "position": text("Top"),
                                   "fontSize": lit("9D"), "labelColor": color(MUTED)}}],
    }


def series_colors(colors: dict[str, str]) -> list[dict]:
    return [{"properties": {"fill": color(c)}, "selector": {"metadata": f"_Medidas.{m}"}} for m, c in colors.items()]


def line_widths(widths: dict[str, int]) -> list[dict]:
    out = [{"properties": {"showMarker": lit("false"), "lineChartType": text("linear")}}]
    out += [{"properties": {"strokeWidth": lit(f"{w}L")}, "selector": {"metadata": f"_Medidas.{m}"}}
            for m, w in widths.items()]
    return out


def banded_chart(name, x, y, w, h, chart_title, bands: dict[str, tuple[str, str]], lines: dict[str, tuple[str, str, int]],
                 tooltip_page: str) -> dict:
    """Líneas mensuales sobre franjas sombreadas (columnas apiladas de altura fija = 7 %).

    bands: medida -> (nombre en la leyenda, color); lines: medida -> (nombre, color, grosor).
    """
    return visual(name, x, y, w, h, {
        "visualType": "lineStackedColumnComboChart",
        "query": {"queryState": {
            "Category": {"projections": [column("dim_fecha", "fecha", "Mes")]},
            "Y": {"projections": [measure(m, label) for m, (label, _) in bands.items()]},
            "Y2": {"projections": [measure(m, label) for m, (label, _, _) in lines.items()]},
        }},
        "objects": {
            **axes(0.0, 0.07, secondary=True),
            "categoryAxis": [{"properties": {"showAxisTitle": lit("false"), "gridlineShow": lit("false"),
                                             "labelColor": color(MUTED), "fontSize": lit("9D"),
                                             "innerPadding": lit("0D")}}],
            "dataPoint": series_colors({m: c for m, (_, c) in bands.items()} | {m: c for m, (_, c, _) in lines.items()}),
            "lineStyles": line_widths({m: wd for m, (_, _, wd) in lines.items()}),
        },
        "visualContainerObjects": container(chart_title, tooltip_page=tooltip_page),
    })


def bars(name, x, y, w, h, chart_title, measure_name, color_name, sort_direction, tooltip_page) -> dict:
    value = measure(measure_name, "Aporte (pp)")
    return visual(name, x, y, w, h, {
        "visualType": "clusteredBarChart",
        "query": {"queryState": {
            "Category": {"projections": [column("dim_tipo_credito", "tipo_credito_nombre", "Tipo de crédito")]},
            "Y": {"projections": [value]},
        }, "sortDefinition": sort_by(value, sort_direction)},
        "objects": {
            **axes(value_show=False, legend=False),
            "dataPoint": [{"properties": {"fill": color_measure(color_name)}, "selector": ALL_POINTS}],
            "labels": [{"properties": {"show": lit("true"), "fontSize": lit("10D"), "color": color(INK)}}],
        },
        "visualContainerObjects": container(chart_title, tooltip_page=tooltip_page),
    })


def tooltip_card(name, measures: list[tuple[str, str]], h=200) -> dict:
    return visual(name, 8, 8, 304, h, {
        "visualType": "multiRowCard",
        "query": {"queryState": {"Values": {"projections": [measure(m, label) for m, label in measures]}}},
        "objects": {
            "dataLabels": [{"properties": {"fontSize": lit("11D"), "color": color(INK)}}],
            "categoryLabels": [{"properties": {"fontSize": lit("9D"), "color": color(MUTED)}}],
            "cardTitle": [{"properties": {"show": lit("false")}}],
            "card": [{"properties": {"barShow": lit("false"), "outlineStyle": text("None")}}],
        },
        "visualContainerObjects": container(),
    })


def slicer(name, x, y, w, h, entity, prop, header, order_prop, direction, single) -> dict:
    return visual(name, x, y, w, h, {
        "visualType": "slicer",
        "query": {"queryState": {"Values": {"projections": [column(entity, prop)]}},
                  "sortDefinition": sort_by(column(entity, order_prop, active=False), direction)},
        "objects": {
            "data": [{"properties": {"mode": text("Dropdown")}}],
            "selection": [{"properties": {"strictSingleSelect": lit("false"), "singleSelect": lit("true" if single else "false")}}],
            "header": [{"properties": {"show": lit("true"), "text": text(header)}}],
        },
        "visualContainerObjects": container(),
    })


def table(name, x, y, w, h, table_title, projections, sort=None, widths=None, font_colors=None) -> dict:
    query = {"queryState": {"Values": {"projections": projections}}}
    if sort:
        query["sortDefinition"] = sort
    objects = {
        "columnHeaders": [{"properties": {"fontSize": lit("10D"), "fontColor": color(MUTED), "wordWrap": lit("true")}}],
        "values": [{"properties": {"fontSize": lit("10D"), "wordWrap": lit("false")}}],
        "total": [{"properties": {"totals": lit("true"), "fontSize": lit("10D")}}],
    }
    for field, measure_name in (font_colors or {}).items():
        objects["values"].append({"properties": {"fontColor": color_measure(measure_name)},
                                  "selector": {**ALL_POINTS, "metadata": field}})
    if widths:
        assert len(widths) == len(projections) and sum(widths) <= w - 24, name
        objects["columnWidth"] = [{"properties": {"value": lit(f"{width}D")}, "selector": {"metadata": p["queryRef"]}}
                                  for p, width in zip(projections, widths)]
    return visual(name, x, y, w, h, {
        "visualType": "tableEx", "query": query, "objects": objects,
        "visualContainerObjects": container(table_title),
    })


# ---------------------------------------------------------------------------------------------
# Páginas visibles (el recorrido de la presentación)
# ---------------------------------------------------------------------------------------------

P1_BANDS = {
    "Etapa · deterioro lento 2015–2019": ("2015–2019: deterioro lento", "#ebeae5"),
    "Etapa · pandemia 2020–2021": ("2020–2021: pandemia y reprogramaciones", "#dde6f3"),
    "Etapa · deterioro 2022–may 2024": ("2022–may 2024: deterioro por consumo", "#f9dfd4"),
    "Etapa · recuperación desde jun 2024": ("Desde jun 2024: recuperación", "#d8eedf"),
}

p1 = {"name": "p1_sistema", "displayName": "1. Sistema", "visuals": [
    page_title(f"La morosidad bajó a {num(MORA)} %, su nivel más bajo desde {ANIO_MENOR}"),
    info_button(),
    *kpi("kpi_mora", 24, 296, "Morosidad", "Morosidad", "KPI morosidad · comparación", "Color · var. morosidad"),
    *kpi("kpi_car", 336, 296, "CAR", "Cartera de alto riesgo (CAR)", "KPI CAR · comparación", "Color · var. CAR"),
    *kpi("kpi_saldo", 648, 296, "Créditos directos (S/ miles de millones)", "Créditos directos (S/ miles de millones)",
         "KPI créditos · comparación"),
    *kpi("kpi_ajustada", 960, 296, "Morosidad ajustada", "Morosidad con castigos (página 4)",
         "KPI morosidad ajustada · comparación", "Color · var. morosidad ajustada"),
    banded_chart("linea_etapas", 24, 212, 1232, 432, "Morosidad y cartera de alto riesgo (CAR), mensual", P1_BANDS, {
        "Morosidad": ("Morosidad", BLUE, 3),
        "CAR": ("Cartera de alto riesgo", LIGHT, 2),
    }, tooltip_page="tt_mes"),
    action("la recuperación es real, pero la CAR sigue sobre 4 %; no es momento de relajar la admisión de créditos."),
    footer(),
]}

p2 = {"name": "p2_tipos", "displayName": "2. Tipos de crédito", "visuals": [
    page_title(f"Consumo explicó el deterioro; la recuperación alcanzó a {BAJAN} de 7 tipos"),
    info_button(),
    banded_chart("linea_consumo", 24, 64, 1232, 300, "Morosidad de consumo frente a los demás tipos de crédito", {
        "Tramo · subida dic 2021–may 2024": ("Subida dic 2021–may 2024", "#f9dfd4"),
        "Marcador · reclasificación oct 2024": ("Oct 2024: la SBS reclasifica los créditos empresariales", "#52514e"),
        "Tramo · bajada nov 2024–hoy": ("Bajada desde nov 2024", "#d8eedf"),
    }, {
        "Morosidad de consumo": ("Consumo", ORANGE, 3),
        "Morosidad de los demás tipos": ("Demás tipos", LIGHT, 2),
    }, tooltip_page="tt_mes"),
    bars("barras_subida", 24, 380, 604, 262, f"Aporte a la subida, dic 2021 → may 2024: {signed(SUBIDA)} pp",
         "Aporte a la subida dic 2021–may 2024 (pp)", "Color · aporte a la subida", "Descending", "tt_tipo"),
    bars("barras_bajada", 652, 380, 604, 262, f"Aporte a la bajada, oct 2024 → {CORTE.replace(' de ', ' ')}: {signed(BAJADA)} pp",
         "Aporte a la bajada oct 2024–último mes (pp)", "Color · aporte a la bajada", "Ascending", "tt_tipo"),
    action("vigilar consumo como alerta temprana; el salto de oct 2024 en empresas es un cambio de norma, no de riesgo."),
    footer(),
]}

BANCO = column("dim_entidad", "banco_grupo", "Banco", active=False)
PESO = measure("Participación en el sistema", "Peso en la cartera")
p3 = {"name": "p3_bancos", "displayName": "3. Bancos", "visuals": [
    page_title(f"Cuatro bancos tienen el {num(TOP4 * 100, 0)} % de la cartera; "
               "Scotiabank aporta más mora de la que pesa", size=18),
    info_button(),
    slicer("segmentador_0", 24, 62, 220, 56, "dim_fecha", "periodo_etiqueta", "Mes (vacío = último)", "fecha", "Descending", True),
    slicer("segmentador_1", 256, 62, 220, 56, "dim_tipo_credito", "tipo_credito_nombre", "Tipo de crédito", "orden", "Ascending", False),
    visual("dispersion", 24, 128, 704, 514, {
        "visualType": "scatterChart",
        "query": {"queryState": {
            "Category": {"projections": [column("dim_entidad", "entidad")]},
            "X": {"projections": [measure("Participación en el sistema", "Peso en la cartera")]},
            "Y": {"projections": [measure("Morosidad")]},
            "Size": {"projections": [measure("Créditos directos")]},
        }},
        "objects": {
            **axes(legend=False),
            "categoryLabels": [{"properties": {"show": lit("true"), "fontSize": lit("8D"), "color": color(MUTED)}}],
            "dataPoint": [{"properties": {"fill": color_measure("Color · banco")}, "selector": ALL_POINTS}],
            "y1AxisReferenceLine": [{"properties": {
                "show": lit("true"), "value": {"expr": mref("Morosidad del sistema")}, "lineColor": color(MUTED),
                "transparency": lit("30D"), "style": text("dashed"), "position": text("front"), "width": lit("2D"),
                "dataLabelShow": lit("true"), "dataLabelColor": color(MUTED), "dataLabelHorizontalPosition": text("right"),
                "dataLabelVerticalPosition": text("above"), "dataLabelDecimalPoints": lit("2D"),
                "displayName": text("Sistema")}, "selector": {"id": "1"}}],
        },
        "visualContainerObjects": container("Bancos con 1 % o más de la cartera: peso frente a morosidad (tamaño = saldo)"),
    }) | {"filterConfig": {"filters": [{
        # Los bancos chicos se enciman en la esquina; quedan en la tabla ("Otros") y en el detalle.
        "name": "dispersion_peso_minimo", "field": mref("Participación en el sistema"), "type": "Advanced",
        "filter": {"Version": 2, "From": [{"Name": "m", "Entity": "_Medidas", "Type": 0}],
                   "Where": [{"Condition": {"Comparison": {
                       "ComparisonKind": 2,  # mayor o igual
                       "Left": {"Measure": {"Expression": {"SourceRef": {"Source": "m"}}, "Property": "Participación en el sistema"}},
                       "Right": {"Literal": {"Value": "0.01D"}}}}}]},
        "howCreated": "User"}]}},
    table("tabla_bancos", 752, 128, 504, 372, "Seis mayores bancos y el resto (clic derecho → Obtener detalles)", [
        BANCO, PESO, measure("Aporte a los atrasados del sistema", "Aporte a la mora"), measure("Morosidad"),
        measure("Brecha vs. sistema (pp)", "Brecha (pp)")],
        sort=sort_by(BANCO, "Ascending"), widths=[120, 84, 84, 80, 76],
        font_colors={"_Medidas.Aporte a los atrasados del sistema": "Color · aporte frente a peso"}),
    action("el riesgo sistémico está en los grandes: revisar la cartera de medianas empresas de Scotiabank."),
    footer(),
]}

p4 = {"name": "p4_mora_oculta", "displayName": "4. Mora oculta", "visuals": [
    page_title(f"Con castigos, la morosidad real es {num(AJUSTADA)} %, no {num(MORA)} %"),
    info_button(),
    *kpi("kpi_publicada", 24, 400, "Morosidad", "Morosidad publicada", "KPI morosidad · comparación", "Color · var. morosidad"),
    *kpi("kpi_real", 440, 400, "Morosidad ajustada", "Morosidad con castigos de 12 meses",
         "KPI morosidad ajustada · comparación", "Color · var. morosidad ajustada"),
    *kpi("kpi_castigos", 856, 400, "Castigos 12 meses (S/ miles de millones)", "Castigos de 12 meses (S/ miles de millones)",
         "KPI castigos · comparación"),
    visual("area_brecha", 24, 212, 1232, 432, {
        "visualType": "stackedAreaChart",
        "query": {"queryState": {
            "Category": {"projections": [column("dim_fecha", "fecha", "Mes")]},
            "Y": {"projections": [measure("Morosidad", "Morosidad publicada"),
                                  measure("Mora oculta por castigos", "Mora que los castigos sacan del indicador")]},
        }},
        "objects": {
            **axes(0.0, 0.08),
            "dataPoint": series_colors({"Morosidad": BLUE, "Mora oculta por castigos": ORANGE}),
            "lineStyles": line_widths({"Morosidad": 2, "Mora oculta por castigos": 2}),
        },
        "visualContainerObjects": container("Morosidad publicada + mora sacada por castigos de 12 meses = morosidad real",
                                            tooltip_page="tt_castigos"),
    }),
    textbox("anotacion_pico", 880, 300, 250, 22, [
        [(f"{month_name(PICO_BRECHA['fecha']).capitalize().replace(' de ', ' ')}: ", 9, INK, True),
         (f"{num(float(PICO_BRECHA['brecha_pp']))} pp fuera del indicador", 9, INK, False)]]),
    action("reportar siempre las dos cifras; la morosidad publicada sola subestima el deterioro en los años malos."),
    footer(),
]}


# ---------------------------------------------------------------------------------------------
# Páginas ocultas: contexto macro, notas, detalle de bancos y tooltips
# ---------------------------------------------------------------------------------------------

def lines(name, x, y, w, h, chart_title, values: dict[str, tuple[str, str]], tooltip_page=None) -> dict:
    return visual(name, x, y, w, h, {
        "visualType": "lineChart",
        "query": {"queryState": {
            "Category": {"projections": [column("dim_fecha", "fecha", "Mes")]},
            "Y": {"projections": [measure(m, label) for m, (label, _) in values.items()]},
        }},
        "objects": {
            **axes(legend=len(values) > 1),
            "dataPoint": series_colors({m: c for m, (_, c) in values.items()}),
            "lineStyles": line_widths({m: 2 for m in values}),
        },
        "visualContainerObjects": container(chart_title, tooltip_page=tooltip_page),
    })


p5 = {"name": "p5_macro", "displayName": "Contexto macro", "hidden": True, "visuals": [
    page_title("La morosidad sigue a la tasa y a la inflación con 12 a 18 meses de rezago"),
    button("boton_volver", 1088, 18, 168, 34, "← Volver", back=True),
    lines("linea_var_mora", 24, 72, 1232, 290, "Variación de la morosidad frente a 12 meses antes (pp)",
          {"Var. morosidad 12 meses (pp)": ("Var. morosidad 12 meses (pp)", BLUE)}, tooltip_page="tt_macro"),
    lines("linea_macro", 24, 378, 1232, 264, "Tasa de referencia del BCRP e inflación de 12 meses",
          {"Tasa de referencia": ("Tasa de referencia", INK), "Inflación 12 meses": ("Inflación 12 meses", ORANGE)},
          tooltip_page="tt_macro"),
    footer(),
]}

NOTAS = [
    [("Fuente", 12, INK, True)],
    [("Boletín estadístico de Banca Múltiple de la SBS (B-2334, B-2369, B-230803, B-220512) y series del BCRP "
      "(tasa de referencia, inflación de Lima Metropolitana y PBI). Datos abiertos, enero de 2015 a ", 11, INK, False),
     (CORTE + ".", 11, INK, True)],
    [("", 8, INK, False)],
    [("Tres advertencias", 12, INK, True)],
    [("1. Castigos. ", 11, INK, True),
     ("Castigar un crédito lo saca del balance y de la morosidad. La morosidad ajustada suma los castigos de los últimos "
      "12 meses y empieza en diciembre de 2016, porque antes la SBS publicaba los castigos por trimestre.", 11, INK, False)],
    [("2. Rupturas de serie. ", 11, INK, True),
     ("Desde octubre de 2024 la SBS clasifica los créditos empresariales con otros criterios (Res. SBS 2368-2023): "
      "medianas y pequeñas empresas no son comparables antes y después. En 2025–2026 entraron Compartamos, "
      "Santander Consumer y Efectiva como bancos; su efecto en la morosidad del sistema es de +0,04 pp.", 11, INK, False)],
    [("3. Correlación no es causalidad. ", 11, INK, True),
     ("La relación con la tasa de referencia y la inflación sale de un solo ciclo de tasas y excluye la pandemia; "
      "sirve como alerta temprana, no como pronóstico.", 11, INK, False)],
    [("", 8, INK, False)],
    [("Las definiciones y las 3 058 validaciones contra las cifras oficiales están en el README del repositorio: "
      "github.com/MartinZapanaBerrospi/sbs-credit-risk-analytics", 10, MUTED, False)],
]

p6 = {"name": "p6_notas", "displayName": "Sobre los datos", "hidden": True, "visuals": [
    page_title("Sobre los datos"),
    button("boton_volver", 1088, 18, 168, 34, "← Volver", back=True),
    textbox("notas", 24, 80, 900, 330, NOTAS),
    button("boton_macro", 24, 420, 260, 34, "Contexto macroeconómico →", target="p5_macro"),
    footer(),
]}

DT_FIELD = cref("dim_entidad", "banco_grupo")
DT_BANCO = column("dim_entidad", "entidad", "Banco", active=False)
dt = {"name": "dt_bancos", "displayName": "Detalle de bancos", "hidden": True, "drillthrough": DT_FIELD, "visuals": [
    page_title("Detalle por banco"),
    button("boton_volver", 1088, 18, 168, 34, "← Volver", back=True),
    table("tabla_detalle", 24, 72, 1232, 570, "Bancos del grupo elegido, en el mes y tipo de crédito de la página 3", [
        DT_BANCO, measure("Participación en el sistema", "Peso en la cartera"), measure("Morosidad"),
        measure("Brecha vs. sistema (pp)", "Brecha (pp)"), measure("Aporte a los atrasados del sistema", "Aporte a la mora"),
        measure("Mora > 90 días"), measure("CAR"), measure("Créditos directos (S/ miles de millones)", "Saldo (S/ miles de millones)")],
        sort=sort_by(measure("Participación en el sistema")), widths=[220, 130, 120, 120, 130, 130, 120, 180],
        font_colors={"_Medidas.Aporte a los atrasados del sistema": "Color · aporte frente a peso"}),
    footer(),
]}

TT = {"width": 320, "height": 240}
tt_mes = {"name": "tt_mes", "displayName": "Tooltip · mes", "tooltip": True, **TT, "visuals": [
    tooltip_card("tarjeta", [("Mes", "Mes"), ("Morosidad", "Morosidad"), ("Var. morosidad 12 meses (pp)", "Var. 12 meses (pp)"),
                             ("CAR", "Cartera de alto riesgo"), ("Morosidad de consumo", "Morosidad de consumo"),
                             ("Hito del mes", "Hito")], h=224)]}
tt_tipo = {"name": "tt_tipo", "displayName": "Tooltip · tipo", "tooltip": True, **TT, "visuals": [
    tooltip_card("tarjeta", [("Créditos directos (S/ miles de millones)", "Saldo (S/ miles de millones)"),
                             ("Participación en la cartera del tipo", "Peso en la cartera"),
                             ("Morosidad", f"Morosidad a {CORTE}"), ("Var. morosidad 12 meses (pp)", "Var. 12 meses (pp)"),
                             ("Deudores del sistema", "Deudores"), ("Crédito promedio por deudor (S/)", "Crédito promedio (S/)")],
                 h=224)]}
tt_castigos = {"name": "tt_castigos", "displayName": "Tooltip · castigos", "tooltip": True, **TT, "visuals": [
    tooltip_card("tarjeta", [("Mes", "Mes"), ("Morosidad", "Morosidad publicada"), ("Morosidad ajustada", "Morosidad con castigos"),
                             ("Brecha de mora oculta (pp)", "Brecha (pp)"), ("Castigos del mes (S/ millones)", "Castigos del mes (S/ millones)"),
                             ("Castigos 12 meses (S/ miles de millones)", "Castigos 12 meses (S/ miles de millones)")], h=224)]}


def corr(variable: str, lag: str) -> str:
    return num(MACRO[(variable, lag)])


tt_macro = {"name": "tt_macro", "displayName": "Tooltip · correlaciones", "tooltip": True, "width": 360, "height": 240,
            "visuals": [textbox("correlaciones", 12, 10, 336, 220, [
                [("Correlación con la variación de 12 meses de la morosidad", 10, INK, True)],
                [("Tasa de referencia, 12 meses antes: ", 10, INK, False), (corr("tasa_referencia", "12"), 10, INK, True)],
                [("Inflación, 18 meses antes: ", 10, INK, False), (corr("inflacion_12m", "18"), 10, INK, True)],
                [("Crecimiento del PBI: entre ", 10, INK, False),
                 (f"{num(min(v for (k, _), v in MACRO.items() if k == 'pbi_var_12m'))} y "
                  f"{num(max(v for (k, _), v in MACRO.items() if k == 'pbi_var_12m'))}", 10, INK, True)],
                [("Sin abr 2020–dic 2021 (pandemia). Un solo ciclo de tasas: es una alerta temprana, no un pronóstico.",
                  9, MUTED, False)],
            ])]}

PAGES = [p1, p2, p3, p4, p5, p6, dt, tt_mes, tt_tipo, tt_castigos, tt_macro]


# ---------------------------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------------------------

def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def page_json(page: dict) -> dict:
    out = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json",
        "name": page["name"], "displayName": page["displayName"],
        "displayOption": "FitToPage", "height": page.get("height", H), "width": page.get("width", W),
    }
    if page.get("tooltip"):
        out["pageBinding"] = {"name": f"{page['name']}_binding", "type": "Tooltip"}
        out["type"] = "Tooltip"
        out["visibility"] = "HiddenInViewMode"
    if page.get("drillthrough"):
        field = page["drillthrough"]
        out["filterConfig"] = {"filters": [{"name": f"{page['name']}_filtro", "field": field, "type": "Categorical",
                                            "howCreated": "Drillthrough"}]}
        out["pageBinding"] = {"name": f"{page['name']}_binding", "type": "Drillthrough", "parameters": [
            {"name": f"{page['name']}_parametro", "boundFilter": f"{page['name']}_filtro", "fieldExpr": field}]}
        out["type"] = "Drillthrough"
        out["visibility"] = "HiddenInViewMode"
    if page.get("hidden"):
        out["visibility"] = "HiddenInViewMode"
    return out


def patch_theme() -> None:
    """Líneas rectas en todo el informe: el tema base de Fluent 2 trae curvas suavizadas (spline)."""
    theme = json.loads(THEME.read_text(encoding="utf-8"))
    for kind in ["lineChart", "areaChart", "stackedAreaChart", "lineStackedColumnComboChart", "lineClusteredColumnComboChart"]:
        theme["visualStyles"].setdefault(kind, {}).setdefault("*", {})["lineStyles"] = [{"lineChartType": "linear"}]
    write_json(THEME, theme)


def main() -> None:
    pages_dir = DEFINITION / "pages"
    if pages_dir.exists():
        shutil.rmtree(pages_dir)
    patch_theme()
    for page in PAGES:
        write_json(pages_dir / page["name"] / "page.json", page_json(page))
        names = [v["name"] for v in page["visuals"]]
        assert len(names) == len(set(names)), page["name"]
        for z, v in enumerate(page["visuals"]):
            v["position"]["z"] = (z + 1) * 1000
            v["position"]["tabOrder"] = (z + 1) * 1000
            p = v["position"]
            assert p["x"] >= 0 and p["y"] >= 0 and p["x"] + p["width"] <= page.get("width", W) \
                and p["y"] + p["height"] <= page.get("height", H), (page["name"], v["name"])
            write_json(pages_dir / page["name"] / "visuals" / v["name"] / "visual.json", v)
    write_json(pages_dir / "pages.json", {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
        "pageOrder": [p["name"] for p in PAGES],
        "activePageName": PAGES[0]["name"],
    })
    visible = [p["displayName"] for p in PAGES if not (p.get("hidden") or p.get("tooltip") or p.get("drillthrough"))]
    print(f"Informe: {len(PAGES)} páginas ({len(visible)} visibles: {', '.join(visible)}), "
          f"{sum(len(p['visuals']) for p in PAGES)} visuales")
    print(f"Títulos: menor desde {ANIO_MENOR}; top 4 = {TOP4:.1%}; Scotiabank peso {SCOTIA_PESO:.1%}, aporte {SCOTIA_APORTE:.1%}; "
          f"subida {SUBIDA:+.2f} pp, bajada {BAJADA:+.2f} pp ({BAJAN} tipos bajan)")


if __name__ == "__main__":
    main()
