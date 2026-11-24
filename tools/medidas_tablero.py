"""Agrega al modelo las medidas y columnas que usa el tablero gerencial (rediseño de noviembre de 2026).

El modelo TMDL de este repo se editó a mano y Power BI Desktop lo reescribe al guardar, así que no hay un
generador completo del modelo: este script solo inserta (o reemplaza) el bloque "7. Tablero" de
_Medidas.tmdl y las columnas calculadas de dim_entidad. Es idempotente.

Uso:
    python tools/medidas_tablero.py
"""

import re
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLES = ROOT / "powerbi" / "sbs_credit_risk.SemanticModel" / "definition" / "tables"
NS = uuid.UUID("5d3c1f0e-7b2a-4c8e-9a61-2f4b8d7e6c10")
GOOD, BAD, ORANGE, GREY, INK = "#1a7f4b", "#c0392b", "#eb6834", "#b9b8b3", "#0b0b0b"



def tag(name: str) -> str:
    return str(uuid.uuid5(NS, name))


def kpi_text(var: str, unit: str, fmt: str) -> str:
    """'▼ 0,67 pp vs hace 12 meses': flecha, valor absoluto con formato peruano y comparación."""
    return f"""
			VAR v = [{var}]
			RETURN
			    IF (
			        NOT ISBLANK ( v ),
			        IF ( v < 0, "▼ ", IF ( v > 0, "▲ ", "= " ) ) & SUBSTITUTE ( FORMAT ( ABS ( v ){fmt}, "en-US" ), ".", "," ) & "{unit} vs hace 12 meses"
			    )"""


def var_12m(base: str, kind: str) -> str:
    """kind 'pp': diferencia en puntos porcentuales; 'pct': variación relativa."""
    body = f"( [{base}] - antes ) * 100" if kind == "pp" else f"DIVIDE ( [{base}], antes ) - 1"
    return f"""
			VAR f = MAX ( dim_fecha[fecha] )
			VAR antes = CALCULATE ( [{base}], REMOVEFILTERS ( dim_fecha ), dim_fecha[fecha] = EOMONTH ( f, -12 ) )
			RETURN
			    IF ( NOT ISBLANK ( antes ) && NOT ISBLANK ( [{base}] ), {body} )"""


def band(start: str, end: str) -> str:
    """Franja sombreada: devuelve la altura del eje (7 %) en los meses del tramo y BLANK fuera de él."""
    return f"""
			VAR f = MAX ( dim_fecha[fecha] )
			RETURN
			    IF ( f >= {start} && f <= {end}, 0.07 )"""


def contribution(d0: str, d1: str) -> str:
    """Aporte de cada tipo al cambio de la morosidad del sistema: atrasados del tipo / cartera total, entre dos meses.
    La suma de los tipos da el cambio de la morosidad del sistema (docs/05_analisis.md, P2)."""
    return f"""
			VAR d0 = {d0}
			VAR d1 = {d1}
			VAR a0 = CALCULATE ( [Atrasados sobre la cartera total], REMOVEFILTERS ( dim_fecha ), dim_fecha[fecha] = d0 )
			VAR a1 = CALCULATE ( [Atrasados sobre la cartera total], REMOVEFILTERS ( dim_fecha ), dim_fecha[fecha] = d1 )
			RETURN
			    IF ( NOT ISBLANK ( a0 ) || NOT ISBLANK ( a1 ), ( a1 - a0 ) * 100 )"""


LAST = "CALCULATE ( MAX ( fact_cartera[fecha] ), REMOVEFILTERS () )"

# (nombre, expresión, formato, descripción)
MEASURES = [
    # KPIs con dirección, color y comparación
    ("Var. CAR 12 meses (pp)", var_12m("CAR", "pp"), "+0.00;-0.00;0.00", "Cambio de la CAR frente al mismo mes del año anterior."),
    ("Var. créditos directos 12 meses", var_12m("Créditos directos", "pct"), "+0.0%;-0.0%;0.0%", "Variación del saldo frente al mismo mes del año anterior."),
    ("Var. morosidad ajustada 12 meses (pp)", var_12m("Morosidad ajustada", "pp"), "+0.00;-0.00;0.00", None),
    ("Var. castigos 12 meses", var_12m("Castigos 12 meses", "pct"), "+0.0%;-0.0%;0.0%", None),
    ("KPI morosidad · comparación", kpi_text("Var. morosidad 12 meses (pp)", " pp", ', "0.00"'), None, None),
    ("KPI CAR · comparación", kpi_text("Var. CAR 12 meses (pp)", " pp", ', "0.00"'), None, None),
    ("KPI créditos · comparación", kpi_text("Var. créditos directos 12 meses", " %", ' * 100, "0.0"'), None, None),
    ("KPI morosidad ajustada · comparación", kpi_text("Var. morosidad ajustada 12 meses (pp)", " pp", ', "0.00"'), None, None),
    ("KPI castigos · comparación", kpi_text("Var. castigos 12 meses", " %", ' * 100, "0.0"'), None, None),
    ("Color · var. morosidad", f'IF ( [Var. morosidad 12 meses (pp)] > 0, "{BAD}", "{GOOD}" )', None, "Verde si baja (mejora), rojo si sube."),
    ("Color · var. CAR", f'IF ( [Var. CAR 12 meses (pp)] > 0, "{BAD}", "{GOOD}" )', None, None),
    ("Color · var. morosidad ajustada", f'IF ( [Var. morosidad ajustada 12 meses (pp)] > 0, "{BAD}", "{GOOD}" )', None, None),
    # P1: franjas de las cuatro etapas
    ("Etapa · deterioro lento 2015–2019", band("DATE ( 2015, 1, 1 )", "DATE ( 2019, 12, 31 )"), "0%", "Franja del gráfico de la página 1."),
    ("Etapa · pandemia 2020–2021", band("DATE ( 2020, 1, 1 )", "DATE ( 2021, 12, 31 )"), "0%", None),
    ("Etapa · deterioro 2022–may 2024", band("DATE ( 2022, 1, 1 )", "DATE ( 2024, 5, 31 )"), "0%", None),
    ("Etapa · recuperación desde jun 2024", band("DATE ( 2024, 6, 1 )", "DATE ( 2099, 12, 31 )"), "0%", None),
    # P2: consumo frente al sistema, franjas, marcador y aportes
    ("Morosidad de consumo", 'CALCULATE ( [Morosidad], dim_tipo_credito[tipo_credito] = "consumo" )', "0.00%", None),
    ("Morosidad de los demás tipos", 'CALCULATE ( [Morosidad], dim_tipo_credito[tipo_credito] <> "consumo" )', "0.00%", None),
    ("Tramo · subida dic 2021–may 2024", band("DATE ( 2021, 12, 31 )", "DATE ( 2024, 5, 31 )"), "0%", "Franja del gráfico de la página 2."),
    ("Marcador · reclasificación oct 2024", band("DATE ( 2024, 10, 1 )", "DATE ( 2024, 10, 31 )"), "0%",
     "Res. SBS 2368-2023: nuevos criterios para tipificar créditos empresariales desde octubre de 2024."),
    ("Tramo · bajada nov 2024–hoy", band("DATE ( 2024, 11, 1 )", "DATE ( 2099, 12, 31 )"), "0%", None),
    ("Atrasados sobre la cartera total",
     "DIVIDE ( [Atrasados], CALCULATE ( [Créditos directos], REMOVEFILTERS ( dim_tipo_credito ) ) )", "0.00%",
     "Atrasados del tipo de crédito / créditos directos de todos los tipos."),
    ("Aporte a la subida dic 2021–may 2024 (pp)", contribution("DATE ( 2021, 12, 31 )", "DATE ( 2024, 5, 31 )"), "+0.00;-0.00;0.00",
     "Aporte de cada tipo al cambio de la morosidad del sistema entre diciembre de 2021 y mayo de 2024."),
    ("Aporte a la bajada oct 2024–último mes (pp)", contribution("DATE ( 2024, 10, 31 )", LAST), "+0.00;-0.00;0.00",
     "Empieza en octubre de 2024 para no mezclar la reclasificación de créditos empresariales."),
    ("Color · aporte a la subida", f'IF ( SELECTEDVALUE ( dim_tipo_credito[tipo_credito] ) = "consumo", "{ORANGE}", "{GREY}" )', None, None),
    ("Color · aporte a la bajada", f'IF ( [Aporte a la bajada oct 2024–último mes (pp)] < 0, "{GOOD}", "{GREY}" )', None, None),
    # P3: bancos
    ("Color · banco", f'IF ( SELECTEDVALUE ( dim_entidad[entidad_id] ) = "SCOTIABANK", "{ORANGE}", "{GREY}" )', None,
     "Scotiabank en color: aporta más atrasados de lo que pesa."),
    ("Color · aporte frente a peso",
     f'IF ( [Aporte a los atrasados del sistema] - [Participación en el sistema] > 0.01, "{BAD}", "{INK}" )', None,
     "Rojo si el banco aporta a los atrasados más de 1 pp por encima de su peso en la cartera."),
    # P4: mora oculta
    ("Mora oculta por castigos", "VAR a = [Morosidad ajustada] RETURN IF ( NOT ISBLANK ( [Morosidad] ), IF ( ISBLANK ( a ), 0, a - [Morosidad] ) )", "0.00%",
     "Diferencia entre la morosidad ajustada por castigos de 12 meses y la publicada."),
    # Etiquetas
    ("Mes", 'FORMAT ( MAX ( dim_fecha[fecha] ), "mmm yyyy" )', None, None),
]

COLUMNS = '''
	/// Los seis bancos con más créditos directos en el último mes; los demás van como "Otros".
	column banco_grupo =
			VAR ultimo = MAX ( dim_fecha[fecha] )
			VAR rango =
			    RANKX (
			        ALL ( dim_entidad ),
			        CALCULATE ( SUM ( fact_cartera[directos] ), REMOVEFILTERS ( dim_fecha ), dim_fecha[fecha] = ultimo ),
			        ,
			        DESC,
			        DENSE
			    )
			RETURN
			    IF ( rango <= 6, dim_entidad[entidad], "Otros" )
		dataType: string
		lineageTag: {tag_grupo}
		summarizeBy: none
		sortByColumn: banco_grupo_orden

	column banco_grupo_orden =
			VAR ultimo = MAX ( dim_fecha[fecha] )
			VAR rango =
			    RANKX (
			        ALL ( dim_entidad ),
			        CALCULATE ( SUM ( fact_cartera[directos] ), REMOVEFILTERS ( dim_fecha ), dim_fecha[fecha] = ultimo ),
			        ,
			        DESC,
			        DENSE
			    )
			RETURN
			    IF ( rango <= 6, rango, 99 )
		dataType: int64
		isHidden
		formatString: 0
		lineageTag: {tag_orden}
		summarizeBy: none

'''


def measures_block() -> str:
    out = []
    for name, expr, fmt, doc in MEASURES:
        if doc:
            out.append(f"\t/// {doc}\n")
        quoted = f"'{name}'"
        if expr.startswith("\n"):
            out.append(f"\tmeasure {quoted} = {expr}\n")
        else:
            out.append(f"\tmeasure {quoted} = {expr}\n")
        if fmt:
            out.append(f"\t\tformatString: {fmt}\n")
        out.append("\t\tdisplayFolder: 7. Tablero\n")
        out.append(f"\t\tlineageTag: {tag(name)}\n\n")
    return "".join(out)


def patch(path: Path, block: str, anchor: str, names: list) -> None:
    """Inserta el bloque antes del ancla. Respeta el fin de línea del archivo (Desktop guarda en CRLF)."""
    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    for kind, name in names:   # quita la versión anterior de cada objeto (idempotente)
        quoted = re.escape(name if kind == "column" else f"'{name}'")
        text = re.sub(rf"(\t/// [^\n]*\n)?\t{kind} {quoted} =.*?\n\n", "", text, flags=re.S)
    i = text.index(anchor)
    text = text[:i] + block + text[i:]
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))


def main() -> None:
    patch(TABLES / "_Medidas.tmdl", measures_block(), "\tcolumn Columna\n", [("measure", m[0]) for m in MEASURES])
    cols = COLUMNS.lstrip("\n").format(tag_grupo=tag("col/banco_grupo"), tag_orden=tag("col/banco_grupo_orden"))
    patch(TABLES / "dim_entidad.tmdl", cols, "\tpartition ", [("column", "banco_grupo"), ("column", "banco_grupo_orden")])
    print(f"{len(MEASURES)} medidas y 2 columnas calculadas escritas")


if __name__ == "__main__":
    main()
