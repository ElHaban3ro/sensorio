"""Punto de entrada de ejemplo: lectura continua del HC-SR04.

Este archivo es un *ejemplo de uso* de la librería `sensorlib`. Toda la
lógica real vive en el paquete; aquí solo cableamos un sensor y lo
leemos en bucle para comprobar que todo funciona.

Cableado asumido (header de 40 pines de la Orange Pi 5 Plus):
    VCC  -> pin 1  (3.3V)
    GND  -> pin 6
    TRIG -> pin 7
    ECHO -> pin 11

Ejecutar con permisos de root (necesario para acceder a /dev/gpiochip*):

    sudo .venv/bin/python3 main.py
"""

import time

# Importamos la clase del sensor desde la librería. `sensorlib/__init__.py`
# la reexporta para simplificar esta línea.
from sensorlib import HCSR04


def main() -> None:
    """Crea un sensor HC-SR04 y lo lee cada 200 ms hasta Ctrl+C."""

    # Usamos 'with' para que el sensor se cierre solo al salir, incluso
    # si el programa lanza una excepción. HCSR04 implementa __enter__ y
    # __exit__ a través de la clase base Sensor.
    with HCSR04(trig_pin=7, echo_pin=11) as sensor:
        print(f"Leyendo {sensor.name}. Pulsa Ctrl+C para salir.\n")

        try:
            while True:
                # `read()` devuelve la distancia en cm o None si no hubo eco.
                distancia = sensor.read()

                if distancia is None:
                    print("sin eco (fuera de rango o sin reflejo)")
                else:
                    # Formato: 6 caracteres de ancho, 1 decimal, "cm".
                    print(f"{distancia:6.1f} cm")

                # Pausa entre mediciones. La hoja de datos del HC-SR04
                # recomienda al menos 60 ms para evitar interferencia
                # entre un eco y el siguiente disparo.
                time.sleep(0.2)
        except KeyboardInterrupt:
            # Ctrl+C: salimos limpiamente. El 'with' llama a close()
            # automáticamente al salir del bloque.
            print("\nCerrando sensor...")


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente ('python main.py'), no si se importa desde otro.
if __name__ == "__main__":
    main()
