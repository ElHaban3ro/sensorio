"""Demo del sensor ultrasónico HC-SR04: lectura continua de distancia.

Muestra el uso básico de la clase `HCSR04`. Cablea un sensor como abajo,
ejecuta este demo y verás una lectura en cm cada 100 ms hasta Ctrl+C.

Cableado asumido (header de 40 pines de la Orange Pi 5 Plus):
    VCC  -> pin 1  (3.3V)
    GND  -> pin 6
    TRIG -> pin 7
    ECHO -> pin 11

Ejecutar (desde la raíz del proyecto) de cualquiera de estas dos formas:

    sudo .venv/bin/python3 demos/ultrasonic.py
    sudo .venv/bin/python3 main.py ultrasonic
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que 'sensorio'
# sea importable cuando ejecutamos el demo directamente. Si se llama
# desde main.py ya está en sys.path, pero el import es inofensivo.
import _bootstrap  # noqa: F401 (import con efecto lateral)

import time

# Importamos la clase del sensor desde la librería. `sensorio/__init__.py`
# la reexporta para simplificar esta línea.
from sensorio import HCSR04


def main() -> None:
    """Crea un sensor HC-SR04 y lo lee cada 100 ms hasta Ctrl+C."""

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
                time.sleep(0.1)  # 100 ms, un poco más que el mínimo recomendado.
        except KeyboardInterrupt:
            # Ctrl+C: salimos limpiamente. El 'with' llama a close()
            # automáticamente al salir del bloque.
            print("\nCerrando sensor...")


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente ('python demos/ultrasonic.py'), no si lo importa
# el lanzador de main.py (en ese caso es él quien invoca main()).
if __name__ == "__main__":
    main()
