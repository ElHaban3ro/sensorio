"""sensorio — Librería para leer sensores y controlar radios desde una SBC.

Pensada para Orange Pi 5 Plus pero adaptable a cualquier SBC con
libgpiod (Raspberry Pi, Rock Pi, etc.). Agrupa la funcionalidad en dos
categorías:

  - `sensorio.sensors`: dispositivos que MIDEN (distancia, temperatura...).
  - `sensorio.radios`:  dispositivos que TRANSMITEN/RECIBEN datos (LoRa...).

Ejemplos mínimos:

    from sensorio import HCSR04, LoRaSX127x

    # Sensor ultrasónico
    with HCSR04(trig_pin=7, echo_pin=11) as sensor:
        print(sensor.read(), "cm")

    # Radio LoRa Ra-02 (TX)
    with LoRaSX127x(mosi_pin=19, miso_pin=21, sck_pin=23, cs_pin=24,
                     reset_pin=22, dio0_pin=18) as radio:
        radio.begin(frequency_hz=433_000_000)
        radio.send(b"Hola LoRa")

Estructura del paquete:
    sensorio/
    ├── pinout.py              Mapeo pin físico -> (gpiochip, línea).
    ├── sensors/
    │   ├── base.py            Clase abstracta Sensor.
    │   └── ultrasonic.py      HCSR04 (sensor ultrasónico).
    └── radios/
        ├── base.py            Clase abstracta Radio.
        └── lora_sx127x.py     LoRaSX127x (Ra-02 / SX1278).

Para añadir uno nuevo:
  - Sensor:  crea un módulo en `sensorio/sensors/`, hereda de `Sensor`.
  - Radio:   crea un módulo en `sensorio/radios/`, hereda de `Radio`.
  Y reexporta la clase en el `__init__.py` correspondiente.
"""

# Reexportamos las piezas más usadas en el nivel raíz del paquete para
# que el usuario pueda escribir `from sensorio import HCSR04` en vez
# del camino largo `from sensorio.sensors.ultrasonic import HCSR04`.
from sensorio.pinout import resolve_pin, OPI5_PLUS
from sensorio.sensors import HCSR04, Sensor
from sensorio.radios import LoRaSX127x, Radio

# Versión del paquete. Útil para futuros imports diagnósticos o
# dependency checks. Se actualiza manualmente.
__version__ = "0.3.0"

# API pública del paquete. Si alguien hace 'from sensorio import *',
# solo verá estos nombres. También sirve como documentación rápida.
__all__ = [
    # Sensores
    "HCSR04",
    "Sensor",
    # Radios
    "LoRaSX127x",
    "Radio",
    # Utilidades de pinout
    "resolve_pin",
    "OPI5_PLUS",
    # Metadata
    "__version__",
]
