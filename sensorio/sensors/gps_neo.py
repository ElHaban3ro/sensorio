"""Driver para módulo GPS GY-GPSV3-NEO (u-blox NEO-M8N).

El GY-GPSV3-NEO es un breakout chino basado en el chip u-blox NEO-M8N,
un receptor GNSS concurrente que recibe a la vez señales de varias
constelaciones:

  - GPS       (Estados Unidos)
  - GLONASS   (Rusia)
  - Galileo   (Unión Europea)
  - BeiDou    (China)

Características clave:
  - Salida de datos: UART asíncrona 3.3 V, 9600 bps por defecto (8N1).
  - Alimentación: 3.3 V o 5 V (lleva LDO a bordo).
  - Protocolo: NMEA 0183 en ASCII (sentencias $GPGGA, $GPRMC, $GPGSA,
    $GPGSV, $GPVTG, $GPGLL y sus equivalentes para otros talkers).
  - Tasa de refresco por defecto: 1 Hz.

Uso típico (ver README.md sección "GY-GPSV3-NEO (GPS)" para cableado):

    from sensorio import GPSNeoM8N

    with GPSNeoM8N(port="/dev/ttyS1") as gps:
        fix = gps.read_until_fix(timeout_s=60.0)
        if fix.has_fix:
            print(f"{fix.latitude_deg:.6f}, {fix.longitude_deg:.6f}")
            print(f"Altitud: {fix.altitude_m} m")
            print(f"Satélites usados: {fix.satellites_used}")

El driver no usa GPIO — el módulo se comunica por UART hardware del
SoC, que en la Orange Pi 5 Plus se habilita cargando el overlay
`rk3588-uart1-m1` y aparece como `/dev/ttyS1`.
"""

# `from __future__ import annotations` hace que las anotaciones de tipo
# se evalúen "perezosamente". Así podemos usar `X | None` incluso en
# Python 3.10 sin romper en tiempo de importación.
from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterator

# pyserial: abstrae los puertos serie (/dev/ttyS*, /dev/ttyUSB*, etc.).
# Se importa como `serial`, no como `pyserial` (convención histórica del paquete).
import serial

# pynmea2: parser robusto de sentencias NMEA 0183 con validación de checksum.
import pynmea2

# Clase base de la librería. Nos da __enter__/__exit__ gratis para `with`.
from sensorio.sensors.base import Sensor


# ---------------------------------------------------------------------------
# Tablas de traducción de campos NMEA a etiquetas humanas en español.
# ---------------------------------------------------------------------------

# El "talker ID" son las dos letras que aparecen justo después del '$' y
# antes del tipo de sentencia en NMEA. Identifican qué sistema GNSS o
# combinación de sistemas produjo la sentencia. El NEO-M8N mezcla varios:
_TALKER_TO_SYSTEM: dict[str, str] = {
    "GP": "GPS",         # GPS (Estados Unidos)
    "GL": "GLONASS",     # GLONASS (Rusia)
    "GA": "Galileo",     # Galileo (Unión Europea)
    "GB": "BeiDou",      # BeiDou (China) — talker moderno
    "BD": "BeiDou",      # BeiDou — talker legacy (algunos receptores)
    "GN": "Multi-GNSS",  # Fix combinado de varias constelaciones
    "QZ": "QZSS",        # QZSS (Japón), raramente visible en Europa
}

# Campo 6 de $xxGGA: indicador numérico de la calidad del fix. Valores
# estándar NMEA 0183 (un receptor corriente solo usa 0, 1 y quizá 2).
_FIX_QUALITY_LABELS: dict[int, str] = {
    0: "sin_fix",       # Posición inválida o no disponible
    1: "gps",           # Fix GPS estándar (Standard Positioning Service)
    2: "dgps",          # Fix diferencial (DGPS, correcciones terrestres)
    3: "pps",           # Modo PPS (Precise Positioning Service, militar)
    4: "rtk_fijo",      # RTK con ambigüedad de fase resuelta (precisión cm)
    5: "rtk_flotante",  # RTK con ambigüedad flotante (precisión ~10 cm)
    6: "estimado",      # "Dead reckoning" — sin señal real, estimación
    7: "manual",        # Modo manual (coordenadas fijas introducidas)
    8: "simulacion",    # Modo simulación
}

# Campo 2 de $xxGSA: tipo de fix geométrico.
_FIX_TYPE_LABELS: dict[int, str] = {
    1: "no_fix",  # No hay solución de posición
    2: "2D",      # Solución 2D: latitud y longitud válidas, altitud no fiable
    3: "3D",      # Solución 3D: latitud, longitud y altitud válidas
}


# ---------------------------------------------------------------------------
# Estructuras de datos públicas devueltas por el driver.
# ---------------------------------------------------------------------------

@dataclass
class SatelliteInView:
    """Información de un satélite visible para el receptor.

    Atributos:
        prn: Identificador del satélite (Pseudo-Random Noise number).
        elevation_deg: Elevación sobre el horizonte, 0..90° (o None).
        azimuth_deg: Azimut desde el norte verdadero, 0..360° (o None).
        snr_db: Relación señal/ruido (C/N0) en dB-Hz. Referencia rápida:
            0..20   → señal muy débil, probablemente no usable.
            20..35  → señal normal, útil para la solución.
            35..50  → señal fuerte, cielo despejado directo al satélite.
            None    → el satélite se ve pero no llega señal medible.
        system: Sistema GNSS al que pertenece ("GPS", "GLONASS", ...).
    """

    prn: int
    elevation_deg: float | None
    azimuth_deg: float | None
    snr_db: float | None
    system: str


@dataclass
class GPSFix:
    """Snapshot del estado más reciente del receptor GPS.

    Todos los campos son opcionales porque al arrancar el módulo,
    antes de conseguir fix, no hay datos fiables. Los campos van
    rellenándose a medida que llegan sentencias NMEA.

    Consulta `.has_fix` y `.has_3d_fix` para saber si el snapshot es
    suficientemente bueno para tu caso de uso antes de leer los campos.
    """

    # --- Tiempo ---
    # Timestamp completo (fecha + hora UTC). Requiere haber visto al
    # menos una $xxRMC (que trae fecha), no basta con $xxGGA (solo hora).
    timestamp_utc: datetime | None = None

    # --- Posición ---
    # Latitud en grados decimales con signo (+N / -S).
    latitude_deg: float | None = None
    # Longitud en grados decimales con signo (+E / -W).
    longitude_deg: float | None = None
    # Altitud sobre el nivel medio del mar, en metros.
    altitude_m: float | None = None
    # Separación geoide-elipsoide WGS84. Aproximadamente:
    #   altitud_elipsoidal = altitud_m + geoid_separation_m
    geoid_separation_m: float | None = None

    # --- Calidad del fix ---
    # Indicador numérico de calidad (0..8). 0 = sin fix.
    fix_quality: int = 0
    # Etiqueta humana de fix_quality (por ejemplo "gps", "dgps", "sin_fix").
    fix_quality_label: str = "sin_fix"
    # Tipo geométrico de fix: "no_fix", "2D", "3D".
    fix_type: str = "no_fix"
    # Cantidad de satélites usados en la solución activa.
    satellites_used: int | None = None
    # Lista consolidada de satélites visibles (todas las constelaciones).
    # Se rellena al completar un ciclo $xxGSV de cada sistema.
    satellites_in_view: list[SatelliteInView] = field(default_factory=list)
    # HDOP: dilución horizontal de precisión (más bajo = mejor). Típico:
    #   <1 excelente, 1-2 muy bueno, 2-5 bueno, 5-10 moderado, >20 pésimo.
    hdop: float | None = None
    # VDOP: dilución vertical de precisión (ídem).
    vdop: float | None = None
    # PDOP: dilución de posición 3D combinada.
    pdop: float | None = None

    # --- Movimiento ---
    # Velocidad sobre tierra, en nudos (unidad NMEA nativa).
    speed_knots: float | None = None
    # Velocidad sobre tierra, en km/h (conversión: 1 knot = 1.852 km/h).
    speed_kmh: float | None = None
    # Rumbo sobre tierra ("course over ground") en grados verdaderos.
    course_deg: float | None = None

    @property
    def has_fix(self) -> bool:
        """True si el receptor reporta fix válido (`fix_quality > 0`)."""
        return self.fix_quality > 0

    @property
    def has_3d_fix(self) -> bool:
        """True si el fix es 3D (incluye altitud fiable)."""
        return self.fix_type == "3D"

    @property
    def satellites_in_view_count(self) -> int:
        """Número de satélites visibles (no necesariamente usados)."""
        return len(self.satellites_in_view)


# ---------------------------------------------------------------------------
# Driver principal.
# ---------------------------------------------------------------------------

class GPSNeoM8N(Sensor):
    """Driver del módulo GPS GY-GPSV3-NEO (chip u-blox NEO-M8N).

    Abre el puerto UART al que está conectado el módulo, lee sentencias
    NMEA 0183, las parsea incrementalmente y mantiene un snapshot
    actualizado (`GPSFix`) del estado del receptor.

    El driver no usa GPIO — solo UART hardware, así que no recibe
    números de pin físico en el constructor, solo la ruta del puerto
    serie. En la Orange Pi 5 Plus, tras habilitar el overlay
    `rk3588-uart1-m1`, el puerto es `/dev/ttyS1`.

    Thread-safety: NO. Este driver está pensado para un solo hilo a la
    vez. Si necesitas acceso concurrente, envuelve las llamadas con un
    `threading.Lock` en el nivel superior.
    """

    # Nombre descriptivo (heredado de Sensor.name) que se usa en logs.
    name = "GY-GPSV3-NEO (u-blox NEO-M8N)"

    # Tipos de sentencia NMEA que el driver sabe parsear. Cualquier otra
    # sentencia (p. ej. sentencias propietarias $PUBX o $PGTOP) se ignora.
    _SUPPORTED_SENTENCES: frozenset[str] = frozenset(
        {"GGA", "RMC", "GSA", "GSV", "VTG", "GLL"}
    )

    def __init__(
        self,
        port: str = "/dev/ttyS1",
        baudrate: int = 9600,
        read_timeout_s: float = 0.5,
    ) -> None:
        """Abre el puerto serie del módulo GPS.

        Argumentos:
            port: ruta del dispositivo UART donde está el módulo. En la
                Orange Pi 5 Plus con el overlay `rk3588-uart1-m1`
                habilitado, es `/dev/ttyS1`.
            baudrate: velocidad del puerto en bps. El NEO-M8N sale de
                fábrica a 9600; solo cámbialo si has reconfigurado el
                módulo con u-center y has persistido el cambio en la
                EEPROM del chip.
            read_timeout_s: timeout interno del `readline()` sobre el
                puerto serie. Solo afecta a la granularidad de los
                reads, no al tiempo total de espera de `read()` o
                `read_until_fix()`. El NEO-M8N emite a 1 Hz, así que
                0.5 s es holgado.

        Lanza:
            serial.SerialException: si el puerto no existe, no hay
                permisos para abrirlo o ya lo está usando otro proceso.
        """
        # Apertura del puerto serie con parámetros estándar 8N1 (8 bits
        # de datos, sin paridad, 1 bit de stop), que es el formato NMEA.
        self._ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=read_timeout_s,
        )

        # Estado interno: snapshot que vamos actualizando con cada
        # sentencia NMEA parseada. `read()` devuelve una copia de esto.
        self._fix = GPSFix()

        # Última fecha UTC vista en una $xxRMC. $xxGGA solo trae hora;
        # para componer un datetime completo necesitamos casar ambas.
        self._last_date: datetime | None = None

        # Acumulador de satélites por talker para las sentencias $xxGSV.
        # Cada ciclo GSV ocupa varias sentencias consecutivas (hasta 4
        # satélites por sentencia); aquí guardamos la lista en
        # construcción por cada sistema GNSS hasta completar el ciclo.
        #   key = talker ("GP", "GL", "GA", "GB", ...)
        #   value = lista de SatelliteInView acumulados este ciclo.
        self._gsv_accumulator: dict[str, list[SatelliteInView]] = {}

    # -----------------------------------------------------------------
    # Parseo de sentencias NMEA — un método privado por tipo.
    # -----------------------------------------------------------------

    def _parse_line(self, line: str) -> None:
        """Parsea una línea NMEA y actualiza el estado interno.

        Silenciosamente ignora:
          - líneas vacías o que no empiezan por '$' (ruido inicial)
          - sentencias con checksum inválido (pynmea2 lo valida)
          - sentencias con formato corrupto (pynmea2.ParseError)
          - sentencias cuyo tipo no está en `_SUPPORTED_SENTENCES`
        """
        # Descartamos rápido las líneas sin prefijo NMEA.
        if not line or not line.startswith("$"):
            return

        try:
            # `check=True` valida el checksum XOR del final de la sentencia.
            # Si falla, pynmea2 lanza ChecksumError (subclase de ParseError).
            msg = pynmea2.parse(line, check=True)
        except pynmea2.ParseError:
            # Sentencia corrupta: la saltamos. Es normal al encender el
            # módulo mientras el stream se sincroniza, o con ruido UART.
            return

        # El atributo `sentence_type` son las 3 letras finales (GGA, RMC…).
        sentence_type = msg.sentence_type
        if sentence_type not in self._SUPPORTED_SENTENCES:
            return

        # El "talker" son las 2 primeras letras (GP, GL, GN, GB, ...) e
        # indica qué sistema GNSS (o combinación) emitió la sentencia.
        talker = msg.talker

        # Despachamos al handler específico de cada tipo.
        if sentence_type == "GGA":
            self._update_from_gga(msg)
        elif sentence_type == "RMC":
            self._update_from_rmc(msg)
        elif sentence_type == "GSA":
            self._update_from_gsa(msg)
        elif sentence_type == "GSV":
            self._update_from_gsv(msg, talker)
        elif sentence_type == "VTG":
            self._update_from_vtg(msg)
        elif sentence_type == "GLL":
            self._update_from_gll(msg)

    def _update_from_gga(self, msg) -> None:
        """Actualiza posición, altitud y calidad de fix desde $xxGGA.

        GGA (Global Positioning System Fix Data) es la sentencia más
        importante: trae latitud, longitud, altitud, calidad del fix,
        número de satélites usados y HDOP. No trae fecha, solo hora.
        """
        # pynmea2 convierte automáticamente lat/lon a grados decimales
        # con signo (positivo N/E, negativo S/W). Si no hay fix, los
        # campos llegan vacíos y `msg.latitude` devuelve 0.0 — por eso
        # comprobamos los strings crudos para evitar guardar (0, 0).
        if msg.lat and msg.lon:
            self._fix.latitude_deg = float(msg.latitude)
            self._fix.longitude_deg = float(msg.longitude)

        # Altitud sobre nivel del mar en metros (campo 9 de GGA).
        self._fix.altitude_m = _safe_float(msg.altitude)

        # Separación geoidal en metros (campo 11 de GGA).
        self._fix.geoid_separation_m = _safe_float(msg.geo_sep)

        # Calidad del fix (0..8). Si el campo viene vacío lo tratamos como 0.
        q = _safe_int(msg.gps_qual, default=0)
        self._fix.fix_quality = q
        self._fix.fix_quality_label = _FIX_QUALITY_LABELS.get(q, "desconocido")

        # Satélites usados en la solución (campo 7 de GGA).
        self._fix.satellites_used = _safe_int(msg.num_sats)

        # HDOP (campo 8 de GGA).
        self._fix.hdop = _safe_float(msg.horizontal_dil)

        # Si ya vimos fecha en un RMC previo, componemos timestamp
        # completo. Si no, dejamos el campo como esté (lo rellenará el
        # próximo RMC).
        if msg.timestamp and self._last_date:
            self._fix.timestamp_utc = datetime.combine(
                self._last_date.date(),
                msg.timestamp,
                tzinfo=timezone.utc,
            )

    def _update_from_rmc(self, msg) -> None:
        """Actualiza fecha, posición, velocidad y rumbo desde $xxRMC.

        RMC (Recommended Minimum Specific GNSS Data) es la segunda
        sentencia fundamental: trae fecha + hora UTC, posición,
        velocidad en nudos y rumbo. Solo es fiable cuando `status='A'`
        (activo/válido); con `status='V'` el receptor avisa de que los
        datos son solo una estimación.
        """
        # Fecha + hora completas → datetime con zona UTC.
        if msg.datestamp and msg.timestamp:
            dt = datetime.combine(
                msg.datestamp,
                msg.timestamp,
                tzinfo=timezone.utc,
            )
            self._fix.timestamp_utc = dt
            # Guardamos la fecha para poder componer timestamps desde
            # GGA, que solo trae hora.
            self._last_date = dt

        # Posición: solo actualizar si el receptor marca el dato como
        # válido ('A' = Active) y los campos no están vacíos.
        if msg.status == "A" and msg.lat and msg.lon:
            self._fix.latitude_deg = float(msg.latitude)
            self._fix.longitude_deg = float(msg.longitude)

        # Velocidad en nudos. 1 nudo = 1.852 km/h (definición exacta,
        # se deriva de la milla náutica = 1852 m).
        kn = _safe_float(msg.spd_over_grnd)
        if kn is not None:
            self._fix.speed_knots = kn
            self._fix.speed_kmh = kn * 1.852

        # Rumbo verdadero sobre tierra (ignoramos el magnético).
        self._fix.course_deg = _safe_float(msg.true_course)

    def _update_from_gsa(self, msg) -> None:
        """Actualiza tipo de fix y DOPs desde $xxGSA.

        GSA (GNSS DOP and Active Satellites) indica si el fix es 2D/3D
        y trae los tres indicadores de dilución de precisión (PDOP,
        HDOP, VDOP).
        """
        # Campo `mode_fix_type`: '1'=sin fix, '2'=2D, '3'=3D.
        mode = _safe_int(msg.mode_fix_type, default=1)
        self._fix.fix_type = _FIX_TYPE_LABELS.get(mode, "no_fix")

        # Los tres DOPs (pueden venir vacíos si no hay fix).
        self._fix.pdop = _safe_float(getattr(msg, "pdop", None))
        self._fix.hdop = _safe_float(getattr(msg, "hdop", None))
        self._fix.vdop = _safe_float(getattr(msg, "vdop", None))

    def _update_from_gsv(self, msg, talker: str) -> None:
        """Acumula satélites en vista desde $xxGSV.

        GSV (GNSS Satellites in View) describe los satélites visibles
        para un sistema concreto. Como cada sentencia solo cabe hasta
        4 satélites, el receptor envía varias sentencias consecutivas
        cuando hay más: por ejemplo, 12 satélites GPS en vista → 3
        sentencias $GPGSV numeradas 1/3, 2/3 y 3/3.

        Estrategia:
          1) Cuando llega msg_num == 1, reiniciamos el acumulador de
             ese talker (arranca un ciclo nuevo).
          2) Cada sentencia añade hasta 4 satélites al acumulador.
          3) Cuando msg_num == num_messages, el ciclo está completo y
             publicamos la lista consolidada de todos los talkers vistos.
        """
        msg_num = _safe_int(msg.msg_num)
        num_messages = _safe_int(msg.num_messages)
        # Sin estos dos campos la sentencia es inusable, la descartamos.
        if msg_num is None or num_messages is None:
            return

        # Inicio de un nuevo ciclo para este sistema GNSS.
        if msg_num == 1:
            self._gsv_accumulator[talker] = []

        # Extraemos los satélites presentes en esta sentencia. pynmea2
        # expone los 4 slots como atributos con sufijo _1 a _4. Si un
        # slot está vacío (menos de 4 satélites en la última sentencia
        # del ciclo), saltamos ese slot.
        bucket = self._gsv_accumulator.setdefault(talker, [])
        system_name = _TALKER_TO_SYSTEM.get(talker, talker)
        for i in (1, 2, 3, 4):
            prn = _safe_int(getattr(msg, f"sv_prn_num_{i}", ""))
            if prn is None:
                continue
            bucket.append(SatelliteInView(
                prn=prn,
                elevation_deg=_safe_float(getattr(msg, f"elevation_deg_{i}", "")),
                azimuth_deg=_safe_float(getattr(msg, f"azimuth_{i}", "")),
                snr_db=_safe_float(getattr(msg, f"snr_{i}", "")),
                system=system_name,
            ))

        # Al completar el último mensaje del ciclo, publicamos la lista
        # concatenada de todos los sistemas vistos hasta ahora.
        if msg_num == num_messages:
            self._fix.satellites_in_view = [
                sat
                for sats in self._gsv_accumulator.values()
                for sat in sats
            ]

    def _update_from_vtg(self, msg) -> None:
        """Actualiza velocidad y rumbo desde $xxVTG.

        VTG (Course Over Ground and Ground Speed) trae velocidad en
        nudos y km/h ya calculadas, y el rumbo verdadero. Solapa parte
        de la info de RMC pero con mejor precisión decimal. Como VTG
        llega después de RMC en el ciclo del NEO-M8N, sobrescribir los
        campos aquí deja el valor más reciente.
        """
        self._fix.course_deg = _safe_float(getattr(msg, "true_track", None))
        kn = _safe_float(getattr(msg, "spd_over_grnd_kts", None))
        if kn is not None:
            self._fix.speed_knots = kn
        kmph = _safe_float(getattr(msg, "spd_over_grnd_kmph", None))
        if kmph is not None:
            self._fix.speed_kmh = kmph

    def _update_from_gll(self, msg) -> None:
        """Actualiza posición (solo) desde $xxGLL.

        GLL (Geographic Position Latitude/Longitude) es la sentencia
        más simple: solo lat/lon y validez. Útil como respaldo si falta
        GGA o RMC por algún motivo.
        """
        if msg.status == "A" and msg.lat and msg.lon:
            self._fix.latitude_deg = float(msg.latitude)
            self._fix.longitude_deg = float(msg.longitude)

    # -----------------------------------------------------------------
    # API pública.
    # -----------------------------------------------------------------

    def read(self, timeout_s: float = 1.5) -> GPSFix:
        """Lee sentencias durante `timeout_s` y devuelve snapshot actual.

        Lee del puerto serie como máximo `timeout_s` segundos, parseando
        cada sentencia NMEA que llegue y actualizando el estado interno.
        Al acabar devuelve **siempre** una copia del snapshot — incluso
        si aún no hay fix válido (en ese caso `snapshot.has_fix` será
        False y la mayoría de campos serán None).

        El NEO-M8N emite un ciclo completo de sentencias (GGA, RMC, GSA,
        GSV, VTG, GLL) a 1 Hz, así que con `timeout_s=1.5` estás casi
        garantizado de ver un ciclo entero.

        Argumentos:
            timeout_s: tiempo máximo a leer del puerto serie, en segundos.

        Devuelve:
            GPSFix con el estado más reciente del receptor (copia
            defensiva — el llamante puede modificarlo sin efectos).
        """
        # Deadline monotónico: `time.monotonic()` no retrocede nunca
        # (ignora ajustes de hora del sistema), a diferencia de `time.time`.
        deadline = time.monotonic() + timeout_s

        while time.monotonic() < deadline:
            # readline() lee hasta el siguiente '\n' o hasta expirar el
            # timeout interno del puerto (`read_timeout_s` del constructor).
            # Si no llega nada, devuelve b'' y seguimos en bucle.
            raw = self._ser.readline()
            if not raw:
                continue
            # Decodificamos a ASCII con reemplazo: si hay ruido en el
            # UART (bytes corruptos al encender), preferimos un char '?'
            # antes que una excepción que corte el stream.
            line = raw.decode("ascii", errors="replace").strip()
            self._parse_line(line)

        return self._copy_fix()

    def read_until_fix(self, timeout_s: float = 60.0) -> GPSFix:
        """Bloquea hasta obtener un fix válido o expirar el timeout.

        Pensado para el arranque del módulo — el primer fix puede
        tardar:
          - ~26 s con cielo despejado y almanaque en EEPROM (cold start)
          - ~5 s con almanaque reciente (warm start)
          - ~1 s con pila de respaldo y <2h desde el último fix (hot)

        Argumentos:
            timeout_s: tiempo máximo total a esperar, en segundos.

        Devuelve:
            GPSFix con fix válido si se consiguió dentro del timeout, o
            el último snapshot parcial si expiró antes. El llamante
            puede comprobar `.has_fix` para distinguir ambos casos.
        """
        deadline = time.monotonic() + timeout_s

        while time.monotonic() < deadline:
            raw = self._ser.readline()
            if raw:
                line = raw.decode("ascii", errors="replace").strip()
                self._parse_line(line)

            # Salimos en cuanto haya fix — no esperamos al deadline.
            if self._fix.has_fix:
                return self._copy_fix()

        return self._copy_fix()

    def stream(self) -> Iterator[GPSFix]:
        """Generador infinito: un snapshot tras cada sentencia NMEA válida.

        Útil para dashboards o telemetría en tiempo real. Cada iteración
        bloquea hasta que llega una línea NMEA y entonces rinde el
        snapshot actualizado. El consumidor decide cuándo parar
        (`break`) o cuánto procesar.

        Ejemplo:

            for fix in gps.stream():
                if fix.has_3d_fix:
                    print(fix.latitude_deg, fix.longitude_deg)
                    break

        Nota: si quieres un "timeout global" sobre el stream, envuélvelo
        con `itertools.islice` o con tu propio control de tiempo.
        """
        while True:
            raw = self._ser.readline()
            if not raw:
                # readline() expiró su timeout interno sin recibir nada.
                # No rendimos snapshots vacíos; seguimos esperando.
                continue
            line = raw.decode("ascii", errors="replace").strip()
            self._parse_line(line)
            yield self._copy_fix()

    def read_raw_sentence(self) -> str | None:
        """Devuelve la siguiente línea NMEA cruda, o None si hubo timeout.

        Útil para depuración (ver qué está emitiendo el módulo) o para
        loggear el stream bruto en un archivo antes de parsearlo.
        No actualiza el estado interno — es una lectura independiente.
        """
        raw = self._ser.readline()
        if not raw:
            return None
        return raw.decode("ascii", errors="replace").strip()

    def _copy_fix(self) -> GPSFix:
        """Devuelve una copia profunda del snapshot interno.

        Usamos deepcopy porque el campo `satellites_in_view` es una
        lista mutable de dataclasses; una copia superficial compartiría
        esa lista entre llamante y driver, con riesgo de corrupción.
        """
        return copy.deepcopy(self._fix)

    def close(self) -> None:
        """Cierra el puerto serie.

        Se llama automáticamente al salir de un bloque `with`.
        Protegido frente al caso raro de que __init__ fallara antes de
        crear `self._ser`.
        """
        try:
            self._ser.close()
        except AttributeError:
            # self._ser no existe porque __init__ falló antes de abrirlo.
            pass


# ---------------------------------------------------------------------------
# Helpers internos.
# ---------------------------------------------------------------------------

def _safe_float(value) -> float | None:
    """Convierte a float tolerando None, '' y valores no numéricos.

    pynmea2 devuelve strings vacíos para campos ausentes en la sentencia
    (muy frecuente antes del primer fix). Un `float("")` lanza
    ValueError, así que encapsulamos la conversión.
    """
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value, default: int | None = None) -> int | None:
    """Convierte a int tolerando None, '' y valores no numéricos.

    Si `default` se pasa, se devuelve en lugar de None cuando la
    conversión falla. Útil para campos como `gps_qual` donde queremos
    asumir 0 (sin fix) antes que propagar None.
    """
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
