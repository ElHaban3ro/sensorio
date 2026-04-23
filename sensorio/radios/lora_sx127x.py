"""Driver para transceptores LoRa basados en el chip Semtech SX127x.

Compatible con los módulos más comunes:
  - Ai-Thinker Ra-02 (chip SX1278, banda 433 MHz).
  - Ai-Thinker Ra-01 (chip SX1278, banda 433 MHz).
  - Módulos con SX1276 (banda 868/915 MHz) que tengan pinout equivalente.

⚠️ SEGURIDAD — TRANSMISIÓN EN CLARO ⚠️
    Este driver NO cifra ni autentica los payloads. Los bytes que pasas
    a `send()` viajan por el aire TAL CUAL, y cualquiera con un SX127x
    (o un RTL-SDR) configurado con los mismos parámetros (frecuencia, SF,
    BW, sync word) puede leerlos. Los defaults que aplica `begin()` son
    públicos (sync 0x12, SF7/BW125 — los de Arduino), así que el sniffeo
    es trivial — de hecho, `demos/lora_sniff.py` en este mismo proyecto
    los captura en segundos. Si el payload contiene información sensible
    (mensajes personales, comandos de control, identificadores, claves),
    es TU responsabilidad cifrarlo y autenticarlo antes de `send()` y
    verificarlo después de `receive()`. Opciones razonables: AES-GCM o
    ChaCha20-Poly1305 con contador de mensajes para evitar repetición.
    Este driver no hace nada de esto por ti.

El chip se controla por SPI. Esta implementación usa **SPI por software
(bit-banging) vía gpiod** en lugar del bus SPI hardware (`/dev/spidev*`).

Por qué bit-bang en vez de hardware SPI:
  - En Orange Pi 5 Plus con algunas imágenes del OS, los overlays de
    SPI0 registran `/dev/spidev0.0` pero no aplican correctamente el
    pinmux a los pads físicos del header. El driver hardware no
    encuentra al chip aunque el cableado sea correcto.
  - Con bit-banging, los 4 pines de SPI (MOSI, MISO, SCK, NSS) son
    GPIOs normales controlados desde espacio de usuario por gpiod.
    No requiere overlays, no depende del kernel, y funciona en
    cualquier SBC que tenga gpiod.
  - Velocidad: ~10 kHz. Es más lento que el SPI hardware (MHz) pero
    sobra para control LoRa — configuración, lectura y TX/RX puntual
    no son operaciones que necesiten alta velocidad sostenida.

Pines de control auxiliares (iguales que en la versión hardware SPI):
  - RESET (activo en bajo): pulso >100 µs para reiniciar el chip.
  - DIO0: salida de interrupción del chip. En modo TX indica TxDone;
    en modo RX indica RxDone. Lo leemos como GPIO de entrada (polling).

API en dos niveles:
  - Bajo nivel: `read_register` / `write_register` / `version`.
  - Alto nivel: `begin` + `send` + `receive` + setters de parámetros
    (frecuencia, spreading factor, bandwidth, coding rate, potencia, ...).

Uso típico (TX desde la raíz del proyecto, con sudo por acceso a GPIO):

    from sensorio import LoRaSX127x

    with LoRaSX127x(
        mosi_pin=19, miso_pin=21, sck_pin=23, cs_pin=24,
        reset_pin=22, dio0_pin=18,
    ) as radio:
        radio.begin(frequency_hz=433_000_000)
        radio.send(b"Hola LoRa")
"""

import time

# `gpiod` controla los GPIOs por el API moderno del kernel Linux
# (char-device en /dev/gpiochipN). Lo usamos para los 6 pines:
# los 4 del "SPI manual" (MOSI, MISO, SCK, CS) + RESET + DIO0.
import gpiod
from gpiod.line import Direction, Value

# Importamos el resolver de pines y la clase base de radios.
# Imports absolutos para que el módulo funcione tanto ejecutándose
# directamente como importado desde el paquete.
from sensorio.pinout import resolve_pin
from sensorio.radios.base import Radio


# ===================================================================
# Constantes del chip SX127x (hoja de datos Semtech §6.1-6.3)
# ===================================================================

# Cristal de referencia. En los módulos Ra-02/Ra-01 es 32 MHz.
# Se usa para calcular la frecuencia de trabajo a partir del valor
# del registro FRF: freq_hz = FRF * FXOSC / 2^19.
_FXOSC = 32_000_000

# Registros que usa este driver. El chip tiene dos bancos (FSK/LoRa);
# estos valores son los del banco LoRa (activo cuando LongRangeMode=1).
_REG_FIFO             = 0x00  # Acceso al FIFO de TX/RX (256 bytes).
_REG_OP_MODE          = 0x01  # Modo del chip (Sleep/Standby/TX/RX/...).
_REG_FRF_MSB          = 0x06  # Frecuencia, byte más significativo.
_REG_FRF_MID          = 0x07  # Frecuencia, byte medio.
_REG_FRF_LSB          = 0x08  # Frecuencia, byte menos significativo.
_REG_PA_CONFIG        = 0x09  # Configuración del amplificador de potencia.
_REG_LNA              = 0x0C  # Ganancia del LNA (amplificador de entrada).
_REG_FIFO_ADDR_PTR    = 0x0D  # Puntero actual en el FIFO.
_REG_FIFO_TX_BASE     = 0x0E  # Dirección base del buffer TX en el FIFO.
_REG_FIFO_RX_BASE     = 0x0F  # Dirección base del buffer RX en el FIFO.
_REG_FIFO_RX_CURRENT  = 0x10  # Dirección del último paquete recibido.
_REG_IRQ_FLAGS        = 0x12  # Flags de interrupción (escribir 1 para limpiar).
_REG_RX_NB_BYTES      = 0x13  # Nº de bytes del último paquete recibido.
_REG_PKT_SNR          = 0x19  # SNR del último paquete recibido.
_REG_PKT_RSSI         = 0x1A  # RSSI del último paquete recibido.
_REG_RSSI_VALUE       = 0x1B  # RSSI INSTANTÁNEO del canal (requiere estar en RX).
_REG_MODEM_CONFIG_1   = 0x1D  # Bandwidth, Coding Rate, cabecera implícita.
_REG_MODEM_CONFIG_2   = 0x1E  # Spreading Factor, CRC on/off, timeout.
_REG_PREAMBLE_MSB     = 0x20  # Longitud del preámbulo, byte alto.
_REG_PREAMBLE_LSB     = 0x21  # Longitud del preámbulo, byte bajo.
_REG_PAYLOAD_LENGTH   = 0x22  # Longitud del payload a transmitir.
_REG_MODEM_CONFIG_3   = 0x26  # LowDataRateOptimize, AgcAutoOn.
_REG_DETECTION_OPT    = 0x31  # DetectionOptimize (distinto para SF6).
_REG_DETECT_THRESHOLD = 0x37  # DetectionThreshold (distinto para SF6).
_REG_SYNC_WORD        = 0x39  # Palabra de sincronización (0x12 privado, 0x34 LoRaWAN).
_REG_DIO_MAPPING_1    = 0x40  # Función de los pines DIO0..DIO3.
_REG_VERSION          = 0x42  # Versión del chip (0x12 para SX1276/77/78/79).

# Valor esperado en RegVersion. Si no coincide, es que el chip no responde
# o no es un SX127x.
_EXPECTED_VERSION = 0x12

# Máscaras del protocolo SPI del SX127x. El MSB de la dirección indica
# si la operación es lectura (0) o escritura (1).
_SPI_READ_MASK = 0x7F
_SPI_WRITE_MASK = 0x80

# Bits del RegOpMode.
_MODE_LONG_RANGE_MODE = 0x80  # bit 7 = 1 → modo LoRa (vs FSK cuando es 0).
_MODE_SLEEP           = 0x00  # El único modo en el que se puede cambiar LongRangeMode.
_MODE_STANDBY         = 0x01
_MODE_TX              = 0x03
_MODE_RX_CONTINUOUS   = 0x05

# Flags de interrupción en RegIrqFlags (0x12). Se limpian escribiendo 1.
# Aquí solo incluimos los que usamos; para otros (RxTimeout, ValidHeader,
# CadDone, CadDetected) consulta el datasheet §4.1.6.
_IRQ_RX_DONE          = 0x40
_IRQ_PAYLOAD_CRC_ERR  = 0x20
_IRQ_TX_DONE          = 0x08

# Mapeo de DIO0 en RegDioMapping1 (bits 7:6). Selecciona qué evento
# activa DIO0 en alto.
_DIO0_RX_DONE  = 0x00
_DIO0_TX_DONE  = 0x40

# Bit PA_BOOST en RegPaConfig. Los módulos Ra-02/Ra-01 rutean la salida
# del PA_BOOST (no del RFO), así que siempre tiene que estar a 1.
_PA_BOOST_BIT = 0x80

# Tabla de bandwidths soportados por el SX127x en modo LoRa (Hz -> código).
# Valores mayores = más ancho de banda = mayor velocidad pero menor alcance.
_BANDWIDTHS = {
      7_800: 0,
     10_400: 1,
     15_600: 2,
     20_800: 3,
     31_250: 4,
     41_700: 5,
     62_500: 6,
    125_000: 7,
    250_000: 8,
    500_000: 9,
}


class LoRaSX127x(Radio):
    """Driver para transceptores LoRa con chip SX127x vía bit-bang SPI.

    Atributos de clase:
        name: nombre descriptivo.
    """

    name = "LoRa SX127x (Ra-02)"

    # -----------------------------------------------------------------
    # Ciclo de vida
    # -----------------------------------------------------------------

    def __init__(
        self,
        mosi_pin: int,
        miso_pin: int,
        sck_pin: int,
        cs_pin: int,
        reset_pin: int,
        dio0_pin: int,
    ) -> None:
        """Inicializa el transceptor y verifica que responde.

        Todos los pines son FÍSICOS del header de 40 pines de la SBC.

        El constructor SOLO hace reset + verifica la versión del chip.
        Para usar el módulo en LoRa TX/RX hay que llamar también a
        `begin(frequency_hz=...)` después. Separar las dos cosas permite
        hacer un "probe" mínimo sin comprometerse a una config concreta.

        Argumentos:
            mosi_pin: pin del header conectado a MOSI del módulo.
            miso_pin: pin del header conectado a MISO del módulo.
            sck_pin:  pin del header conectado a SCK del módulo.
            cs_pin:   pin del header conectado a NSS/CS del módulo.
            reset_pin: pin conectado a RESET del módulo (activo en bajo).
            dio0_pin:  pin conectado a DIO0 del módulo (interrupción).

        Lanza:
            ValueError: si algún pin no es GPIO válido.
            RuntimeError: si el chip no responde con la versión esperada.
        """
        # --- 1) Resolver los pines físicos a (gpiochip, línea) ---------
        # resolve_pin() lanza ValueError si el pin no es GPIO válido.
        mosi_chip, self._mosi_line = resolve_pin(mosi_pin)
        miso_chip, self._miso_line = resolve_pin(miso_pin)
        sck_chip, self._sck_line = resolve_pin(sck_pin)
        cs_chip, self._cs_line = resolve_pin(cs_pin)
        reset_chip, self._reset_line = resolve_pin(reset_pin)
        dio0_chip, self._dio0_line = resolve_pin(dio0_pin)

        # --- 2) Agrupar pines por gpiochip y reservar ------------------
        # gpiod exige que todas las líneas de una misma reserva estén
        # en el mismo /dev/gpiochipN. En la OPi 5 Plus, los 4 pines
        # SPI (19, 21, 23, 24) y RESET (22) viven en chip1; DIO0 (18)
        # está en chip3. Separamos en dos o tres reservas según haga falta.
        spi_chip = mosi_chip
        spi_pins = {
            self._mosi_line: gpiod.LineSettings(
                direction=Direction.OUTPUT,
                output_value=Value.INACTIVE,
            ),
            self._miso_line: gpiod.LineSettings(
                direction=Direction.INPUT,
            ),
            self._sck_line: gpiod.LineSettings(
                direction=Direction.OUTPUT,
                # SPI modo 0: reloj reposa en bajo.
                output_value=Value.INACTIVE,
            ),
            self._cs_line: gpiod.LineSettings(
                direction=Direction.OUTPUT,
                # CS activo en bajo: empezamos alto (chip no seleccionado).
                output_value=Value.ACTIVE,
            ),
        }

        # Los 4 pines SPI han de estar en el mismo chip: si no, bit-bang
        # cruzando chips sería mucho más lento. En OPi 5 Plus se cumple
        # con los pines del header de 40 pines.
        if not (miso_chip == sck_chip == cs_chip == spi_chip):
            raise ValueError(
                f"Los 4 pines SPI (MOSI={mosi_pin}, MISO={miso_pin}, "
                f"SCK={sck_pin}, CS={cs_pin}) deben estar en el mismo "
                f"gpiochip. Están en {mosi_chip}, {miso_chip}, "
                f"{sck_chip}, {cs_chip}."
            )

        # RESET: si coincide con el chip de SPI, lo metemos en la
        # misma reserva (ahorra un ioctl). Si no, reserva aparte.
        if reset_chip == spi_chip:
            spi_pins[self._reset_line] = gpiod.LineSettings(
                direction=Direction.OUTPUT,
                # Arrancamos RESET en alto (chip NO en reset).
                output_value=Value.ACTIVE,
            )
            self._spi_request = gpiod.request_lines(
                spi_chip,
                consumer="lora-sx127x",
                config=spi_pins,
            )
            self._reset_request = self._spi_request  # alias
        else:
            self._spi_request = gpiod.request_lines(
                spi_chip,
                consumer="lora-sx127x-spi",
                config=spi_pins,
            )
            self._reset_request = gpiod.request_lines(
                reset_chip,
                consumer="lora-sx127x-reset",
                config={
                    self._reset_line: gpiod.LineSettings(
                        direction=Direction.OUTPUT,
                        output_value=Value.ACTIVE,
                    ),
                },
            )

        # DIO0 siempre en reserva aparte (en OPi 5 Plus está en chip3).
        self._dio0_request = gpiod.request_lines(
            dio0_chip,
            consumer="lora-sx127x-dio0",
            config={
                self._dio0_line: gpiod.LineSettings(
                    direction=Direction.INPUT,
                ),
            },
        )

        # Recordamos la última frecuencia configurada para poder decidir
        # el offset correcto al interpretar el RSSI instantáneo (-164 dBm
        # para banda baja <525 MHz, -157 dBm para banda alta). Se
        # inicializa a 433 MHz por ser el default del Ra-02; el primer
        # `set_frequency` o `begin` lo sobrescribirá.
        self._frequency_hz = 433_000_000

        # --- 3) Reset hardware del chip --------------------------------
        self._hardware_reset()

        # --- 4) Verificar que el chip responde -------------------------
        version = self.version()
        if version != _EXPECTED_VERSION:
            self.close()
            raise RuntimeError(
                f"El chip SX127x no responde. Esperado 0x{_EXPECTED_VERSION:02X}, "
                f"leído 0x{version:02X}. Verifica cableado, alimentación y "
                f"soldaduras del módulo."
            )

    def _hardware_reset(self) -> None:
        """Aplica un pulso de reset hardware al chip.

        Datasheet SX1278:
          - Pulso RESET activo-bajo >= 100 µs.
          - Tiempo de estabilización posterior >= 5 ms.

        Usamos márgenes generosos (1 ms de pulso, 10 ms de espera).
        """
        self._reset_request.set_value(self._reset_line, Value.INACTIVE)
        time.sleep(0.001)
        self._reset_request.set_value(self._reset_line, Value.ACTIVE)
        time.sleep(0.010)

    def close(self) -> None:
        """Libera los pines GPIO reservados.

        Se llama automáticamente al salir de `with ... as radio:`,
        o manualmente si no se usó `with`.
        """
        # Reserva principal (SPI + posiblemente RESET).
        try:
            self._spi_request.release()
        except AttributeError:
            pass

        # RESET si es reserva separada (chip distinto de SPI).
        reset_req = getattr(self, "_reset_request", None)
        spi_req = getattr(self, "_spi_request", None)
        if reset_req is not None and reset_req is not spi_req:
            try:
                reset_req.release()
            except Exception:
                pass

        # DIO0 siempre en reserva aparte.
        try:
            self._dio0_request.release()
        except AttributeError:
            pass

    # -----------------------------------------------------------------
    # Comunicación SPI por bit-bang
    # -----------------------------------------------------------------

    def _spi_transfer(self, data_out: list[int]) -> list[int]:
        """Transfiere bytes por SPI bit-bang (modo 0, MSB-first).

        Activa CS antes, envía cada byte bit a bit, lee MISO en el flanco
        de subida del reloj, y desactiva CS al terminar.
        """
        # Nombres locales por legibilidad y rapidez (evita lookups).
        req = self._spi_request
        mosi = self._mosi_line
        miso = self._miso_line
        sck = self._sck_line
        cs = self._cs_line
        HIGH = Value.ACTIVE
        LOW = Value.INACTIVE

        # Activar CS (bajar): chip seleccionado.
        req.set_value(cs, LOW)

        data_in: list[int] = []
        for byte_out in data_out:
            byte_in = 0
            for bit_index in range(7, -1, -1):
                # 1) Poner MOSI con el bit a enviar.
                bit_val = (byte_out >> bit_index) & 1
                req.set_value(mosi, HIGH if bit_val else LOW)
                # 2) Flanco de subida del reloj (slave muestrea MOSI).
                req.set_value(sck, HIGH)
                # 3) Leer MISO (master muestrea respuesta).
                if req.get_value(miso) == HIGH:
                    byte_in |= (1 << bit_index)
                # 4) Flanco de bajada del reloj (slave prepara siguiente).
                req.set_value(sck, LOW)
            data_in.append(byte_in)

        # Desactivar CS (subir): chip deseleccionado.
        req.set_value(cs, HIGH)
        return data_in

    def read_register(self, address: int) -> int:
        """Lee un registro del chip por SPI.

        Protocolo SX127x para lectura:
          1. Dirección con MSB a 0 (0x00..0x7F).
          2. Byte dummy (0x00) durante el cual el chip emite el valor.
        """
        response = self._spi_transfer([address & _SPI_READ_MASK, 0x00])
        return response[1]

    def write_register(self, address: int, value: int) -> None:
        """Escribe un valor en un registro del chip por SPI.

        Protocolo SX127x para escritura:
          1. Dirección con MSB a 1 (0x80..0xFF).
          2. Byte de valor.
        """
        self._spi_transfer([address | _SPI_WRITE_MASK, value & 0xFF])

    def version(self) -> int:
        """Devuelve el valor del registro de versión (0x42).

        Los SX1276/77/78/79 devuelven 0x12. Útil como prueba de vida
        tras cablear el módulo.
        """
        return self.read_register(_REG_VERSION)

    # -----------------------------------------------------------------
    # Configuración del modo LoRa
    # -----------------------------------------------------------------

    def begin(self, frequency_hz: int = 433_000_000) -> None:
        """Pone el chip en modo LoRa con valores por defecto razonables.

        Debe llamarse antes del primer `send()` o `receive()`.

        Argumentos:
            frequency_hz: frecuencia portadora en Hz. Para Ra-02 (433 MHz)
                el valor típico es 433_000_000. Para SX1276 europeo usa
                868_000_000; para americano/asiático 915_000_000.

        Defaults aplicados (compatibles con la librería "LoRa" de
        Sandeep Mistry para Arduino, lo que permite hablar con un
        segundo dispositivo común):
            - Bandwidth: 125 kHz
            - Spreading factor: 7
            - Coding rate: 4/5
            - Preamble: 8 símbolos
            - Sync word: 0x12 (red privada; 0x34 sería LoRaWAN)
            - Potencia TX: +17 dBm (máximo vía PA_BOOST)
            - CRC del payload: activado
            - LNA boost: activado (mejor RX)
            - AGC auto: activado
        """
        # Para cambiar LongRangeMode (FSK <-> LoRa) hay que pasar primero
        # por sleep; desde standby LoRa dejamos el chip listo.
        self.set_sleep()
        self.set_standby()

        # Frecuencia.
        self.set_frequency(frequency_hz)

        # Base del FIFO: usamos los 256 bytes enteros para TX y RX,
        # apuntando los dos punteros al 0x00. Como no hacemos full-duplex
        # no hay colisión.
        self.write_register(_REG_FIFO_TX_BASE, 0x00)
        self.write_register(_REG_FIFO_RX_BASE, 0x00)

        # LNA a ganancia máxima (G1) con BOOST activo. Registro RegLna:
        # bits 7:5 = LnaGain (001 = G1 max), bit 0 = LnaBoostHf on.
        self.write_register(_REG_LNA, 0x23)

        # AGC automático activo: el chip ajusta la ganancia del LNA solo
        # según la fuerza de la señal.
        self.write_register(_REG_MODEM_CONFIG_3, 0x04)

        # CRC del payload activo: garantiza detectar paquetes corruptos.
        # Bit 2 de RegModemConfig2.
        cfg2 = self.read_register(_REG_MODEM_CONFIG_2)
        self.write_register(_REG_MODEM_CONFIG_2, cfg2 | 0x04)

        # Parámetros de modulación. Orden importante: set_spreading_factor
        # ajusta también DetectionOptimize/Threshold según SF.
        self.set_bandwidth(125_000)
        self.set_coding_rate(5)
        self.set_preamble_length(8)
        self.set_sync_word(0x12)
        self.set_spreading_factor(7)

        # Potencia de salida máxima vía PA_BOOST (Ra-02 solo usa PA_BOOST).
        self.set_tx_power(17)

    def _set_op_mode(self, mode_bits: int) -> None:
        """Escribe RegOpMode manteniendo LongRangeMode=1 (modo LoRa)."""
        # Siempre combinamos con _MODE_LONG_RANGE_MODE para no caer por
        # error a FSK (que es el default al resetear).
        self.write_register(_REG_OP_MODE, _MODE_LONG_RANGE_MODE | mode_bits)

    def set_sleep(self) -> None:
        """Pone el chip en modo Sleep (mínimo consumo, config conservada)."""
        self._set_op_mode(_MODE_SLEEP)

    def set_standby(self) -> None:
        """Pone el chip en modo Standby (config LoRa aplicada, listo)."""
        self._set_op_mode(_MODE_STANDBY)

    def set_frequency(self, freq_hz: int) -> None:
        """Configura la frecuencia portadora en Hz.

        Relación del datasheet:
            freq_hz = FRF * FXOSC / 2^19
        De donde:
            FRF = freq_hz * 2^19 / FXOSC

        Se escribe FRF como 3 bytes big-endian en RegFrfMsb/Mid/Lsb.

        Ojo: para que el chip acepte el cambio de FRF limpiamente conviene
        estar en Sleep o Standby antes; en RX el cambio también se toma,
        pero la salida del PLL tarda un poco en asentarse (ms).
        """
        # Desplazamiento de bits equivale a multiplicar por 2^19.
        frf = (freq_hz << 19) // _FXOSC
        # Cada registro guarda un byte de los 24 bits totales.
        self.write_register(_REG_FRF_MSB, (frf >> 16) & 0xFF)
        self.write_register(_REG_FRF_MID, (frf >> 8)  & 0xFF)
        self.write_register(_REG_FRF_LSB,  frf        & 0xFF)
        # Guardamos el valor configurado para decidir después el offset
        # correcto al interpretar el RSSI instantáneo (LF vs HF).
        self._frequency_hz = freq_hz

    def set_spreading_factor(self, sf: int) -> None:
        """Configura el spreading factor (7..12).

        SF mayor = paquetes más largos en el aire, más alcance,
        más resistencia al ruido, pero menor throughput. Para datos
        cortos y poca distancia suele bastar SF7.
        """
        if not 7 <= sf <= 12:
            raise ValueError(f"Spreading factor debe estar entre 7 y 12, recibido {sf}")

        # Para SF6 (no soportado aquí) hay que ajustar DetectionOptimize
        # y DetectionThreshold. Para SF7..12 valen los valores estándar.
        self.write_register(_REG_DETECTION_OPT, 0xC3)
        self.write_register(_REG_DETECT_THRESHOLD, 0x0A)

        # RegModemConfig2 bits 7:4 = SF.
        cfg2 = self.read_register(_REG_MODEM_CONFIG_2)
        cfg2 = (cfg2 & 0x0F) | ((sf & 0x0F) << 4)
        self.write_register(_REG_MODEM_CONFIG_2, cfg2)

        # LowDataRateOptimize: obligatorio para SF11 y SF12 con BW125,
        # opcional pero recomendado si Tsym > 16 ms. Lo activamos a partir
        # de SF11 sin comprobar BW exacto (conservador).
        cfg3 = self.read_register(_REG_MODEM_CONFIG_3)
        if sf >= 11:
            cfg3 |= 0x08
        else:
            cfg3 &= ~0x08
        self.write_register(_REG_MODEM_CONFIG_3, cfg3)

    def set_bandwidth(self, bw_hz: int) -> None:
        """Configura el ancho de banda en Hz (valor exacto de una tabla).

        Valores válidos: 7_800, 10_400, 15_600, 20_800, 31_250, 41_700,
        62_500, 125_000, 250_000, 500_000. El más común (y default) es
        125_000.
        """
        if bw_hz not in _BANDWIDTHS:
            raise ValueError(
                f"Bandwidth {bw_hz} Hz no soportado. Válidos: "
                f"{sorted(_BANDWIDTHS.keys())}"
            )
        # RegModemConfig1 bits 7:4 = BW.
        bw_code = _BANDWIDTHS[bw_hz]
        cfg1 = self.read_register(_REG_MODEM_CONFIG_1)
        cfg1 = (cfg1 & 0x0F) | (bw_code << 4)
        self.write_register(_REG_MODEM_CONFIG_1, cfg1)

    def set_coding_rate(self, denominator: int) -> None:
        """Configura el Coding Rate como 4/denominator (5..8).

        4/5 (más throughput, menos robusto) ↔ 4/8 (más robusto, menor
        throughput). El default LoRa es 4/5.
        """
        if not 5 <= denominator <= 8:
            raise ValueError(
                f"Coding rate denom debe estar entre 5 y 8, recibido {denominator}"
            )
        # RegModemConfig1 bits 3:1 = CR (valores 1..4 → 4/5..4/8).
        cr_code = denominator - 4
        cfg1 = self.read_register(_REG_MODEM_CONFIG_1)
        cfg1 = (cfg1 & 0xF1) | (cr_code << 1)
        self.write_register(_REG_MODEM_CONFIG_1, cfg1)

    def set_preamble_length(self, length: int) -> None:
        """Configura la longitud del preámbulo en símbolos (típico 8)."""
        self.write_register(_REG_PREAMBLE_MSB, (length >> 8) & 0xFF)
        self.write_register(_REG_PREAMBLE_LSB, length & 0xFF)

    def set_sync_word(self, sync_word: int) -> None:
        """Configura la palabra de sincronización (byte).

        0x12 = red privada (default). 0x34 = LoRaWAN. Dispositivos que
        usan sync words distintos no se oyen entre sí, aunque estén en
        la misma frecuencia.
        """
        self.write_register(_REG_SYNC_WORD, sync_word & 0xFF)

    def set_tx_power(self, dbm: int) -> None:
        """Configura la potencia de transmisión en dBm (2..17) usando PA_BOOST.

        Los módulos Ra-02/Ra-01 siempre rutean la salida por el pin
        PA_BOOST (no por RFO), por eso no exponemos el modo RFO.
        """
        if not 2 <= dbm <= 17:
            raise ValueError(f"Potencia TX debe estar entre 2 y 17 dBm, recibido {dbm}")
        # En modo PA_BOOST: output_power (bits 3:0) = dBm - 2, rango 0..15.
        # MaxPower (bits 6:4) lo dejamos a 7 (sin limitar).
        output_power = dbm - 2
        self.write_register(_REG_PA_CONFIG, _PA_BOOST_BIT | 0x70 | (output_power & 0x0F))

    # -----------------------------------------------------------------
    # Transmisión y recepción de paquetes
    # -----------------------------------------------------------------

    def send(self, data: bytes, timeout_s: float = 5.0) -> None:
        """Transmite un paquete LoRa y bloquea hasta que termine.

        ⚠️ SEGURIDAD: los bytes se transmiten EN CLARO. Cualquier receptor
        con los mismos parámetros de modulación puede leerlos. Si el
        payload contiene información sensible, cifralo y autentícalo TÚ
        antes de llamar a `send()` (p. ej. AES-GCM o ChaCha20-Poly1305
        con contador anti-replay). Este método no lo hace por ti.

        Argumentos:
            data: bytes a enviar (1..255 bytes). Idealmente ya cifrados.
            timeout_s: tiempo máximo de espera por la señal TxDone antes
                de considerar que algo fue mal. 5 s sobran para SF7..SF10;
                con SF11/12 y payloads largos puede hacer falta más.

        Lanza:
            ValueError: si `data` está vacío o supera 255 bytes.
            TimeoutError: si no llega TxDone dentro de `timeout_s`.
        """
        if not data:
            raise ValueError("No se puede enviar un paquete vacío")
        if len(data) > 255:
            raise ValueError(f"Payload máximo 255 bytes, recibido {len(data)}")

        # Parar cualquier actividad previa (modo estándar antes de configurar).
        self.set_standby()

        # Configurar DIO0 para que dispare en TxDone.
        # Mantenemos los bits bajos intactos por si hay otras config.
        dio = self.read_register(_REG_DIO_MAPPING_1) & 0x3F
        self.write_register(_REG_DIO_MAPPING_1, dio | _DIO0_TX_DONE)

        # Apuntamos el FIFO al inicio del buffer de TX (base 0).
        self.write_register(_REG_FIFO_ADDR_PTR, 0x00)

        # Escribimos el payload byte a byte en el FIFO. El puntero avanza
        # automáticamente en cada escritura al mismo registro 0x00.
        for b in data:
            self.write_register(_REG_FIFO, b)

        # Indicamos al chip la longitud del payload.
        self.write_register(_REG_PAYLOAD_LENGTH, len(data))

        # Limpiamos cualquier flag de TxDone pendiente antes de arrancar.
        self.write_register(_REG_IRQ_FLAGS, _IRQ_TX_DONE)

        # Arrancamos TX.
        self._set_op_mode(_MODE_TX)

        # Esperamos a que DIO0 suba (TxDone). Hacemos polling con una
        # pausa corta para no quemar CPU pero reaccionar rápido.
        deadline = time.monotonic() + timeout_s
        while self._dio0_request.get_value(self._dio0_line) == Value.INACTIVE:
            if time.monotonic() > deadline:
                # Timeout: algo fue mal. Devolvemos el chip a standby
                # para no dejarlo transmitiendo indefinidamente.
                self.set_standby()
                raise TimeoutError(
                    f"TxDone no llegó en {timeout_s}s — posible problema de config o antena"
                )
            time.sleep(0.001)

        # Limpiar el flag y volver a standby.
        self.write_register(_REG_IRQ_FLAGS, _IRQ_TX_DONE)
        self.set_standby()

    def receive(self, timeout_s: float = 10.0) -> bytes | None:
        """Escucha durante `timeout_s` segundos y devuelve el primer paquete.

        ⚠️ SEGURIDAD: los bytes devueltos vienen EN CLARO desde el aire.
        El CRC garantiza integridad contra corrupción, NO contra
        manipulación — un atacante puede fabricar paquetes con CRC
        correcto. Si esperas tráfico cifrado, descifra y verifica la
        autenticidad TÚ después de recibir. Este método no lo hace.

        Devuelve los bytes recibidos, o `None` si el timeout expira sin
        llegar nada o el paquete llegó corrupto (CRC mal).

        Durante la espera el chip está en modo RxContinuous, más fiable
        que RxSingle porque no aborta automáticamente al primer error.
        """
        # Standby antes de configurar.
        self.set_standby()

        # DIO0 = RxDone (bits 7:6 = 00).
        dio = self.read_register(_REG_DIO_MAPPING_1) & 0x3F
        self.write_register(_REG_DIO_MAPPING_1, dio | _DIO0_RX_DONE)

        # Apuntamos el FIFO al inicio del buffer RX.
        self.write_register(_REG_FIFO_ADDR_PTR, 0x00)

        # Limpiar flags RX previos.
        self.write_register(_REG_IRQ_FLAGS, _IRQ_RX_DONE | _IRQ_PAYLOAD_CRC_ERR)

        # Entrar en RX continuo.
        self._set_op_mode(_MODE_RX_CONTINUOUS)

        # Esperar DIO0 alto (llegó paquete) o timeout.
        deadline = time.monotonic() + timeout_s
        while self._dio0_request.get_value(self._dio0_line) == Value.INACTIVE:
            if time.monotonic() > deadline:
                # Timeout sin recibir nada. Volvemos a standby.
                self.set_standby()
                return None
            time.sleep(0.001)

        # Leer y limpiar flags de IRQ.
        flags = self.read_register(_REG_IRQ_FLAGS)
        self.write_register(_REG_IRQ_FLAGS, flags)

        # Si el CRC falló, el paquete está corrupto → descartar.
        if flags & _IRQ_PAYLOAD_CRC_ERR:
            self.set_standby()
            return None

        # Leer cuántos bytes hay y desde dónde en el FIFO.
        nb_bytes = self.read_register(_REG_RX_NB_BYTES)
        rx_start = self.read_register(_REG_FIFO_RX_CURRENT)

        # Posicionar el puntero y leer los bytes uno a uno.
        self.write_register(_REG_FIFO_ADDR_PTR, rx_start)
        data = bytes(self.read_register(_REG_FIFO) for _ in range(nb_bytes))

        # Volver a standby hasta la próxima llamada.
        self.set_standby()
        return data

    # -----------------------------------------------------------------
    # Métricas del último paquete recibido
    # -----------------------------------------------------------------

    def last_rssi_dbm(self) -> int:
        """RSSI (fuerza de señal) del último paquete recibido, en dBm.

        Offset según datasheet SX1278: restar 164 para frecuencias LF
        (< 525 MHz, p.ej. 433 MHz) y 157 para HF (>= 525 MHz, p.ej. 868/915).
        Usamos 164 por defecto porque Ra-02 es de 433 MHz.
        """
        return self.read_register(_REG_PKT_RSSI) - 164

    def last_snr_db(self) -> float:
        """SNR (señal/ruido) del último paquete recibido, en dB.

        El registro es un signed byte en unidades de 0.25 dB. Valores
        típicos: +10 (señal muy limpia) a -20 (muy por debajo del ruido).
        """
        raw = self.read_register(_REG_PKT_SNR)
        # Signed 8-bit: valores > 127 representan negativos en complemento a 2.
        if raw > 127:
            raw -= 256
        return raw / 4.0

    # -----------------------------------------------------------------
    # Modo "sniff": escucha sin decodificar (para scanner / CAD manual)
    # -----------------------------------------------------------------

    def listen(self) -> None:
        """Pone el chip en RX continuo sin esperar ningún paquete concreto.

        Útil para mediciones de RSSI del canal actual (ver
        `current_rssi_dbm`) sin comprometerse a un `receive()` bloqueante.
        El chip se queda escuchando hasta que se le cambie de modo
        (p. ej. con `set_standby()` o con la próxima `set_frequency()` +
        `listen()`).

        Nota: antes de llamar a `listen()` debe haberse configurado el
        modo LoRa con `begin()` al menos una vez en el objeto.
        """
        # A diferencia de `receive()`, no tocamos DIO0 ni los flags de
        # IRQ: esta función no espera a RxDone, solo deja al chip en RX
        # para que el AGC trabaje y RegRssiValue (0x1B) refleje el canal.
        self._set_op_mode(_MODE_RX_CONTINUOUS)

    def current_rssi_dbm(self) -> int:
        """RSSI INSTANTÁNEO del canal sintonizado, en dBm.

        Devuelve la potencia que ve el receptor en este momento, sin
        depender de que haya llegado ningún paquete. Para que el valor
        sea válido, el chip debe estar en modo RX (p. ej. tras llamar
        a `listen()` o a `receive()`); si no, lee ruido/basura.

        El offset depende de la banda (datasheet §5.5.5):
          - LF (< 525 MHz, típico Ra-02 a 433 MHz): RSSI = -164 + raw.
          - HF (≥ 525 MHz, p. ej. 868/915 MHz en SX1276): RSSI = -157 + raw.

        Se decide automáticamente según la última frecuencia configurada
        con `set_frequency()` o `begin()`.

        Devuelve:
            RSSI en dBm. Típicamente entre -120 (suelo de ruido) y -30
            (señal muy fuerte muy cerca). Valores > -90 dBm suelen
            indicar actividad real en el canal.
        """
        raw = self.read_register(_REG_RSSI_VALUE)
        # Offset según la banda configurada. 525 MHz es el umbral que
        # marca el datasheet para separar los dos pines de RF del chip.
        offset = -157 if self._frequency_hz >= 525_000_000 else -164
        return offset + raw
