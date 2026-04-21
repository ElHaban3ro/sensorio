"""Subpaquete de radios concretas (transceptores inalámbricos).

Cada radio vive en su propio módulo (lora_sx127x.py, nrf24.py, etc.)
para aislar su driver. Este `__init__` reexporta las clases más comunes
para poder escribir `from sensorio.radios import LoRaSX127x` sin
conocer la estructura interna.

Diferencia con `sensorio.sensors`:
  - Sensores: dispositivos que MIDEN (devuelven un valor).
  - Radios:   dispositivos que TRANSMITEN/RECIBEN datos.

Se separan para que la API de cada categoría no contamine la otra
(un LoRa no tiene `read()` en el mismo sentido que un HC-SR04).
"""

# Reexportamos la clase base (útil para crear radios personalizadas)
# y las radios ya implementadas.
from sensorio.radios.base import Radio
from sensorio.radios.lora_sx127x import LoRaSX127x

# __all__ controla qué se exporta con `from sensorio.radios import *`
# y documenta la superficie pública del subpaquete.
__all__ = ["Radio", "LoRaSX127x"]
