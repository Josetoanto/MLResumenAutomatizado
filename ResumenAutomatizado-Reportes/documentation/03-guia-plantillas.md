# Guía de Plantillas de Reporte

> **Objetivo:** explicar cómo definir nuevas plantillas para que el sistema clasifique y valide los reportes PDF entrantes.

Una **Plantilla** describe el formato esperado de un tipo de reporte: qué columnas debe tener su tabla principal y qué patrones regex deben cumplir algunos campos. El sistema la usa para:

1. **Clasificar** una extracción (`PlantillaMatcher.match`, `match_plantilla`, `match_by_regex`).
2. **Documentar** el formato del dominio (diccionario de datos, pruebas).

Las plantillas no modifican el resultado de la extracción: son un contrato declarativo para matching y validación.

## 1. Campos de una plantilla

| Campo | Obligatorio | Tipo | Descripción |
| --- | --- | --- | --- |
| `nombre` | sí | `str` | Nombre único de la plantilla. |
| `columnas_esperadas` | sí | `list[str]` | Nombres de columna exactos que debe contener la tabla. |
| `patrones_regex` | no | `dict[str, str]` | Patrones regex por campo (`re.search`). |
| `ejemplo_pdf` | no | `str` | Ruta a un PDF de ejemplo. |
| `version` | no | `int` | Versión del esquema (default `1`). |

## 2. Convenciones de nomenclatura de columnas

- Usar **minúsculas** preferentemente, con `_` entre palabras: `monto_asignado`, `ingresos_totales`.
- Mantener el nombre **exacto** que aparece en el PDF cuando sea inequívoco: `Concepto`, `Presupuesto`, `Ejecutado`, `Pct`.
- Para tolerar variantes textuales del PDF, incluir **todas las variantes** en `columnas_esperadas`: `["categoria", "categoría", "partida", "concepto", "rubro"]`.
- Evitar espacios, acentos innecesarios y caracteres especiales en el nombre canónico; el matcher normaliza las comparaciones a minúsculas, así que `Concepto` y `concepto` se consideran iguales.

## 3. Estructura del campo `patrones_regex`

Cada entrada es `campo -> regex`. Un reporte **coincide** con la plantilla cuando *todos* sus patrones hacen `re.search(patron, str(valor))` sobre el dato extraído del mismo nombre.

| Clave | Ejemplo de regex | Qué valida |
| --- | --- | --- |
| `periodo` | `\d{4}-\d{2}` | Presencia de un periodo `YYYY-MM`. |
| `total` | `[Tt]otal` | Que exista una fila/mención "Total". |
| `presupuesto` | `[Pp]resupuesto` | Que la palabra "presupuesto" aparezca. |
| `fecha` | `\d{1,2}/[A-Za-z]{3}/\d{4}` | Fecha tipo `15/Ene/2026`. |

Recomendaciones:

- Use patrones **laxos** (`re.search` basta, no `match` desde el inicio obligatorio).
- Escape manualmente caracteres regex si la columna los contiene.
- Si varios patrones fallan, revise mayúsculas y acentos antes de endurecer el regex.

## 4. Formato JSON

Las plantillas se cargan con `load_plantillas_from_json` (`app/infrastructure/data/plantillas_carga.py`). El archivo puede ser una lista o un objeto con la clave `plantillas`.

```json
{
  "plantillas": [
    {
      "nombre": "Reporte Municipal Mensual",
      "columnas_esperadas": [
        "categoria",
        "categoría",
        "monto",
        "partida",
        "desarrollo",
        "social",
        "infraestructura",
        "educación",
        "salud",
        "total"
      ],
      "patrones_regex": {
        "periodo": "\\d{4}-\\d{2}",
        "total": "[Tt]otal"
      },
      "ejemplo_pdf": "data/pdfs/ejemplo_reporte_municipal.pdf",
      "version": 1
    },
    {
      "nombre": "Reporte Presupuestal",
      "columnas_esperadas": [
        "partida",
        "presupuesto",
        "devengado",
        "pagado",
        "disponible"
      ],
      "patrones_regex": {
        "presupuesto": "[Pp]resupuesto",
        "devengado": "[Dd]evengado"
      },
      "version": 1
    }
  ]
}
```

> Nota: en el archivo JSON debe escribir `"\\d{4}"` (regex escapada dentro de la cadena). En JSON, la barra invertida se representa como `\\`.

## 5. Formato CSV

Se carga con `load_plantillas_from_csv`. Columnas: `nombre`, `columnas_esperadas`, `patrones_regex`, `ejemplo_pdf`, `version`.

- `columnas_esperadas`: lista JSON (`["a","b"]`) o separada por `;` (`a;b`).
- `patrones_regex`: objeto JSON (`{"total": "[Tt]otal"}`) o pares separados por `;` con clave y valor por `:` (`total:[Tt]otal;periodo:\\d{4}-\\d{2}`).

```csv
nombre,columnas_esperadas,patrones_regex,ejemplo_pdf,version
Reporte Municipal Mensual,"[""categoria"",""monto"",""total""]","{""periodo"": ""\\d{4}-\\d{2}""}",data/pdfs/ejemplo_reporte_municipal.pdf,1
```

## 6. Ejemplo de definición en Python

```python
from app.domain.entities import Plantilla
from app.infrastructure.data.plantillas_carga import (
    load_plantillas_from_json,
    load_plantillas_from_csv,
)

plantilla = Plantilla(
    nombre="Reporte de Ingresos Municipales",
    columnas_esperadas=["Concepto", "Presupuesto", "Ejecutado", "Pct"],
    patrones_regex={"periodo": r"\d{4}-\d{2}", "presupuesto": r"[Pp]resupuesto"},
    ejemplo_pdf="documentation/reportes_ejemplo/reporte_enero_2026.pdf",
    version=1,
)

# o desde archivos
plantillas_json = load_plantillas_from_json("config/plantillas.json")
plantillas_csv = load_plantillas_from_csv("config/plantillas.csv")
```

## 7. Matchers disponibles

### 7.1 `PlantillaMatcher.match(columnas_detectadas, plantillas)`

Similitud de **Jaccard normalizado por raíz del tamaño de cada conjunto** sobre nombres de columnas en minúsculas:

```
sim = |detectadas ∩ esperadas| / (sqrt(|detectadas|) * sqrt(|esperadas|))
```

Devuelve la plantilla con mayor similitud si esta supera `threshold` (default `0.3`).

### 7.2 `match_plantilla(extraccion, plantillas)`

Similitud **coseno TF-IDF** sobre las claves de la extracción. Requiere `scikit-learn` y más de una plantilla; si el corpus es insuficiente, devuelve la primera plantilla.

### 7.3 `match_by_regex(extraccion, plantillas)`

Verifica **todos** los `patrones_regex` con `re.search`; devuelve la primera plantilla que cumple todos.

## 8. Checklist para definir una plantilla nueva

- [ ] Nombre único y descriptivo.
- [ ] `columnas_esperadas` con las variantes reales del PDF (tolera acentos/capitalización).
- [ ] `patrones_regex` solo para campos estables del documento.
- [ ] `example`/`ejemplo_pdf` apuntando a un PDF real (p. ej. en `documentation/reportes_ejemplo/`).
- [ ] Validar con los tres matchers (`PlantillaMatcher.match`, `match_plantilla`, `match_by_regex`).
- [ ] Registrar la plantilla en la carga base (`get_default_plantillas`) si es un reporte recurrente.