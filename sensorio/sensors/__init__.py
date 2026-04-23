"""Subpaquete de sensores concretos.

Cada sensor vive en su propio módulo (ultrasonic.py, dht.py, etc.)
para mantenerlo aislado y fácil de añadir/quitar. Este __init__
reexporta las clases más comunes para poder importar directamente
`from sensorio.sensors import HCSR04` sin tener que conocer la
estructura interna.
"""

# Reexportamos la clase base (útil si alguien crea su propio sensor)
# y los sensores ya implementados.
from sensorio.sensors.base import Sensor
from sensorio.sensors.ultrasonic import HCSR04
from sensorio.sensors.gps_neo import GPSFix, GPSNeoM8N, SatelliteInView

# __all__ indica qué se exporta con 'from sensorio.sensors import *'.
# También sirve de documentación: lo "público" del paquete.
__all__ = ["Sensor", "HCSR04", "GPSNeoM8N", "GPSFix", "SatelliteInView"]
