"""Demo de sniffer LoRa: barre frecuencias y presets, vuelca paquetes.

Extiende a `lora_scan` con una segunda fase: cada vez que detecta
actividad en una frecuencia (RSSI por encima de un umbral), intenta
demodular paquetes probando varias combinaciones habituales de
spreading factor / bandwidth / sync word. Cuando una combinación
engancha, imprime los bytes recibidos en hex y texto.

Flujo por pasada:
  1. Barrido rápido de RSSI sobre todo el rango (como `lora_scan`,
     pero sin pintar cascada). Toma unos segundos.
  2. Para cada frecuencia con RSSI > umbral, reconfigura el radio con
     cada preset y llama a `receive()` con un timeout corto. Si cae
     algún paquete, imprime: frecuencia, preset, bytes, RSSI y SNR
     del paquete, y decodificación utf-8 si procede.

Limitaciones importantes:
  - El SX1278 solo puede demodular LoRa (no OOK/ASK). La mayoría del
    tráfico 433 MHz doméstico (mandos, sensores baratos) es OOK y NO
    lo vas a ver con este demo.
  - Para capturar un paquete LoRa hay que acertar exactamente los
    parámetros del emisor. Los presets probados cubren lo más común
    pero no son exhaustivos; si un emisor usa un SF, BW o sync
    distintos, simplemente no aparecerá.
  - Los payloads pueden llegar cifrados (Meshtastic y LoRaWAN lo están
    por defecto). Verás bytes, pero no el contenido legible.

Cableado: idéntico al resto de demos LoRa (ver README, o `lora_rx.py`).

Ejecutar con defaults (rango 420–450 MHz, paso 200 kHz, umbral -100 dBm):

    sudo .venv/bin/python3 demos/lora_sniff.py
    sudo .venv/bin/python3 main.py lora_sniff

Acotar rango o ajustar umbral:

    sudo .venv/bin/python3 main.py lora_sniff --start-mhz 432 --end-mhz 435
    sudo .venv/bin/python3 main.py lora_sniff --rssi-threshold -90
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable al ejecutar este demo directamente.
import _bootstrap  # noqa: F401

import argparse
import time

from sensorio import LoRaSX127x


# -------------------------------------------------------------------
# Presets LoRa habituales a probar en frecuencias con actividad.
# -------------------------------------------------------------------
#
# Cada preset es (sf, bw_hz, sync_word, etiqueta_corta). Los sync words
# actúan como "ID de red": dos dispositivos con sync words distintos no
# se oyen entre sí aunque estén en la misma frecuencia y modulación.
#
#   - 0x12: red privada (default de la librería "LoRa" de Sandeep Mistry
#           para Arduino, usado en casi todos los proyectos DIY).
#   - 0x34: LoRaWAN. Casi todo el tráfico LoRaWAN está en 868/915 MHz,
#           no en 433; aquí cazará muy poco, pero cuesta nada incluirlo.
#   - 0x2B: sync word usado por Meshtastic. Meshtastic EU_433 está en
#           433.175–434.775 MHz con SF variable según preset.
#
# No es exhaustivo — si un emisor usa un sync word raro, no lo pillamos.
_PRESETS: list[tuple[int, int, int, str]] = [
    (7,  125_000, 0x12, "Privado rápido (Arduino default)"),
    (9,  125_000, 0x12, "Privado medio"),
    (11, 125_000, 0x12, "Privado largo alcance"),
    (7,  125_000, 0x34, "LoRaWAN-ish"),
    (7,  250_000, 0x2B, "Meshtastic corto"),
    (11, 250_000, 0x2B, "Meshtastic largo (Long Fast)"),
]


# Umbral por defecto. Por debajo consideramos que el canal está en
# silencio y no malgastamos tiempo intentando demodular. -100 dBm es un
# compromiso razonable: suficientemente alto para filtrar ruido de fondo,
# suficientemente bajo para no perder paquetes LoRa distantes (que
# pueden llegar por debajo de -120 dBm gracias al procesado de spread,
# pero para ser detectados por RSSI bruto necesitan estar bastante más
# arriba que eso).
_UMBRAL_RSSI_POR_DEFECTO_DBM = -100

# Dwell del pre-barrido RSSI. 10 ms es suficiente para que el AGC se
# asiente en cada canal; más lento haría el barrido innecesariamente
# largo, más rápido daría lecturas bajas falsas.
_DWELL_RSSI_S = 0.010

# Tiempo máximo que escuchamos cada preset sobre una frecuencia activa.
# Un preámbulo LoRa son 8 símbolos; para SF11 dura ~65 ms, para SF12
# ~260 ms. 1.5 s da margen para pillar paquetes con SF≤11; con SF12 y
# payloads largos habría que subirlo.
_TIMEOUT_SNIFF_POR_DEFECTO_S = 1.5


def parsear_argumentos() -> argparse.Namespace:
    """Lee los argumentos CLI del sniffer."""
    parser = argparse.ArgumentParser(
        description=(
            "Sniffer LoRa con Ra-02 (SX1278). Barre frecuencias, "
            "detecta actividad por RSSI y prueba presets habituales "
            "para demodular paquetes."
        ),
    )
    parser.add_argument(
        "--start-mhz", type=float, default=420.0,
        help="Frecuencia inicial en MHz (default: 420).",
    )
    parser.add_argument(
        "--end-mhz", type=float, default=450.0,
        help="Frecuencia final en MHz (default: 450).",
    )
    parser.add_argument(
        "--step-khz", type=float, default=200.0,
        help="Paso entre frecuencias en kHz (default: 200).",
    )
    parser.add_argument(
        "--rssi-threshold", type=int,
        default=_UMBRAL_RSSI_POR_DEFECTO_DBM,
        help=(
            "Umbral de RSSI en dBm para considerar un canal activo "
            "(default: -100). Subirlo reduce falsos positivos pero "
            "pierde señales débiles; bajarlo hace lo contrario."
        ),
    )
    parser.add_argument(
        "--sniff-timeout", type=float,
        default=_TIMEOUT_SNIFF_POR_DEFECTO_S,
        help=(
            "Segundos de escucha por cada preset en una frecuencia "
            "activa (default: 1.5). Subir a 3+ si esperas tráfico "
            "con SF12."
        ),
    )
    return parser.parse_args()


def barrido_rssi(
    radio: LoRaSX127x,
    frecuencias_hz: list[int],
    umbral_dbm: int,
) -> list[tuple[int, int]]:
    """Barre todas las frecuencias midiendo RSSI y devuelve las activas.

    Fija BW=125 kHz y SF=7 durante el barrido (modulación "neutra"
    para que el AGC responda parecido en todas las frecuencias). La
    detección de actividad es puramente energética: cualquier señal
    que caiga dentro del BW elevará el RSSI, sea LoRa o no.

    Devuelve una lista de (freq_hz, rssi_dbm) ordenada por frecuencia.
    """
    # Nos aseguramos de estar en el BW/SF "de barrido" antes de empezar.
    # Si venimos de haber sniffeado con SF/BW raros, hay que resetearlos.
    radio.set_bandwidth(125_000)
    radio.set_spreading_factor(7)

    activas: list[tuple[int, int]] = []
    for freq in frecuencias_hz:
        # Secuencia estándar: standby → FRF → RX continuo → dwell → RSSI.
        # Ver comentarios de `lora_scan.py` para el detalle.
        radio.set_standby()
        radio.set_frequency(freq)
        radio.listen()
        time.sleep(_DWELL_RSSI_S)
        rssi = radio.current_rssi_dbm()
        if rssi > umbral_dbm:
            activas.append((freq, rssi))
    return activas


def sniff_frecuencia(
    radio: LoRaSX127x,
    freq_hz: int,
    rssi_dbm: int,
    timeout_s: float,
) -> None:
    """Prueba todos los presets sobre una frecuencia e imprime los hits.

    No devuelve nada: imprime directamente cada paquete detectado, con
    el preset que lo capturó y las métricas del propio paquete. Los
    presets que hacen timeout no imprimen nada (evita spam).

    Muestra un "progress" con puntos y estrellas para que se vea que
    está trabajando:
        .  preset probado sin éxito
        ★  preset capturó un paquete (los detalles se imprimen debajo)
    """
    # Cabecera de la frecuencia activa. Incluimos el RSSI del pre-barrido
    # como referencia — el del paquete (si lo hay) lo sacaremos aparte.
    print(f"  [{freq_hz / 1e6:7.3f} MHz @ {rssi_dbm:+d} dBm] ", end="", flush=True)

    hits: list[tuple[tuple[int, int, int, str], bytes, int, float]] = []
    for sf, bw_hz, sync_word, etiqueta in _PRESETS:
        # Reconfiguración del radio con los parámetros del preset.
        # Importante: standby antes de cambiar BW/SF/sync, porque si el
        # chip está en RX podría quedar en un estado intermedio.
        radio.set_standby()
        radio.set_frequency(freq_hz)
        radio.set_bandwidth(bw_hz)
        radio.set_spreading_factor(sf)
        radio.set_sync_word(sync_word)

        # Intento de recepción. receive() bloquea hasta que DIO0 (RxDone)
        # se active o hasta timeout_s. CRC sigue activo desde begin(),
        # así que paquetes corruptos devolverán None igual que el silencio.
        data = radio.receive(timeout_s=timeout_s)

        if data is None:
            # Ningún paquete válido con este preset. Punto de progreso.
            print(".", end="", flush=True)
        else:
            # ¡Tenemos paquete! Leemos métricas ANTES de seguir (el
            # próximo receive las sobrescribiría) y acumulamos para
            # imprimir el detalle cuando acabemos la ronda de presets.
            pkt_rssi = radio.last_rssi_dbm()
            pkt_snr = radio.last_snr_db()
            hits.append(((sf, bw_hz, sync_word, etiqueta), data, pkt_rssi, pkt_snr))
            print("★", end="", flush=True)

    # Cerramos la línea de progreso. Si no hubo hits, un texto claro;
    # si los hubo, los detallamos a continuación.
    if not hits:
        print(" (sin match)")
        return

    print(f"  {len(hits)} hit(s):")
    for (sf, bw_hz, sync_word, etiqueta), data, pkt_rssi, pkt_snr in hits:
        # Resumen del preset en una línea. El ★ ya lo imprimimos arriba,
        # aquí lo repetimos como viñeta para que sea fácil de ojear.
        print(
            f"      ★ SF{sf:<2} BW{bw_hz // 1000:<3} kHz  sync 0x{sync_word:02X}  "
            f"— {etiqueta}"
        )
        # Métricas del paquete en sí (distintas del RSSI del pre-barrido,
        # que midió un promedio en el canal con AGC en otro estado).
        print(
            f"        {len(data)} bytes  RSSI {pkt_rssi:+d} dBm  SNR {pkt_snr:+.1f} dB"
        )
        # Dump en hex: separado por espacios y en minúscula, estándar
        # para logs. Para paquetes largos ayuda a ojear estructura.
        print(f"        hex: {data.hex(' ')}")
        # Intento de decodificación como texto utf-8. Muchos proyectos
        # DIY mandan ASCII plano; Meshtastic/LoRaWAN mandan bytes cifrados
        # y darán UnicodeDecodeError o basura.
        try:
            texto = data.decode("utf-8")
            # Solo lo mostramos si tiene pinta de texto razonable (no
            # caracteres de control extraños). Un heurístico rápido:
            # al menos el 80% son imprimibles o whitespace estándar.
            imprimibles = sum(1 for c in texto if c.isprintable() or c in "\r\n\t")
            if imprimibles >= 0.8 * len(texto):
                print(f"        txt: {texto!r}")
        except UnicodeDecodeError:
            # Payload binario puro, nada que decodificar. Ya está el hex.
            pass


def main() -> None:
    """Inicializa LoRa y corre sniff-loops hasta Ctrl+C."""
    args = parsear_argumentos()

    # Construcción de la rejilla de frecuencias. Igual que en lora_scan.
    start_hz = int(args.start_mhz * 1e6)
    end_hz = int(args.end_mhz * 1e6)
    step_hz = int(args.step_khz * 1e3)
    frecuencias_hz = list(range(start_hz, end_hz + 1, step_hz))

    if args.start_mhz < 410 or args.end_mhz > 450:
        print(
            "AVISO: rango fuera de 410–450 MHz. La antena del Ra-02 está "
            "sintonizada a 433 MHz y la sensibilidad fuera de ahí es baja."
        )

    print(
        f"Sniffer LoRa iniciado. Rango {args.start_mhz:.1f}–{args.end_mhz:.1f} MHz "
        f"({len(frecuencias_hz)} puntos, paso {args.step_khz:.0f} kHz)."
    )
    print(
        f"Umbral de actividad: {args.rssi_threshold} dBm. "
        f"Timeout por preset: {args.sniff_timeout:.1f} s."
    )
    print(f"Presets probados por frecuencia activa: {len(_PRESETS)}.")
    print("Pulsa Ctrl+C para salir.\n")

    with LoRaSX127x(
        mosi_pin=19,
        miso_pin=21,
        sck_pin=23,
        cs_pin=24,
        reset_pin=22,
        dio0_pin=18,
    ) as radio:
        # Primera configuración LoRa (aplica defaults; los modificaremos
        # preset a preset dentro del bucle).
        radio.begin(frequency_hz=frecuencias_hz[0])

        pasada = 0
        try:
            while True:
                pasada += 1
                # Hora humana en el log, útil para correlacionar con
                # eventos externos ("¿qué pasaba cuando alguien usó el
                # mando del coche?").
                hora = time.strftime("%H:%M:%S")
                print(f"====== Pasada #{pasada} @ {hora} ======")

                # Fase 1: pre-barrido RSSI (rápido).
                t0 = time.monotonic()
                activas = barrido_rssi(
                    radio, frecuencias_hz, args.rssi_threshold,
                )
                t_barrido = time.monotonic() - t0

                if not activas:
                    # Toda la banda por debajo del umbral → nada que
                    # sniffear en esta pasada. Avisamos y seguimos.
                    print(
                        f"  silencio total (barrido en {t_barrido:.1f} s). "
                        "Esperando siguiente pasada...\n"
                    )
                    # Pausa corta antes de volver a barrer; evita spamear
                    # el terminal si llevamos horas sin actividad.
                    time.sleep(1.0)
                    continue

                # Resumen de actividad detectada antes de entrar a sniff.
                print(
                    f"  actividad en {len(activas)} frecuencia(s) "
                    f"(barrido en {t_barrido:.1f} s):"
                )
                for freq, rssi in activas:
                    print(f"    {freq / 1e6:7.3f} MHz  RSSI {rssi:+d} dBm")
                print()

                # Fase 2: sniff por preset en cada frecuencia activa.
                print("  probando presets...")
                for freq, rssi in activas:
                    sniff_frecuencia(
                        radio, freq, rssi, args.sniff_timeout,
                    )
                print()
        except KeyboardInterrupt:
            # Ctrl+C: cerramos el contexto `with`, que libera los GPIOs.
            print("\nSniffer detenido.")


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente, no si lo importa main.py.
if __name__ == "__main__":
    main()
