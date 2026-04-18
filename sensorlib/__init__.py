"""sensorlib — Librería para leer sensores desde una SBC (Orange Pi 5 Plus).

Ejemplo mínimo:

    from sensorlib import HCSR04

    with HCSR04(trig_pin=7, echo_pin=11) as sensor:
        print(sensor.read(), "cm")

Estructura del paquete:
    sensorlib/
    ├── pinout.py              Mapeo pin físico -> (gpiochip, línea).
    └── sensors/
        ├── base.py            Clase abstracta Sensor.
        └── ultrasonic.py      HCSR04 (sensor ultrasónico).

Para añadir un nuevo sensor: crea un módulo en `sensorlib/sensors/`,
hereda de `Sensor`, implementa `read()` y expórtalo desde
`sensorlib/sensors/__init__.py`.
"""

# Reexportamos las piezas más usadas en el nivel raíz del paquete para
# que el usuario pueda escribir `from sensorlib import HCSR04` en vez
# del camino largo `from sensorlib.sensors.ultrasonic import HCSR04`.
from sensorlib.pinout import resolve_pin, OPI5_PLUS
from sensorlib.sensors import HCSR04, Sensor

# Versión del paquete. Útil para futuros imports diagnósticos o
# dependency checks. Se actualiza manualmente.
__version__ = "0.1.0"

# API pública del paquete. Si alguien hace 'from sensorlib import *',
# solo verá estos nombres. También sirve como documentación rápida.
__all__ = [
    "HCSR04",
    "Sensor",
    "resolve_pin",
    "OPI5_PLUS",
    "__version__",
]
