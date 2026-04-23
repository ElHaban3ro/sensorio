"""sensorio — Librería para leer sensores y controlar radios desde una SBC.

Pensada para Orange Pi 5 Plus pero adaptable a cualquier SBC con
libgpiod (Raspberry Pi, Rock Pi, etc.). Agrupa la funcionalidad en dos
categorías:

  - `sensorio.sensors`: dispositivos que MIDEN (distancia, posición...).
  - `sensorio.radios`:  dispositivos que TRANSMITEN/RECIBEN datos (LoRa...).

Ejemplos mínimos:

    from sensorio import HCSR04, GPSNeoM8N, LoRaSX127x

    # Sensor ultrasónico (GPIO)
    with HCSR04(trig_pin=7, echo_pin=11) as sensor:
        print(sensor.read(), "cm")

    # GPS GY-GPSV3-NEO (UART)
    with GPSNeoM8N(port="/dev/ttyS1") as gps:
        fix = gps.read_until_fix(timeout_s=60.0)
        print(fix.latitude_deg, fix.longitude_deg)

    # Radio LoRa Ra-02 (SPI bit-bang)
    with LoRaSX127x(mosi_pin=19, miso_pin=21, sck_pin=23, cs_pin=24,
                     reset_pin=22, dio0_pin=18) as radio:
        radio.begin(frequency_hz=433_000_000)
        radio.send(b"Hola LoRa")

Estructura del paquete:
    sensorio/
    ├── pinout.py              Mapeo pin físico -> (gpiochip, línea).
    ├── sensors/
    │   ├── base.py            Clase abstracta Sensor.
    │   ├── ultrasonic.py      HCSR04 (sensor ultrasónico).
    │   └── gps_neo.py         GPSNeoM8N (módulo GPS GY-GPSV3-NEO).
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
from sensorio.sensors import GPSFix, GPSNeoM8N, HCSR04, SatelliteInView, Sensor
from sensorio.radios import LoRaSX127x, Radio

# Versión del paquete. Útil para futuros imports diagnósticos o
# dependency checks. Se actualiza manualmente.
__version__ = "0.4.0"

# API pública del paquete. Si alguien hace 'from sensorio import *',
# solo verá estos nombres. También sirve como documentación rápida.
__all__ = [
    # Sensores
    "HCSR04",
    "GPSNeoM8N",
    "GPSFix",
    "SatelliteInView",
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
