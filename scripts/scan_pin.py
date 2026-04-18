"""Escáner empírico de pin físico -> línea GPIO.

Identifica a qué `(gpiochip, línea)` corresponde un pin físico del
header, sin depender de tablas "oficiales". Útil para verificar un
mapeo dudoso o para descubrir el pinout de una placa desconocida.

Método:
  1) Lee el estado base de TODAS las líneas accesibles.
  2) Con un jumper, conectas el pin 1 (3.3V) al pin a identificar.
  3) Lee de nuevo todas las líneas (estado 'alto').
  4) Cambias al pin 6 (GND) y se lee otra vez (estado 'bajo').
  5) Solo reporta líneas que siguieron al jumper en AMBOS sentidos
     (1 con 3.3V y 0 con GND). Esto descarta falsos positivos de
     entradas flotantes con lectura ruidosa.

Ejecutar desde la raíz del proyecto con:

    sudo .venv/bin/python3 scripts/scan_pin.py
"""

# Bootstrap: no necesita sensorlib en realidad (este script no asume
# mapeo previo), pero lo dejamos por consistencia con los demás.
import _bootstrap  # noqa: F401

import glob
import time

import gpiod
from gpiod.line import Direction


def leer_todas_las_lineas() -> dict[tuple[str, int], int]:
    """Lee el estado de todas las líneas GPIO accesibles del sistema.

    Devuelve:
        Diccionario { (ruta_chip, num_linea): valor (0 o 1) }.
        Líneas ocupadas por otros drivers del kernel (I2C, UART...)
        se omiten silenciosamente.
    """
    estado: dict[tuple[str, int], int] = {}

    # Recorremos cada /dev/gpiochipN del sistema.
    for chip_path in sorted(glob.glob("/dev/gpiochip*")):
        try:
            # Abrimos el chip solo para saber cuántas líneas tiene;
            # luego lo cerramos y trabajamos línea a línea.
            chip = gpiod.Chip(chip_path)
            num_lineas = chip.get_info().num_lines
            chip.close()
        except Exception:
            # Chip inaccesible: lo omitimos.
            continue

        # Intentamos leer cada línea individualmente.
        for linea in range(num_lineas):
            try:
                # Pedimos la línea como ENTRADA. Si otro driver la
                # tiene reservada, saltamos al siguiente.
                req = gpiod.request_lines(
                    chip_path,
                    consumer="scan",
                    config={linea: gpiod.LineSettings(direction=Direction.INPUT)},
                )
                estado[(chip_path, linea)] = req.get_value(linea).value
                req.release()
            except Exception:
                # Línea no disponible: la omitimos.
                pass

    return estado


def main() -> None:
    """Pide al usuario que aplique 3.3V y GND al pin, e identifica la línea."""

    print("=" * 60)
    print("ESCÁNER DE PIN FÍSICO -> LÍNEA GPIO (versión estricta)")
    print("=" * 60)
    print()
    print("Proceso en 3 pasos:")
    print("  1) SIN nada conectado: lectura base.")
    print("  2) CON 3.3V (pin 1) al pin objetivo: lectura 'alta'.")
    print("  3) CON GND (pin 6) al pin objetivo: lectura 'baja'.")
    print()
    print("Solo reportaremos líneas que siguen al jumper en AMBOS")
    print("sentidos (leen 1 con 3.3V y 0 con GND). Así evitamos falsos")
    print("positivos por entradas flotantes con lectura inestable.")
    print()

    # Pedimos el número de pin físico (informativo; el script no lo
    # usa para nada técnico, solo para mostrarlo en los mensajes).
    pin = input("¿Qué pin físico quieres identificar? (ej: 7 u 11): ").strip()

    # --- Paso 1: lectura base con nada conectado ---
    print("\n[Paso 1/3] DESCONECTA todo del header.")
    input("Pulsa Enter para leer estado base... ")
    print("Leyendo... (tarda unos segundos)")
    estado_base = leer_todas_las_lineas()
    print(f"Líneas leídas: {len(estado_base)}")

    # --- Paso 2: aplicar 3.3V al pin ---
    print(f"\n[Paso 2/3] Conecta el pin 1 (3.3V) al pin {pin} con el jumper.")
    input("Pulsa Enter MANTENIENDO el contacto... ")
    time.sleep(0.2)  # Dejamos que las lecturas se estabilicen.
    print("Leyendo...")
    estado_alto = leer_todas_las_lineas()

    # --- Paso 3: aplicar GND al mismo pin ---
    print(f"\n[Paso 3/3] Cambia el jumper: del pin 1 al pin 6 (GND).")
    print(f"El otro extremo sigue tocando el pin {pin}.")
    input("Pulsa Enter MANTENIENDO el contacto con GND... ")
    time.sleep(0.2)
    print("Leyendo...")
    estado_bajo = leer_todas_las_lineas()

    # --- Análisis: líneas que siguieron al jumper en ambos sentidos ---
    # Candidato real: valor con 3.3V = 1 Y valor con GND = 0.
    candidatos: list[tuple[str, int]] = []
    for clave in estado_base:
        # Aseguramos tener lectura en los 3 pasos (por si una línea
        # dejó de ser accesible entre medias).
        if clave not in estado_alto or clave not in estado_bajo:
            continue
        if estado_alto[clave] == 1 and estado_bajo[clave] == 0:
            candidatos.append(clave)

    # --- Resultado ---
    print()
    print("=" * 60)
    print(f"RESULTADO para el pin físico {pin}")
    print("=" * 60)
    if not candidatos:
        print("Ninguna línea siguió al jumper de forma coherente.")
        print("Posibles causas:")
        print("  - El jumper no hizo buen contacto.")
        print("  - Contaste mal los pines del header.")
        print("  - Ese pin no es GPIO (3.3V, 5V, GND o no mapeado).")
    elif len(candidatos) == 1:
        chip_path, linea = candidatos[0]
        print(f"ENCONTRADO: pin físico {pin} -> {chip_path}, línea {linea}")
    else:
        print(f"Hay {len(candidatos)} candidatos (raro, pero puede pasar):")
        for chip_path, linea in candidatos:
            print(f"  -> {chip_path}, línea {linea}")
        print()
        print("Vuelve a ejecutar el script: el candidato real aparecerá")
        print("en ambas ejecuciones, los falsos positivos probablemente no.")


if __name__ == "__main__":
    main()
