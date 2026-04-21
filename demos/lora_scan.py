"""Demo de escáner de RSSI: barre frecuencias y muestra actividad en cascada.

Sintoniza el Ra-02 en varias frecuencias de forma secuencial, lee el
RSSI instantáneo del canal en cada una, y dibuja una "cascada" en la
terminal donde cada fila es un barrido completo y cada columna una
frecuencia. Los caracteres indican intensidad (' ' = silencio,
'█' = señal fuerte).

Esto NO es un escáner de espectro tipo SDR:
  - El SX1278 solo mide potencia dentro del ancho de banda (BW) que
    tiene configurado en ese momento, así que la "resolución" del
    barrido depende del BW elegido (125 kHz por defecto).
  - La antena del Ra-02 está sintonizada a 433 MHz: fuera de ~410–450
    MHz el RSSI pierde fiabilidad porque el frontend ya no adapta bien.
  - No decodifica paquetes, solo detecta energía. Si quieres leer LoRa
    de verdad, usa `demos/lora_rx.py` con los parámetros del transmisor.

Aun así sirve para:
  - Ver si hay actividad en tu banda de 433 MHz (mandos, sensores,
    otras radios LoRa privadas).
  - Comparar ruido ambiente entre canales.
  - Elegir un hueco limpio antes de transmitir.

Cableado (idéntico al resto de demos LoRa):

    Ra-02     OPi pin     Color
    -----     -------     -----
    3.3V      17          Rojo
    GND       9           Negro
    MOSI      19          Azul
    MISO      21          Verde
    SCK       23          Amarillo
    NSS       24          Blanco
    RESET     22          Morado
    DIO0      18          Gris

Ejecutar con valores por defecto (420–445 MHz, paso 500 kHz):

    sudo .venv/bin/python3 demos/lora_scan.py
    sudo .venv/bin/python3 main.py lora_scan

Personalizar rango y paso (argumentos posicionales, en MHz y kHz):

    sudo .venv/bin/python3 demos/lora_scan.py --start-mhz 430 --end-mhz 436 --step-khz 100
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable al ejecutar este demo directamente.
import _bootstrap  # noqa: F401

import argparse
import time

from sensorio import LoRaSX127x


# -------------------------------------------------------------------
# Parámetros visuales de la cascada.
# -------------------------------------------------------------------

# Caracteres Unicode ordenados de menor a mayor intensidad. Incluimos
# un espacio al principio para que un canal silencioso se vea... en
# silencio (más legible que rellenar todo de '▁').
_BAR_CHARS = " ▁▂▃▄▅▆▇█"

# Rango de RSSI (dBm) que mapeamos a los caracteres de la barra:
#   -120 dBm ≈ suelo de ruido con LNA al máximo.
#    -50 dBm ≈ señal fuerte y muy cercana.
# Valores fuera de este rango se saturan al extremo correspondiente.
_RSSI_MIN_DBM = -120
_RSSI_MAX_DBM = -50

# Cada cuántas filas reimprimimos la cabecera con la escala de
# frecuencias. Así no hace falta hacer scroll para ver qué columna es
# qué si el escaneo lleva un rato corriendo.
_REPEAT_HEADER_EVERY = 20


def rssi_to_char(rssi_dbm: int) -> str:
    """Mapea un RSSI en dBm al carácter de intensidad correspondiente."""
    # Normalizamos el valor al rango [0, 1] dentro de la ventana
    # _RSSI_MIN_DBM..._RSSI_MAX_DBM.
    span = _RSSI_MAX_DBM - _RSSI_MIN_DBM
    frac = (rssi_dbm - _RSSI_MIN_DBM) / span
    # Saturamos en los extremos: señales más débiles o más fuertes
    # que la ventana se pintan como espacio o como '█' respectivamente.
    if frac < 0.0:
        frac = 0.0
    elif frac > 1.0:
        frac = 1.0
    # Índice redondeado dentro de la tabla de caracteres.
    idx = int(frac * (len(_BAR_CHARS) - 1) + 0.5)
    return _BAR_CHARS[idx]


def construir_cabecera(frecuencias_hz: list[int]) -> str:
    """Dibuja una escala con marcas cada ~5 MHz sobre las columnas del barrido.

    Devuelve dos líneas: la primera con los MHz en texto, la segunda
    con una barra de pipes '|' alineada a esos MHz. Así se ve qué
    columna corresponde a qué frecuencia en la cascada.
    """
    n = len(frecuencias_hz)
    # Queremos marcadores cada 5 MHz; calculamos a qué columnas caen.
    etiquetas = [" "] * n
    marcadores = [" "] * n
    for i, freq in enumerate(frecuencias_hz):
        mhz = freq / 1e6
        # Solo marcamos múltiplos exactos de 5 MHz (p. ej. 420, 425, ...).
        if abs(mhz - round(mhz)) < 1e-6 and int(round(mhz)) % 5 == 0:
            marcadores[i] = "|"
            # Escribimos el número pegado al marcador, recortando si se
            # sale del ancho de la cascada por la derecha.
            texto = f"{int(round(mhz))}"
            for j, ch in enumerate(texto):
                if i + j < n:
                    etiquetas[i + j] = ch
    # Añadimos sufijo "MHz" al final si cabe, para que la escala sea
    # auto-explicativa aunque el usuario no lea el mensaje inicial.
    sufijo = " MHz"
    if n >= len(sufijo):
        for j, ch in enumerate(sufijo):
            # Pegamos el sufijo al final de la línea de etiquetas.
            pos = n - len(sufijo) + j
            if etiquetas[pos] == " ":
                etiquetas[pos] = ch
    return "".join(etiquetas) + "\n" + "".join(marcadores)


def barrer_una_vez(
    radio: LoRaSX127x,
    frecuencias_hz: list[int],
    dwell_s: float,
) -> tuple[str, int, int]:
    """Hace un barrido completo y devuelve (cadena_de_barras, pico_dbm, pico_freq_hz).

    Para cada frecuencia: pasa a standby, reajusta el FRF, entra en RX
    continuo, espera `dwell_s` para que el AGC se asiente, y lee
    RegRssiValue. El pico del barrido se devuelve aparte para poder
    destacarlo al imprimir la fila.
    """
    fila = []
    pico_rssi = -999
    pico_freq = frecuencias_hz[0]
    for freq in frecuencias_hz:
        # Pasar a standby es requisito para reajustar el PLL sin
        # glitches. El chip lo tolera en RX pero la transición es más
        # sucia y el primer AGC tras cambiar podría ser poco fiable.
        radio.set_standby()
        radio.set_frequency(freq)
        # Volver a RX continuo: sin esto, RegRssiValue no se actualiza.
        radio.listen()
        # Pequeña espera para que el AGC se ajuste a la señal del nuevo
        # canal. 5-10 ms sobra; menos puede dar lecturas bajas falsas.
        time.sleep(dwell_s)
        rssi = radio.current_rssi_dbm()
        fila.append(rssi_to_char(rssi))
        # Seguimos el pico para que el usuario pueda localizar la
        # frecuencia más activa sin tener que leerla en la cascada.
        if rssi > pico_rssi:
            pico_rssi = rssi
            pico_freq = freq
    return "".join(fila), pico_rssi, pico_freq


def parsear_argumentos() -> argparse.Namespace:
    """Lee los argumentos CLI del escáner (rango, paso, BW, SF, dwell)."""
    parser = argparse.ArgumentParser(
        description=(
            "Escáner de RSSI LoRa con Ra-02 (SX1278). "
            "Dibuja una cascada de actividad en la terminal."
        ),
    )
    parser.add_argument(
        "--start-mhz", type=float, default=420.0,
        help="Frecuencia inicial en MHz (default: 420).",
    )
    parser.add_argument(
        "--end-mhz", type=float, default=445.0,
        help="Frecuencia final en MHz (default: 445).",
    )
    parser.add_argument(
        "--step-khz", type=float, default=500.0,
        help="Paso entre frecuencias en kHz (default: 500).",
    )
    parser.add_argument(
        "--bw", type=int, default=125_000,
        help=(
            "Ancho de banda en Hz (default: 125000). Valores válidos: "
            "7800, 10400, 15600, 20800, 31250, 41700, 62500, 125000, "
            "250000, 500000."
        ),
    )
    parser.add_argument(
        "--sf", type=int, default=7,
        help="Spreading factor 7..12 (default: 7).",
    )
    parser.add_argument(
        "--dwell-ms", type=float, default=10.0,
        help=(
            "Milisegundos que el radio espera en cada frecuencia para "
            "que el AGC se asiente antes de leer RSSI (default: 10)."
        ),
    )
    return parser.parse_args()


def main() -> None:
    """Inicializa el Ra-02 y arranca el barrido en bucle hasta Ctrl+C."""
    args = parsear_argumentos()

    # Construimos la lista de frecuencias a barrer convirtiendo MHz/kHz
    # a Hz enteros (set_frequency espera Hz).
    start_hz = int(args.start_mhz * 1e6)
    end_hz = int(args.end_mhz * 1e6)
    step_hz = int(args.step_khz * 1e3)
    # range() no incluye el extremo superior; sumamos 1 Hz para que
    # 445.0 MHz sí aparezca si cae justo en el paso.
    frecuencias_hz = list(range(start_hz, end_hz + 1, step_hz))

    # Aviso temprano si el rango es absurdo (antena del Ra-02 tuneada a
    # 433 MHz: fuera de ~410–450 MHz el RSSI no es fiable).
    if args.start_mhz < 410 or args.end_mhz > 450:
        print(
            "AVISO: rango fuera de 410–450 MHz. La antena del Ra-02 "
            "está sintonizada a 433 MHz y los valores pueden no ser "
            "representativos."
        )

    dwell_s = args.dwell_ms / 1000.0
    n_puntos = len(frecuencias_hz)

    print(
        f"Escaneando {args.start_mhz:.1f}–{args.end_mhz:.1f} MHz "
        f"en pasos de {args.step_khz:.0f} kHz ({n_puntos} puntos). "
        f"BW={args.bw // 1000} kHz, SF={args.sf}, dwell={args.dwell_ms:.0f} ms."
    )
    print("Leyenda: ' '=silencio  ▁▂▃▄▅▆▇█=RSSI creciente (−120 a −50 dBm).")
    print("Pulsa Ctrl+C para salir.\n")

    # Construimos la cabecera una vez y la reimprimimos cada N filas
    # para que el usuario pueda orientarse al mirar a mitad de log.
    cabecera = construir_cabecera(frecuencias_hz)

    with LoRaSX127x(
        mosi_pin=19,
        miso_pin=21,
        sck_pin=23,
        cs_pin=24,
        reset_pin=22,
        dio0_pin=18,
    ) as radio:
        # begin() aplica la config LoRa base en la primera frecuencia.
        # Después ajustamos BW y SF según los flags del CLI; el bucle
        # solo tocará FRF y modo RX.
        radio.begin(frequency_hz=frecuencias_hz[0])
        radio.set_bandwidth(args.bw)
        radio.set_spreading_factor(args.sf)

        print(cabecera)

        fila_num = 0
        try:
            while True:
                # Hacemos un barrido completo y obtenemos la fila de
                # caracteres + el pico (frecuencia más fuerte del barrido).
                fila, pico_rssi, pico_freq = barrer_una_vez(
                    radio, frecuencias_hz, dwell_s,
                )

                # Imprimimos la fila junto con el pico del barrido a la
                # derecha, para que sea fácil localizar la frecuencia
                # más activa sin tener que contar columnas.
                print(
                    f"{fila}  pico: {pico_freq / 1e6:7.2f} MHz "
                    f"@ {pico_rssi:+d} dBm"
                )

                fila_num += 1
                if fila_num % _REPEAT_HEADER_EVERY == 0:
                    # Refrescamos la cabecera para que la escala siga
                    # visible sin tener que hacer scroll.
                    print(cabecera)
        except KeyboardInterrupt:
            # Salida limpia con Ctrl+C: dejamos el chip en standby
            # implícitamente al cerrar el contexto `with`.
            print("\nEscaneo detenido.")


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente, no si lo importa main.py.
if __name__ == "__main__":
    main()
