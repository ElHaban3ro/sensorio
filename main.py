"""Lanzador de demos de la librería `sensorio`.

Este archivo ya no contiene lógica de sensores: solo dispatcha al demo
indicado por nombre. Los demos viven en la carpeta `demos/`, uno por
sensor, y cada uno expone una función `main()` sin argumentos.

Uso:

    # Lista las demos disponibles:
    sudo .venv/bin/python3 main.py

    # Ejecuta la demo del sensor ultrasónico HC-SR04:
    sudo .venv/bin/python3 main.py ultrasonic

Alternativa: cada demo es ejecutable por separado, p. ej.:

    sudo .venv/bin/python3 demos/ultrasonic.py
"""

import importlib
import pkgutil
import sys
from pathlib import Path

# Añadimos la carpeta 'demos/' a sys.path para que, cuando el demo
# haga `import _bootstrap`, lo encuentre igual que cuando se ejecuta
# directamente (`python demos/ultrasonic.py`). Sin esto, el import
# falla porque 'demos/' solo está en sys.path cuando Python ejecuta
# un archivo de esa carpeta como script principal.
_DEMOS_DIR = str(Path(__file__).resolve().parent / "demos")
if _DEMOS_DIR not in sys.path:
    sys.path.insert(0, _DEMOS_DIR)

# Importamos el paquete 'demos' para poder introspectar sus módulos.
# Esto también dispara demos/__init__.py (docstring informativo).
import demos


def listar_demos() -> list[str]:
    """Devuelve la lista de nombres de demos disponibles.

    Un "demo" es cualquier módulo dentro de `demos/` que no empiece por
    guion bajo (para excluir _bootstrap.py y helpers internos).
    """
    # pkgutil.iter_modules recorre los módulos del paquete 'demos'.
    # Filtramos los que empiezan por '_' (bootstrap, privados, etc.).
    return sorted(
        info.name
        for info in pkgutil.iter_modules(demos.__path__)
        if not info.name.startswith("_")
    )


def imprimir_ayuda(demos_disponibles: list[str]) -> None:
    """Muestra al usuario qué demos puede ejecutar y cómo."""
    print("Uso: sudo .venv/bin/python3 main.py <nombre_demo>\n")
    if not demos_disponibles:
        # Situación rara: no hay demos. Avisamos para que el usuario
        # sepa que no es culpa suya, es que la carpeta está vacía.
        print("(No hay demos disponibles en la carpeta 'demos/'.)")
        return
    print("Demos disponibles:")
    for nombre in demos_disponibles:
        print(f"  - {nombre}")


def main() -> None:
    """Resuelve el argumento CLI y ejecuta el demo correspondiente."""

    demos_disponibles = listar_demos()

    # Sin argumentos: mostramos ayuda con la lista de demos.
    if len(sys.argv) < 2:
        imprimir_ayuda(demos_disponibles)
        return

    # Primer argumento = nombre del demo; el resto son argumentos propios
    # del demo (p. ej. `lora_scan --start-mhz 430`).
    nombre_demo = sys.argv[1]

    # Validamos que exista antes de intentar importarlo para dar un
    # mensaje de error claro (en vez del ImportError críptico de Python).
    if nombre_demo not in demos_disponibles:
        print(f"Demo '{nombre_demo}' no encontrado.\n")
        imprimir_ayuda(demos_disponibles)
        # Código de salida 1 para que scripts sepan que falló.
        sys.exit(1)

    # Reescribimos sys.argv para que el demo, si usa argparse, vea solo
    # sus propios flags — como si lo hubiésemos ejecutado directamente
    # con `python demos/<nombre>.py <flags>`. Así los demos que no usan
    # argparse siguen funcionando (no miran sys.argv) y los que sí (como
    # `lora_scan`) pueden parsear sus opciones sin interferencias.
    sys.argv = [f"demos/{nombre_demo}.py", *sys.argv[2:]]

    # Importamos dinámicamente el módulo del demo (equivalente a
    # `from demos import <nombre_demo>` pero con nombre en variable).
    modulo = importlib.import_module(f"demos.{nombre_demo}")

    # Convención del proyecto: cada demo expone `main()` sin argumentos.
    # Si el demo no la tiene, es un bug del demo, no del lanzador.
    modulo.main()


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente ('python main.py'), no si se importa desde otro.
if __name__ == "__main__":
    main()
