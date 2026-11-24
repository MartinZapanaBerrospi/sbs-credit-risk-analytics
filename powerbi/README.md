# Tablero de Power BI (PBIP)

El informe se guarda como **Power BI Project**: el modelo en TMDL y el informe en PBIR (JSON),
todo en texto. Se puede leer y revisar en GitHub sin abrir Power BI.

## Cómo abrirlo

1. Clona el repositorio. Los datos que lee el tablero (`data/curated/*.csv`) vienen incluidos:
   no hace falta ejecutar el pipeline.
2. Abre `sbs_credit_risk.pbip` con **Power BI Desktop** (se construyó con la versión 2.157; necesita soporte para el formato de informe PBIR).
3. Si clonaste en otra carpeta, ve a *Inicio → Transformar datos → Editar parámetros* y cambia
   **`RutaDatos`** por la ruta de tu copia de `data/curated/`, con la barra final.
4. *Inicio → Actualizar*. El repositorio no guarda la caché de datos (`.pbi/cache.abf`), así que
   el primer refresco es obligatorio.

## Qué hay en cada carpeta

```
powerbi/
├── sbs_credit_risk.pbip                    # Lo que se abre en Power BI Desktop
├── sbs_credit_risk.SemanticModel/
│   └── definition/
│       ├── model.tmdl                      # Cultura, opciones y orden de consultas
│       ├── expressions.tmdl                # Parámetro RutaDatos
│       ├── relationships.tmdl              # 14 relaciones
│       └── tables/                         # 3 dimensiones, 6 hechos y _Medidas (58 medidas DAX)
└── sbs_credit_risk.Report/
    ├── definition/pages/                   # 11 páginas (4 visibles), un visual por carpeta
    └── StaticResources/RegisteredResources/SBS_Risk.json   # Tema: paleta y tipografía
```

## Páginas

El informe se genera con `python tools/build_report.py` (y las medidas de presentación con
`python tools/medidas_tablero.py`); no se edita a mano en Desktop.

| Página | Conclusión que muestra |
|---|---|
| 1. Sistema | La morosidad bajó a 2,85 %, su nivel más bajo desde 2016 (cuatro etapas sombreadas) |
| 2. Tipos de crédito | Consumo explicó el deterioro; la recuperación alcanzó a 6 de 7 tipos |
| 3. Bancos | Cuatro bancos tienen el 82 % de la cartera; Scotiabank aporta más mora de la que pesa |
| 4. Mora oculta | Con castigos, la morosidad real es 4,57 %, no 2,85 % |
| Contexto macro *(oculta)* | La morosidad sigue a la tasa y a la inflación con 12 a 18 meses de rezago |
| Sobre los datos *(oculta)* | Fuente, fecha de corte y tres advertencias; se abre con el botón ⓘ |
| Detalle de bancos *(oculta)* | Drill-through desde la tabla de la página 3 |
| Tooltip · mes, tipo, castigos, correlaciones | Detalle al pasar el cursor sobre los gráficos |

Las decisiones del modelo y de las medidas están en [docs/04_modelado.md](../docs/04_modelado.md).
