"""Diagnóstico detallado del módulo LoRa Ra-02 (SX1278).

Sirve para descartar si la respuesta `0x00` o `0xFF` del chip se debe
a falta de comunicación real o a un problema específico del registro
de versión. Hace tres cosas:

  1. Reset hardware del chip.
  2. Lee un conjunto amplio de registros por SPI bit-bang y los imprime.
  3. Resume con un veredicto: chip mudo, chip respondiendo, o timing raro.

Interpretación rápida:
  - Todos los registros leen 0x00 -> chip no está alimentado, MISO no
    hace contacto, o chip dañado (salida pegada a GND).
  - Todos leen 0xFF -> MISO flotante, el cable MISO está desconectado
    o roto.
  - Valores variados (distintos entre sí) -> la comunicación funciona;
    el problema podría ser de timing SPI o un chip no-SX127x.

Ejecutar (con el Ra-02 conectado) desde la raíz del proyecto:

    sudo .venv/bin/python3 scripts/lora_diagnose.py
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable cuando ejecutamos este script directamente.
import _bootstrap  # noqa: F401

import time

import gpiod
from gpiod.line import Direction, Value

from sensorio.pinout import resolve_pin


# Pines por defecto (los mismos del demo, ver README).
MOSI_PIN = 19
MISO_PIN = 21
SCK_PIN = 23
CS_PIN = 24
RESET_PIN = 22

# Registros del SX127x que merece la pena leer. Son de varios bancos
# y deberían tener valores distintos tras un reset limpio:
#   0x01 RegOpMode (estado inicial según hoja de datos: 0x01).
#   0x06 RegFrfMsb (frecuencia alta, valor por defecto 0x6C).
#   0x07 RegFrfMid (frecuencia media, valor por defecto 0x80).
#   0x08 RegFrfLsb (frecuencia baja, valor por defecto 0x00).
#   0x09 RegPaConfig (config del PA, valor por defecto 0x4F).
#   0x0C RegLna (valor por defecto 0x20).
#   0x42 RegVersion (valor por defecto 0x12 para SX1276/77/78/79).
REGISTROS_A_LEER = [
    (0x01, "RegOpMode",   0x01),
    (0x06, "RegFrfMsb",   0x6C),
    (0x07, "RegFrfMid",   0x80),
    (0x08, "RegFrfLsb",   0x00),
    (0x09, "RegPaConfig", 0x4F),
    (0x0C, "RegLna",      0x20),
    (0x42, "RegVersion",  0x12),
]


def main() -> None:
    """Abre los pines, hace reset y lee varios registros por bit-bang."""

    # --- 1) Resolver los pines físicos a (gpiochip, línea) --------------
    mosi_chip, mosi_line = resolve_pin(MOSI_PIN)
    miso_chip, miso_line = resolve_pin(MISO_PIN)
    sck_chip, sck_line = resolve_pin(SCK_PIN)
    cs_chip, cs_line = resolve_pin(CS_PIN)
    reset_chip, reset_line = resolve_pin(RESET_PIN)

    # Comprobamos que los 5 pines estén en el mismo chip (en OPi 5 Plus
    # así es para los pines 19/21/22/23/24).
    chips = {mosi_chip, miso_chip, sck_chip, cs_chip, reset_chip}
    if len(chips) != 1:
        print(f"Error: los 5 pines están en chips distintos: {chips}")
        return
    chip = mosi_chip

    # --- 2) Reservar los 5 pines en una sola request --------------------
    req = gpiod.request_lines(
        chip,
        consumer="lora-diagnose",
        config={
            mosi_line: gpiod.LineSettings(
                direction=Direction.OUTPUT,
                output_value=Value.INACTIVE,
            ),
            miso_line: gpiod.LineSettings(
                direction=Direction.INPUT,
            ),
            sck_line: gpiod.LineSettings(
                direction=Direction.OUTPUT,
                output_value=Value.INACTIVE,
            ),
            cs_line: gpiod.LineSettings(
                direction=Direction.OUTPUT,
                output_value=Value.ACTIVE,  # CS alto = no seleccionado
            ),
            reset_line: gpiod.LineSettings(
                direction=Direction.OUTPUT,
                output_value=Value.ACTIVE,  # RESET alto = chip activo
            ),
        },
    )

    try:
        # --- 3) Lectura previa de MISO en reposo ------------------------
        # Antes de hacer nada, leemos el estado de MISO. Esto indica si
        # el pin está flotante (puede leer 0 o 1) o está forzado por
        # algo externo.
        reposo = req.get_value(miso_line)
        print(f"Estado MISO en reposo (sin transacción): {reposo.name}\n")

        # --- 4) Reset hardware ------------------------------------------
        print("Aplicando reset hardware (pulso RESET bajo 1 ms, espera 10 ms)...")
        req.set_value(reset_line, Value.INACTIVE)
        time.sleep(0.001)
        req.set_value(reset_line, Value.ACTIVE)
        time.sleep(0.010)

        # --- 5) Lectura de registros ------------------------------------
        print("\nLectura de registros (MSB=0 para lectura):")
        print(f"{'Addr':>5} {'Nombre':<14} {'Esperado':>9} {'Leído':>7}")
        valores_leidos = []
        for addr, nombre, esperado in REGISTROS_A_LEER:
            valor = _read_register(req, mosi_line, miso_line, sck_line, cs_line, addr)
            valores_leidos.append(valor)
            marca = "OK" if valor == esperado else ""
            print(
                f" 0x{addr:02X} {nombre:<14} "
                f"    0x{esperado:02X}    0x{valor:02X}   {marca}"
            )

        # --- 6) Veredicto -----------------------------------------------
        print("\nVeredicto:")
        if all(v == 0x00 for v in valores_leidos):
            print("  TODOS los registros leen 0x00.")
            print("  Causas probables:")
            print("   - El Ra-02 no está alimentado (VCC o GND no hace contacto).")
            print("   - MISO está cortocircuitado a GND (soldadura puente).")
            print("   - El chip está dañado (su salida se queda pegada a 0).")
            print("  Siguiente paso: medir con multímetro 3.3V entre VCC y GND del Ra-02.")
        elif all(v == 0xFF for v in valores_leidos):
            print("  TODOS los registros leen 0xFF.")
            print("  Causas probables:")
            print("   - MISO no hace contacto (cable cortado o soldadura mala).")
            print("   - El chip no responde y la línea MISO flota en alto.")
            print("  Siguiente paso: comprobar continuidad MISO entre pin 21 y pad del Ra-02.")
        elif len(set(valores_leidos)) == 1:
            v = valores_leidos[0]
            print(f"  TODOS los registros leen 0x{v:02X} (valor constante).")
            print("  El chip no responde, pero MISO no está ni todo a 0 ni todo a 1.")
            print("  Posible problema de ruido en el cableado o chip en estado raro.")
        else:
            print("  Los valores varían entre registros -> la comunicación SPI funciona.")
            coincidencias = sum(
                1 for (a, n, e), v in zip(REGISTROS_A_LEER, valores_leidos) if v == e
            )
            print(f"  {coincidencias}/{len(REGISTROS_A_LEER)} registros coinciden con el valor esperado.")
            if coincidencias == len(REGISTROS_A_LEER):
                print("  El chip es un SX127x funcionando correctamente.")
            else:
                print("  Podría ser: timing SPI ligeramente fuera de especificación,")
                print("  chip no-SX127x compatible, o el chip acaba de resetearse.")
    finally:
        # Liberamos los GPIOs siempre, incluso si algo falla.
        req.release()


def _read_register(req, mosi, miso, sck, cs, address: int) -> int:
    """Lee un registro por SPI bit-bang (modo 0, MSB-first).

    Protocolo SX127x para lectura:
      - Primer byte: dirección con MSB=0 (0x00..0x7F).
      - Segundo byte: dummy 0x00, durante el cual el chip emite el valor.
    """
    HIGH = Value.ACTIVE
    LOW = Value.INACTIVE

    # Activar CS (bajar) -> chip seleccionado.
    req.set_value(cs, LOW)

    # Enviar los 2 bytes (dirección + dummy) y guardar el segundo recibido.
    bytes_out = [address & 0x7F, 0x00]
    recv = 0
    for i, byte_out in enumerate(bytes_out):
        byte_in = 0
        for bit_index in range(7, -1, -1):
            # Poner MOSI con el bit a enviar.
            bit_val = (byte_out >> bit_index) & 1
            req.set_value(mosi, HIGH if bit_val else LOW)
            # Flanco subida -> slave muestrea MOSI y emite siguiente bit MISO.
            req.set_value(sck, HIGH)
            # Master muestrea MISO.
            if req.get_value(miso) == HIGH:
                byte_in |= (1 << bit_index)
            # Flanco bajada -> slave prepara siguiente bit.
            req.set_value(sck, LOW)
        if i == 1:
            # El segundo byte recibido es la respuesta del chip.
            recv = byte_in

    # Desactivar CS (subir) -> chip deseleccionado.
    req.set_value(cs, HIGH)
    return recv


if __name__ == "__main__":
    main()
