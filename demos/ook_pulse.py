"""Demo de detector de actividad RF en banda 433 MHz por umbral de RSSI.

Es una aproximación "pobre pero efectiva" a capturar transmisiones OOK
(mandos, timbres, estaciones meteorológicas, TPMS de coches, etc.) sin
cablear el pin DIO2 del Ra-02 ni meter modo FSK/OOK en el driver.

Cómo funciona:
  1. Sintoniza el radio a la frecuencia indicada (default 433.92 MHz,
     el "subcanal ISM" donde más dispositivos baratos emiten).
  2. Se queda en RX continuo con BW=125 kHz (filtro pasabanda de facto).
  3. Lee `current_rssi_dbm()` en bucle apretado (~1 kHz, limitado por
     la velocidad del SPI bit-bang).
  4. Cuando el RSSI supera un umbral, marca inicio de ráfaga; cuando
     vuelve a bajar, marca fin y reporta la duración.
  5. Al final imprime un resumen: nº de ráfagas, duraciones mín/máx,
     histograma de duraciones.

Qué vas a ver (y qué NO):
  - SÍ: "algo transmite" a esta frecuencia, cuándo y durante cuánto.
  - NO: qué contiene el mensaje. Esto es detección de energía, no
    demodulación. Para los bits hay que ir al camino "DIO2 + FSK/OOK".

Cosas realistas con las que probar:
  - **Timbres inalámbricos baratos** (433 MHz): pulsas el botón, deberías
    ver una ráfaga de ~100–300 ms.
  - **Mandos de garaje / persianas / portón**: idem, ráfagas cortas.
  - **Estaciones meteorológicas baratas** (las que tienen sensor exterior
    de temperatura): transmiten cada 30–60 s durante ~50–100 ms.
  - **TPMS de coches**: al pasar un coche cerca (< 10 m), pulsos muy
    cortos cada pocos segundos mientras el coche se mueve.
  - **Alarmas sencillas** con sensores PIR/puerta inalámbricos.

Si dejas el demo corriendo en silencio total (no pulsas nada cerca) y
no ves ninguna ráfaga, tu banda está limpia o tu umbral es demasiado
estricto. Si ves ráfagas constantes sin motivo aparente, el umbral es
demasiado bajo y estás captando ruido.

Cableado: idéntico al resto de demos LoRa (ver README).

Ejecutar con defaults (433.92 MHz, umbral -85 dBm, 30 s):

    sudo .venv/bin/python3 demos/ook_pulse.py
    sudo .venv/bin/python3 main.py ook_pulse

Ajustar:

    # Baja el umbral para captar señales más débiles (puede meter ruido):
    sudo .venv/bin/python3 main.py ook_pulse --threshold-dbm -95

    # Prueba otra frecuencia concreta (p. ej. un timbre en 433.5 MHz):
    sudo .venv/bin/python3 main.py ook_pulse --mhz 433.5

    # Escucha durante más tiempo para cazar estaciones meteorológicas:
    sudo .venv/bin/python3 main.py ook_pulse --duration-s 180
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable al ejecutar este demo directamente.
import _bootstrap  # noqa: F401

import argparse
import time

from sensorio import LoRaSX127x


# Frecuencia por defecto. 433.92 MHz es el "centro" de la banda SRD
# europea donde vive la mayor parte del tráfico OOK consumer.
_FRECUENCIA_DEFAULT_MHZ = 433.92

# Umbral por defecto. Entre -110 y -95 dBm suele ser ruido ambiente en
# banda limpia; por encima de -85 dBm casi siempre hay una señal real
# razonablemente cerca. Ajusta con --threshold-dbm según tu entorno.
_UMBRAL_DEFAULT_DBM = -85

# Duración por defecto de la ventana de captura en segundos.
_DURACION_DEFAULT_S = 120.0

# Ráfagas más cortas que esto se descartan como falsos positivos
# (ruido que cruza el umbral brevemente). 1 ms es un compromiso: evita
# glitches de medición pero aún pilla la mayoría de pulsos OOK reales.
_DURACION_MINIMA_RAFAGA_MS = 1.0

# Cada cuántas muestras imprimimos un "latido" de progreso mientras
# escuchamos en silencio. A ~1 kHz de muestreo, 500 muestras son 0.5 s.
_LATIDO_CADA_N_MUESTRAS = 500


def parsear_argumentos() -> argparse.Namespace:
    """Lee los argumentos CLI del detector de ráfagas."""
    parser = argparse.ArgumentParser(
        description=(
            "Detector de ráfagas RF en 433 MHz con Ra-02 (SX1278). "
            "Usa RSSI por umbral — NO decodifica protocolos, solo "
            "detecta presencia de señal."
        ),
    )
    parser.add_argument(
        "--mhz", type=float, default=_FRECUENCIA_DEFAULT_MHZ,
        help=(
            f"Frecuencia a vigilar, en MHz (default: "
            f"{_FRECUENCIA_DEFAULT_MHZ})."
        ),
    )
    parser.add_argument(
        "--threshold-dbm", type=int, default=_UMBRAL_DEFAULT_DBM,
        help=(
            f"Umbral de RSSI en dBm para considerar que hay señal "
            f"(default: {_UMBRAL_DEFAULT_DBM}). Subirlo evita falsos "
            f"positivos; bajarlo pilla señales más débiles pero añade ruido."
        ),
    )
    parser.add_argument(
        "--duration-s", type=float, default=_DURACION_DEFAULT_S,
        help=(
            f"Segundos totales de escucha (default: {_DURACION_DEFAULT_S}). "
            f"Usa Ctrl+C para parar antes."
        ),
    )
    parser.add_argument(
        "--min-burst-ms", type=float, default=_DURACION_MINIMA_RAFAGA_MS,
        help=(
            f"Duración mínima de una ráfaga para reportarla, en ms "
            f"(default: {_DURACION_MINIMA_RAFAGA_MS}). Filtra glitches."
        ),
    )
    return parser.parse_args()


def imprimir_histograma(duraciones_ms: list[float]) -> None:
    """Dibuja un histograma ASCII de las duraciones de ráfaga.

    Útil para ver "modas" — si la mayoría de tus ráfagas duran ~50 ms
    es probable que sea el mismo tipo de dispositivo transmitiendo.
    """
    if not duraciones_ms:
        return

    # Bins logarítmicos para cubrir bien ordenes de magnitud (1 ms a 10 s).
    # Cada bin es el doble del anterior.
    limites = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1_000, 2_000, 5_000, 10_000]
    etiquetas = [f"{l} ms" if l < 1000 else f"{l // 1000} s" for l in limites]

    # Contamos cuántas ráfagas caen en cada bin.
    contadores = [0] * len(limites)
    for d in duraciones_ms:
        # Encontramos el bin cuyo límite superior es >= d. Si d supera
        # el último, cae en el último bin.
        for i, lim in enumerate(limites):
            if d <= lim:
                contadores[i] += 1
                break
        else:
            contadores[-1] += 1

    maximo = max(contadores) if contadores else 1
    ancho_barra = 40

    print("\nHistograma de duraciones de ráfaga:")
    for etiqueta, cnt in zip(etiquetas, contadores):
        if cnt == 0:
            # Saltamos bins vacíos para mantener compacto el histograma.
            continue
        # Barra proporcional al máximo, normalizada a ancho_barra caracteres.
        barra_len = int(round(cnt * ancho_barra / maximo))
        barra = "█" * barra_len
        print(f"  ≤{etiqueta:<7}  {cnt:>4}  {barra}")


def main() -> None:
    """Captura ráfagas de RF en una frecuencia dada hasta timeout o Ctrl+C."""
    args = parsear_argumentos()

    freq_hz = int(args.mhz * 1e6)
    umbral = args.threshold_dbm
    duracion_s = args.duration_s
    # Conversión a segundos de la duración mínima (se compara en segundos).
    burst_min_s = args.min_burst_ms / 1000.0

    print(
        f"Vigilando {args.mhz:.3f} MHz durante {duracion_s:.0f} s. "
        f"Umbral: {umbral} dBm. Burst mínimo: {args.min_burst_ms:.1f} ms."
    )
    print(
        "Si el canal está en silencio verás puntos periódicos. "
        "Cuando algo transmita, se imprimirá la ráfaga con su duración."
    )
    print("Pulsa Ctrl+C para parar antes.\n")

    with LoRaSX127x(
        mosi_pin=19,
        miso_pin=21,
        sck_pin=23,
        cs_pin=24,
        reset_pin=22,
        dio0_pin=18,
    ) as radio:
        # Config LoRa base (no transmitiremos; solo nos interesa el RX
        # y su medida de RSSI instantáneo).
        radio.begin(frequency_hz=freq_hz)
        # BW 125 kHz actúa como filtro pasabanda "razonable" para OOK
        # consumer (la mayoría emite con desviaciones ~10–100 kHz).
        radio.set_bandwidth(125_000)
        # SF bajo = el AGC responde más rápido (menos tiempo de símbolo).
        radio.set_spreading_factor(7)
        # Arrancamos RX continuo para que RegRssiValue se refresque.
        radio.listen()

        # Dejamos que el AGC se asiente antes de empezar a medir.
        time.sleep(0.050)

        # Estado del detector.
        en_rafaga = False
        t_inicio_rafaga = 0.0
        duraciones_ms: list[float] = []
        muestras_tomadas = 0
        muestras_sobre_umbral = 0

        # Timestamps de referencia. Usamos monotonic para medir duraciones
        # (inmune a cambios de hora del sistema).
        t_comienzo = time.monotonic()
        t_fin = t_comienzo + duracion_s

        try:
            while time.monotonic() < t_fin:
                # Una lectura RSSI. Cada una tarda ~1 ms por SPI bit-bang.
                rssi = radio.current_rssi_dbm()
                ahora = time.monotonic()
                muestras_tomadas += 1

                if rssi > umbral:
                    muestras_sobre_umbral += 1
                    if not en_rafaga:
                        # Flanco de subida: empieza una ráfaga.
                        en_rafaga = True
                        t_inicio_rafaga = ahora
                else:
                    if en_rafaga:
                        # Flanco de bajada: termina la ráfaga.
                        duracion_s_rafaga = ahora - t_inicio_rafaga
                        en_rafaga = False
                        # Descartamos glitches muy cortos.
                        if duracion_s_rafaga >= burst_min_s:
                            duracion_ms = duracion_s_rafaga * 1000.0
                            duraciones_ms.append(duracion_ms)
                            # Momento relativo al inicio de la captura:
                            # más legible que timestamps absolutos.
                            t_rel_ms = (t_inicio_rafaga - t_comienzo) * 1000.0
                            print(
                                f"  ⚡ t+{t_rel_ms:>8.1f} ms   "
                                f"duración {duracion_ms:>7.1f} ms"
                            )

                # "Latido" de progreso cada N muestras para que el usuario
                # sepa que el demo está vivo aunque no haya actividad.
                if muestras_tomadas % _LATIDO_CADA_N_MUESTRAS == 0:
                    print(".", end="", flush=True)
        except KeyboardInterrupt:
            # Ctrl+C: interrumpimos la captura pero seguimos al resumen.
            print("\nCaptura interrumpida por el usuario.")

        # Si estábamos a mitad de ráfaga al terminar, la cerramos para
        # no perderla.
        if en_rafaga:
            duracion_ms = (time.monotonic() - t_inicio_rafaga) * 1000.0
            if duracion_ms >= args.min_burst_ms:
                duraciones_ms.append(duracion_ms)

    # ---- Resumen final ----
    # Métrica útil: tasa efectiva de muestreo conseguida. Si está muy
    # por debajo de 1 kHz, el bit-bang SPI está yendo lento y puede que
    # se nos escapen pulsos cortos.
    elapsed = time.monotonic() - t_comienzo
    rate_hz = muestras_tomadas / elapsed if elapsed > 0 else 0.0
    porcentaje_activo = (
        100.0 * muestras_sobre_umbral / muestras_tomadas
        if muestras_tomadas else 0.0
    )

    print("\n====== Resumen ======")
    print(
        f"Duración total: {elapsed:.1f} s   "
        f"Muestras: {muestras_tomadas}   "
        f"Tasa: {rate_hz:.0f} Hz"
    )
    print(
        f"Tiempo sobre umbral: {porcentaje_activo:.2f} %   "
        f"Ráfagas detectadas: {len(duraciones_ms)}"
    )

    if duraciones_ms:
        # Estadísticos mínimos para orientar interpretación.
        d_min = min(duraciones_ms)
        d_max = max(duraciones_ms)
        d_media = sum(duraciones_ms) / len(duraciones_ms)
        print(
            f"Duraciones — min: {d_min:.1f} ms   "
            f"media: {d_media:.1f} ms   max: {d_max:.1f} ms"
        )
        imprimir_histograma(duraciones_ms)
    else:
        # Sin ráfagas: probablemente no ha transmitido nada cerca, o el
        # umbral es demasiado alto para el ruido ambiente.
        print(
            "No se detectó ninguna ráfaga. "
            "Si esperabas ver algo, prueba bajando --threshold-dbm "
            "(p. ej. -95) o trayendo un emisor cerca (timbre, mando, ...)."
        )


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente, no si lo importa main.py.
if __name__ == "__main__":
    main()
