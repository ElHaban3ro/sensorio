"""Demo del módulo GPS GY-GPSV3-NEO (u-blox NEO-M8N).

Abre el puerto UART del módulo GPS, espera al primer fix y luego
imprime en bucle la posición, altitud, velocidad, rumbo, calidad del
fix y los satélites en vista, actualizando cada segundo.

Cableado asumido (header de 40 pines de la Orange Pi 5 Plus, UART1-M1):

    Módulo GY-GPSV3-NEO    OPi pin     Color     Notas
    -------------------    -------     -----     -----
    VCC                    2 (5V)      Rojo      LDO del módulo baja a 3.3V
    GND                    6           Negro     Tierra común
    TX (del módulo)        27          Verde     → RX de la OPi (UART1_RX_M1)
    RX (al módulo)         28          Amarillo  → TX de la OPi (UART1_TX_M1)
    PPS                    —           —         Sin conectar

Antes de ejecutar la demo:
  1. Habilita UART1 añadiendo `rk3588-uart1-m1` a la línea `overlays=`
     de /boot/armbianEnv.txt y reinicia. El puerto aparecerá como
     /dev/ttyS1.
  2. Coloca la antena con vista al cielo (interior sin ventana no
     suele funcionar).
  3. Instala las dependencias: `pip install -r requirements.txt`
     (añade pyserial y pynmea2).

Ejecutar (desde la raíz del proyecto) de cualquiera de estas formas:

    sudo .venv/bin/python3 demos/gps.py
    sudo .venv/bin/python3 demos/gps.py --port /dev/ttyS1
    sudo .venv/bin/python3 main.py gps
    sudo .venv/bin/python3 main.py gps --port /dev/ttyS1 --no-wait

Pulsa Ctrl+C para salir.
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable al ejecutar este demo directamente.
import _bootstrap  # noqa: F401  (import con efecto lateral)

import argparse
import sys

from sensorio import GPSFix, GPSNeoM8N


# Puerto serie por defecto en Orange Pi 5 Plus con overlay
# `rk3588-uart1-m1` habilitado. UART1 mapea a /dev/ttyS1 porque en el
# árbol de dispositivos `serial1 = /serial@feb40000` = UART1.
PUERTO_POR_DEFECTO = "/dev/ttyS1"

# Baudrate nativo del NEO-M8N al salir de fábrica. No lo cambies salvo
# que hayas reconfigurado el módulo con u-center y persistido el cambio.
BAUDRATE_POR_DEFECTO = 9600

# Tiempo máximo total para esperar el primer fix al arrancar el demo.
# 90 s cubre holgadamente un cold start en exterior (típicamente ~26 s).
TIMEOUT_PRIMER_FIX_S = 5

# Tiempo por iteración de refresco tras el primer fix. El módulo emite
# un ciclo NMEA a 1 Hz, así que 1.5 s garantiza ver al menos uno completo.
TIMEOUT_REFRESCO_S = 1.5


def parse_args() -> argparse.Namespace:
    """Parsea la línea de comandos del demo."""
    parser = argparse.ArgumentParser(
        description="Demo del GPS GY-GPSV3-NEO: lectura en vivo por UART.",
    )
    parser.add_argument(
        "--port",
        default=PUERTO_POR_DEFECTO,
        help=f"Puerto serie del módulo GPS (por defecto: {PUERTO_POR_DEFECTO}).",
    )
    parser.add_argument(
        "--baudrate",
        type=int,
        default=BAUDRATE_POR_DEFECTO,
        help=f"Velocidad en bps (por defecto: {BAUDRATE_POR_DEFECTO}).",
    )
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="No esperar al primer fix antes de empezar a imprimir.",
    )
    parser.add_argument(
        "--max-sats",
        type=int,
        default=6,
        help="Número máximo de satélites a mostrar en la tabla (por defecto: 6).",
    )
    return parser.parse_args()


def formatear_timestamp(fix: GPSFix) -> str:
    """Formatea el timestamp UTC o devuelve '—' si no hay."""
    if fix.timestamp_utc is None:
        return "—"
    # Formato HH:MM:SS sin fecha (cabe en la línea principal).
    return fix.timestamp_utc.strftime("%H:%M:%S UTC")


def formatear_posicion(valor: float | None, unidad: str = "°") -> str:
    """Formatea una coordenada (lat/lon) con 6 decimales o '—'."""
    if valor is None:
        return "—"
    # 6 decimales ≈ 11 cm de precisión en el ecuador, suficiente para GPS.
    return f"{valor:+11.6f}{unidad}"


def formatear_altitud(valor: float | None) -> str:
    """Formatea la altitud con 1 decimal o '—'."""
    if valor is None:
        return "—"
    return f"{valor:7.1f} m"


def formatear_numero(valor: float | None, fmt: str = "{:5.1f}") -> str:
    """Formatea un número flotante con fmt, o '—' si es None."""
    if valor is None:
        return "—"
    return fmt.format(valor)


def imprimir_fix(fix: GPSFix, max_sats: int) -> None:
    """Imprime un snapshot completo en formato multi-línea legible."""
    # Separador visual entre iteraciones para que no se confundan.
    print("─" * 78)

    # Línea 1: tiempo + posición + altitud.
    print(
        f"[{formatear_timestamp(fix)}]"
        f"  LAT: {formatear_posicion(fix.latitude_deg)}"
        f"   LON: {formatear_posicion(fix.longitude_deg)}"
        f"   ALT: {formatear_altitud(fix.altitude_m)}"
    )

    # Línea 2: calidad del fix + satélites + DOPs.
    sats_vistos = fix.satellites_in_view_count
    sats_usados = fix.satellites_used if fix.satellites_used is not None else "—"
    print(
        f"  FIX: {fix.fix_type:>5} ({fix.fix_quality_label})"
        f"   SATS: {sats_usados}/{sats_vistos} (usados/vistos)"
        f"   HDOP: {formatear_numero(fix.hdop, '{:4.1f}')}"
        f"   VDOP: {formatear_numero(fix.vdop, '{:4.1f}')}"
        f"   PDOP: {formatear_numero(fix.pdop, '{:4.1f}')}"
    )

    # Línea 3: movimiento.
    print(
        f"  VEL: {formatear_numero(fix.speed_kmh, '{:5.1f}')} km/h"
        f"   ({formatear_numero(fix.speed_knots, '{:5.1f}')} nudos)"
        f"   RUMBO: {formatear_numero(fix.course_deg, '{:5.1f}')}°"
    )

    # Tabla compacta de satélites (los `max_sats` con mejor SNR).
    if fix.satellites_in_view:
        # Ordenamos por SNR descendente; los satélites sin SNR van al final.
        orden = sorted(
            fix.satellites_in_view,
            key=lambda s: (s.snr_db is None, -(s.snr_db or 0)),
        )
        visibles = orden[:max_sats]
        print(f"  Satélites (top {len(visibles)} por SNR):")
        for sat in visibles:
            snr = formatear_numero(sat.snr_db, "{:4.1f}")
            elev = formatear_numero(sat.elevation_deg, "{:4.1f}")
            azim = formatear_numero(sat.azimuth_deg, "{:5.1f}")
            print(
                f"    PRN {sat.prn:3d} [{sat.system:9s}]"
                f"  elev {elev}°  azim {azim}°  SNR {snr} dB-Hz"
            )


def main() -> None:
    """Punto de entrada del demo."""
    args = parse_args()

    print(f"Abriendo {args.port} @ {args.baudrate} bps...")
    try:
        # `with` garantiza que el puerto se cierre al salir incluso si
        # hay una excepción dentro del bloque.
        with GPSNeoM8N(port=args.port, baudrate=args.baudrate) as gps:
            print(f"Puerto abierto. Driver: {gps.name}")

            # Fase 1: esperar al primer fix válido (opcional con --no-wait).
            if not args.no_wait:
                print(
                    f"Esperando primer fix (timeout {TIMEOUT_PRIMER_FIX_S:.0f}s). "
                    "Asegúrate de que la antena tiene vista al cielo.\n"
                )
                fix = gps.read_until_fix(timeout_s=TIMEOUT_PRIMER_FIX_S)
                if fix.has_fix:
                    print(f"¡Fix conseguido! Tipo: {fix.fix_type} ({fix.fix_quality_label})")
                else:
                    # Seguimos adelante con lo que haya — el usuario
                    # verá datos parciales (p. ej. satélites sin fix).
                    print(
                        "Timeout sin fix. Mostrando datos parciales. Revisa antena, "
                        "alimentación, pines TX/RX y overlay UART1."
                    )

            # Fase 2: bucle de refresco. Imprimimos el snapshot actual
            # cada vez que pasan ~1.5 s (un ciclo NMEA completo).
            print("\nBucle de lectura. Ctrl+C para salir.\n")
            while True:
                fix = gps.read(timeout_s=TIMEOUT_REFRESCO_S)
                imprimir_fix(fix, max_sats=args.max_sats)

    except KeyboardInterrupt:
        # Ctrl+C: salida limpia. El `with` ya llama a close().
        print("\nCerrando GPS...")
    except FileNotFoundError:
        # El puerto no existe: probablemente el overlay UART1 no está
        # habilitado o el usuario pasó un `--port` incorrecto.
        print(
            f"\nERROR: el puerto {args.port} no existe.\n"
            "  ¿Has habilitado el overlay rk3588-uart1-m1 en "
            "/boot/armbianEnv.txt y reiniciado?\n"
            "  Revisa /dev/ttyS* para ver qué puertos están disponibles."
        )
        sys.exit(1)
    except PermissionError:
        # El puerto existe pero el usuario actual no puede abrirlo.
        print(
            f"\nERROR: sin permisos para abrir {args.port}.\n"
            "  Ejecuta el demo con `sudo` o añade tu usuario al grupo `dialout`."
        )
        sys.exit(1)


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente. main.py ya invoca main() dinámicamente.
if __name__ == "__main__":
    main()
