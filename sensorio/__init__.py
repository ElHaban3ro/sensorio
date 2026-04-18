"""sensorio — Librería para leer sensores desde una SBC (Orange Pi 5 Plus).

Ejemplo mínimo:

    from sensorio import HCSR04

    with HCSR04(trig_pin=7, echo_pin=11) as sensor:
        print(sensor.read(), "cm")

Estructura del paquete:
    sensorio/
    ├── pinout.py              Mapeo pin físico -> (gpiochip, línea).
    └── sensors/
        ├── base.py            Clase abstracta Sensor.
        └── ultrasonic.py      HCSR04 (sensor ultrasónico).

Para añadir un nuevo sensor: crea un módulo en `sensorio/sensors/`,
hereda de `Sensor`, implementa `read()` y expórtalo desde
`sensorio/sensors/__init__.py`.
"""

# Reexportamos las piezas más usadas en el nivel raíz del paquete para
# que el usuario pueda escribir `from sensorio import HCSR04` en vez
# del camino largo `from sensorio.sensors.ultrasonic import HCSR04`.
from sensorio.pinout import resolve_pin, OPI5_PLUS
from sensorio.sensors import HCSR04, Sensor

# Versión del paquete. Útil para futuros imports diagnósticos o
# dependency checks. Se actualiza manualmente.
__version__ = "0.1.0"

# API pública del paquete. Si alguien hace 'from sensorio import *',
# solo verá estos nombres. También sirve como documentación rápida.
__all__ = [
    "HCSR04",
    "Sensor",
    "resolve_pin",
    "OPI5_PLUS",
    "__version__",
]
