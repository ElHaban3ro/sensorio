"""Test interactivo del mapeo pin físico -> línea GPIO.

Configura dos pines como ENTRADAS y muestra su estado 5 veces por
segundo. Tú, con un cable jumper, conectas cada pin al pin 1 (3.3V) o
al pin 6 (GND) y observas si las lecturas cambian.

Útil para verificar que una entrada en `sensorlib/pinout.py` es
correcta antes de confiar en ella.

IMPORTANTE: desconecta todo sensor o periférico del header antes de
ejecutar. Vamos a tocar pines con cables sueltos y no queremos que
nada más interfiera.

Ejecutar desde la raíz del proyecto con:

    sudo .venv/bin/python3 scripts/test_mapping.py
"""

# Bootstrap: hace que 'sensorlib' sea importable desde aquí.
import _bootstrap  # noqa: F401

import time

import gpiod
from gpiod.line import Direction

from sensorlib.pinout import resolve_pin


# Pines físicos que queremos observar. Cámbialos libremente.
PIN_A = 7
PIN_B = 11


def main() -> None:
    """Lee continuamente los dos pines y muestra su estado."""

    # Convertimos pines físicos a (chip, línea) usando la tabla oficial.
    chip_a, linea_a = resolve_pin(PIN_A)
    chip_b, linea_b = resolve_pin(PIN_B)

    # Asumimos mismo chip (pin 7 y 11 ambos en gpiochip1, por ejemplo).
    if chip_a != chip_b:
        print(f"ERROR: pines {PIN_A} y {PIN_B} están en chips distintos.")
        print(f"       {chip_a} vs {chip_b}. Elige pines del mismo chip.")
        return

    print("=" * 60)
    print(f"TEST DE MAPEO — pines físicos {PIN_A} y {PIN_B}")
    print("=" * 60)
    print()
    print("Instrucciones:")
    print(f"  1) Asegúrate de que NADA está cableado en los pines {PIN_A} o {PIN_B}.")
    print("  2) Coge un cable jumper. Un extremo en el PIN 1 (3.3V).")
    print(f"  3) Toca con el otro extremo el pin {PIN_A} -> columna 'pin {PIN_A}' debe pasar a 1.")
    print(f"  4) Repite para el pin {PIN_B}.")
    print("  5) Prueba también con pin 6 (GND): la columna debe pasar a 0.")
    print("  6) Pulsa Ctrl+C para salir.")
    print()

    # Reservamos ambas líneas como ENTRADAS — leemos sin forzar valor.
    with gpiod.request_lines(
        chip_a,
        consumer="test-mapping",
        config={
            linea_a: gpiod.LineSettings(direction=Direction.INPUT),
            linea_b: gpiod.LineSettings(direction=Direction.INPUT),
        },
    ) as request:
        # Cabecera de la tabla.
        cab_a = f"pin {PIN_A} (línea {linea_a})"
        cab_b = f"pin {PIN_B} (línea {linea_b})"
        print(f"{cab_a:>25} | {cab_b:>25}")
        print("-" * 55)

        try:
            while True:
                # Leemos el valor actual de cada línea (.value da 0 o 1).
                v_a = request.get_value(linea_a).value
                v_b = request.get_value(linea_b).value

                # '\r' y end="" sobrescriben la misma línea en terminal.
                # flush=True fuerza a que salga al momento (sin buffer).
                print(f"\r{v_a:>25} | {v_b:>25}", end="", flush=True)

                # 5 lecturas por segundo (200 ms entre cada una).
                time.sleep(0.2)
        except KeyboardInterrupt:
            # Salto de línea limpio antes de salir.
            print()


if __name__ == "__main__":
    main()
