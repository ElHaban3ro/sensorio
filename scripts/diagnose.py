"""Herramienta de diagnóstico para el HC-SR04.

En vez de medir distancias, dispara el sensor varias veces y reporta
exactamente qué pasa con la línea ECHO: si llega a subir, cuánto tarda,
cuánto dura en alto. Útil para distinguir entre:

  - El sensor no responde (ECHO nunca sube).
  - El sensor responde pero la medición está fuera de rango.
  - Hay un problema de cableado o de mapeo de pines.

Este script usa `gpiod` directamente (NO la clase HCSR04 de la librería)
para que, si la librería tuviera algún bug, el diagnóstico siga siendo
fiable. Sí reutiliza `resolve_pin` para convertir pines físicos en
(chip, línea) y evitar duplicar esa tabla.

Ejecutar desde la raíz del proyecto con:

    sudo .venv/bin/python3 scripts/diagnose.py
"""

# _bootstrap añade la raíz del proyecto a sys.path para poder importar
# 'sensorlib' aunque se ejecute el script desde cualquier directorio.
import _bootstrap  # noqa: F401 (import con efecto lateral)

import time

import gpiod
from gpiod.line import Direction, Value

# Reusamos el mapeo oficial de pines físicos de la librería.
from sensorlib.pinout import resolve_pin


# --- Configuración del diagnóstico ---

# Pines físicos del sensor (cambia aquí si usas otros).
TRIG_PIN = 7
ECHO_PIN = 11

# Número de disparos que haremos en la tanda de diagnóstico.
NUM_INTENTOS = 10

# Tiempo máximo que esperaremos a que ECHO cambie de estado (100 ms).
# Más generoso que en producción para detectar ecos lejanos o débiles.
TIMEOUT_S = 0.1


def diagnosticar_un_disparo(request: gpiod.LineRequest,
                             trig_line: int,
                             echo_line: int,
                             n: int) -> None:
    """Dispara una vez y reporta qué se observó en ECHO.

    Argumentos:
        request: objeto de gpiod con control sobre TRIG y ECHO.
        trig_line: número de línea dentro del chip para TRIG.
        echo_line: número de línea dentro del chip para ECHO.
        n: número de intento (solo para imprimirlo).
    """
    # Estado de ECHO antes del disparo. Debería ser 0. Si ya está en 1,
    # hay algo raro (ruido, cableado mal, sensor defectuoso, mapeo).
    estado_inicial = request.get_value(echo_line)

    # --- Pulso de 10 µs en TRIG ---
    request.set_value(trig_line, Value.INACTIVE)
    time.sleep(0.000002)
    request.set_value(trig_line, Value.ACTIVE)
    time.sleep(0.00001)
    request.set_value(trig_line, Value.INACTIVE)

    # Momento justo después del disparo, para medir tiempos relativos.
    t_disparo = time.monotonic()

    # --- Fase 1: esperar subida de ECHO ---
    deadline = t_disparo + TIMEOUT_S
    subio = False
    while time.monotonic() < deadline:
        if request.get_value(echo_line) == Value.ACTIVE:
            subio = True
            break
    t_subida = time.monotonic()

    # Si ECHO nunca subió, el problema es gordo: el sensor no responde
    # al disparo (o TRIG/ECHO están mal mapeados/cableados).
    if not subio:
        print(
            f"[intento {n:2d}] estado_inicial={estado_inicial.value} "
            f"ECHO NO subió en {TIMEOUT_S*1000:.0f} ms -> "
            "el sensor no responde o ECHO no está cableado a esta línea"
        )
        return

    # --- Fase 2: esperar bajada de ECHO ---
    deadline = t_subida + TIMEOUT_S
    bajo = False
    while time.monotonic() < deadline:
        if request.get_value(echo_line) == Value.INACTIVE:
            bajo = True
            break
    t_bajada = time.monotonic()

    # Cálculos de tiempo útiles:
    #   delay_subida  = cuánto tardó ECHO en reaccionar al disparo.
    #   duracion_alto = cuánto estuvo ECHO en alto (~proporcional a dist.).
    delay_subida_us = (t_subida - t_disparo) * 1_000_000
    duracion_alto_us = (t_bajada - t_subida) * 1_000_000

    # Si ECHO se quedó pegado en alto, también es un fallo.
    if not bajo:
        print(
            f"[intento {n:2d}] ECHO subió tras {delay_subida_us:.0f} µs "
            f"pero NO bajó en {TIMEOUT_S*1000:.0f} ms (atascado)"
        )
        return

    # Convertimos duración de eco a distancia aproximada (cm).
    distancia_cm = duracion_alto_us * 0.0343 / 2

    print(
        f"[intento {n:2d}] OK: ECHO subió en {delay_subida_us:6.0f} µs, "
        f"duró {duracion_alto_us:6.0f} µs en alto -> "
        f"distancia ≈ {distancia_cm:5.1f} cm"
    )


def main() -> None:
    """Reserva los pines y lanza una tanda de disparos diagnósticos."""

    # Convertimos los pines físicos a (chip, línea) con la tabla oficial.
    trig_chip, trig_line = resolve_pin(TRIG_PIN)
    echo_chip, echo_line = resolve_pin(ECHO_PIN)

    # El diagnóstico asume que ambos pines están en el mismo chip
    # (lo están en el caso estándar pin 7 + pin 11).
    if trig_chip != echo_chip:
        print(f"ERROR: TRIG ({trig_chip}) y ECHO ({echo_chip}) están en chips distintos.")
        return

    print(f"Chip: {trig_chip}")
    print(f"TRIG: pin físico {TRIG_PIN} -> línea {trig_line}")
    print(f"ECHO: pin físico {ECHO_PIN} -> línea {echo_line}")
    print(f"Ejecutando {NUM_INTENTOS} disparos de prueba...\n")

    # Reservamos las líneas con el protocolo estándar de gpiod.
    # 'with' garantiza que se liberen al salir.
    with gpiod.request_lines(
        trig_chip,
        consumer="hcsr04-diag",
        config={
            trig_line: gpiod.LineSettings(
                direction=Direction.OUTPUT, output_value=Value.INACTIVE
            ),
            echo_line: gpiod.LineSettings(direction=Direction.INPUT),
        },
    ) as request:
        # Pausa inicial para estabilizar el sensor.
        time.sleep(0.2)

        # Tanda de disparos con pausa entre cada uno.
        for i in range(1, NUM_INTENTOS + 1):
            diagnosticar_un_disparo(request, trig_line, echo_line, i)
            # 200 ms de pausa entre disparos.
            time.sleep(0.2)


if __name__ == "__main__":
    main()
