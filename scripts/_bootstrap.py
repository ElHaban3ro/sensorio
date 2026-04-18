"""Pequeño módulo auxiliar: añade la raíz del proyecto a sys.path.

Los scripts de esta carpeta (`scripts/`) necesitan importar desde el
paquete `sensorlib/` que vive en la raíz del proyecto. Como Python no
busca automáticamente en el directorio padre, añadimos esa ruta a
`sys.path` antes de que se hagan los imports.

Importa este módulo al inicio del script (`import _bootstrap`) y
después haz tus imports normales de `sensorlib.*`.
"""

import sys
from pathlib import Path

# __file__ es la ruta de este fichero; .parent nos da 'scripts/',
# y .parent otra vez nos da la raíz del proyecto.
_RAIZ_PROYECTO = Path(__file__).resolve().parent.parent

# Insertamos la raíz al principio de sys.path para que tenga prioridad
# sobre cualquier otro paquete con el mismo nombre.
# Solo lo añadimos si no está ya (para no ensuciar en re-imports).
if str(_RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(_RAIZ_PROYECTO))
