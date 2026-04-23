# SensorIO — Librería de sensores y radios para Orange Pi 5 Plus

Librería Python ligera para leer sensores y controlar módulos de radio
conectados al header de 40 pines de la **Orange Pi 5 Plus** (y adaptable
a otras SBC con GPIO vía libgpiod). De momento incluye:

- Sensor ultrasónico **HC-SR04** (en `sensorio.sensors`).
- Módulo GPS **GY-GPSV3-NEO / u-blox NEO-M8N** (en `sensorio.sensors`).
- Transceptor LoRa **Ra-02 / SX1278** (en `sensorio.radios`).

La arquitectura está pensada para añadir más sensores y radios sin
fricción.

## Filosofía

- **API simple**: `HCSR04(trig_pin=7, echo_pin=11).read()` — los pines
  son números físicos del header (los mismos que cuentas en la placa),
  no números de línea del kernel.
- **Pinout oficial incluido**: el mapeo pin físico → `(gpiochip, línea)`
  vive en `sensorio/pinout.py` y está verificado contra el código
  oficial de wiringOP de Orange Pi.
- **Extensible**: añadir un sensor nuevo es crear un módulo en
  `sensorio/sensors/`, heredar de `Sensor` e implementar `read()`.
- **Testing incluido**: hay scripts en `scripts/` para diagnosticar,
  escanear pines y validar mapeos empíricamente.

## Estructura del proyecto

```
sensortest/
├── main.py                    Lanzador de demos (dispatch por nombre).
├── sensorio/                  La librería propiamente dicha.
│   ├── __init__.py            API pública (HCSR04, LoRaSX127x, ...).
│   ├── pinout.py              Mapeo pin físico -> (chip, línea).
│   ├── sensors/               Dispositivos que MIDEN (ultrasonido, GPS, ...).
│   │   ├── __init__.py        Reexporta los sensores disponibles.
│   │   ├── base.py            Clase abstracta `Sensor`.
│   │   ├── ultrasonic.py      Implementación del HC-SR04.
│   │   └── gps_neo.py         Driver del GY-GPSV3-NEO (u-blox NEO-M8N).
│   └── radios/                Dispositivos que TRANSMITEN/RECIBEN datos.
│       ├── __init__.py        Reexporta las radios disponibles.
│       ├── base.py            Clase abstracta `Radio`.
│       └── lora_sx127x.py     Driver del Ra-02 (chip SX1278).
├── demos/                     Ejemplos de uso, uno por dispositivo.
│   ├── __init__.py            Marca la carpeta como paquete.
│   ├── _bootstrap.py          Hace importable 'sensorio' desde aquí.
│   ├── ultrasonic.py          Demo del HC-SR04 (lectura en bucle).
│   ├── gps.py                 Demo del GY-GPSV3-NEO (posición en vivo).
│   ├── lora.py                Demo del Ra-02 (prueba de vida SPI).
│   ├── lora_tx.py             Demo del Ra-02: transmite paquetes en bucle.
│   ├── lora_rx.py             Demo del Ra-02: escucha paquetes con RSSI/SNR.
│   ├── lora_scan.py           Demo del Ra-02: escáner de RSSI en cascada.
│   ├── lora_sniff.py          Demo del Ra-02: sniffer de paquetes por presets.
│   └── ook_pulse.py           Demo del Ra-02: detector de ráfagas RF por RSSI.
├── scripts/                   Herramientas de diagnóstico y test.
│   ├── _bootstrap.py          Hace importable 'sensorio' desde aquí.
│   ├── diagnose.py            Diagnóstico detallado del HC-SR04.
│   ├── scan_pin.py            Descubre qué línea es un pin físico.
│   └── test_mapping.py        Verifica mapeo de dos pines.
├── PINOUT.md                  Tabla completa del header de 40 pines.
├── README.md                  Este archivo.
└── requirements.txt           Dependencias Python.
```

## Instalación

Requisitos: Python 3.10+ (el código usa sintaxis de tipos `X | None`),
una SBC con `libgpiod` instalado, acceso root (para `/dev/gpiochip*`).

```bash
# Crear entorno virtual (si no existe)
python3 -m venv .venv
source .venv/bin/activate

# Instalar dependencias
pip install -r requirements.txt
```

## Uso básico

```python
from sensorio import HCSR04, GPSNeoM8N

# Sensor ultrasónico por pines físicos del header de 40 pines.
with HCSR04(trig_pin=7, echo_pin=11) as sensor:
    distancia_cm = sensor.read()
    print(f"Distancia: {distancia_cm:.1f} cm")

# GPS por UART1 (requiere overlay `rk3588-uart1-m1` habilitado).
with GPSNeoM8N(port="/dev/ttyS1") as gps:
    fix = gps.read_until_fix(timeout_s=60.0)
    if fix.has_fix:
        print(f"{fix.latitude_deg:.6f}, {fix.longitude_deg:.6f}  alt={fix.altitude_m} m")
```

Lanza una demo concreta desde la raíz del proyecto:

```bash
# Lista las demos disponibles.
sudo .venv/bin/python3 main.py

# Ejecuta la demo del sensor ultrasónico HC-SR04.
sudo .venv/bin/python3 main.py ultrasonic

# Demo del GPS GY-GPSV3-NEO: espera primer fix y muestra posición en vivo.
sudo .venv/bin/python3 main.py gps

# El demo del GPS acepta flags para cambiar puerto/baudrate y no esperar fix.
sudo .venv/bin/python3 main.py gps --port /dev/ttyS1 --baudrate 9600 --no-wait

# Prueba de vida del Ra-02 (lee el registro de versión).
sudo .venv/bin/python3 main.py lora

# Transmite paquetes "Hola LoRa #N" cada 5 s.
sudo .venv/bin/python3 main.py lora_tx

# Escucha paquetes LoRa y muestra RSSI/SNR de cada uno.
sudo .venv/bin/python3 main.py lora_rx

# Barre frecuencias y dibuja una cascada de RSSI en la terminal
# (por defecto 420–445 MHz en pasos de 500 kHz).
sudo .venv/bin/python3 main.py lora_scan

# El escáner acepta flags: rango, paso, BW, SF, dwell.
sudo .venv/bin/python3 main.py lora_scan --start-mhz 430 --end-mhz 436 --step-khz 100

# Sniffer: barre frecuencias, y en las activas prueba presets de
# SF/BW/sync para intentar demodular paquetes. Vuelca hex + texto.
sudo .venv/bin/python3 main.py lora_sniff

# El sniffer acepta flags: rango, paso, umbral RSSI, timeout por preset.
sudo .venv/bin/python3 main.py lora_sniff --start-mhz 432 --end-mhz 435 --rssi-threshold -90

# Detector de ráfagas RF en una frecuencia (ver timbres, mandos,
# estaciones meteorológicas transmitir en tiempo real).
sudo .venv/bin/python3 main.py ook_pulse

# Ajusta frecuencia concreta y umbral:
sudo .venv/bin/python3 main.py ook_pulse --mhz 433.92 --threshold-dbm -90

# Alternativa: ejecutar la demo directamente.
sudo .venv/bin/python3 demos/ultrasonic.py
sudo .venv/bin/python3 demos/lora.py
```

## Cableado del HC-SR04

Usando los pines por defecto del ejemplo:

| Patilla del sensor | Pin Orange Pi    | Color     | Notas                                     |
|--------------------|------------------|-----------|-------------------------------------------|
| VCC                | **1** (3.3V)     | Rojo      | A 3.3V funciona con rango reducido (~1.5 m). Para 4 m usa 5V + divisor. |
| GND                | **6**            | Negro     | Tierra común.                             |
| TRIG               | **7**            | Amarillo  | Salida del GPIO hacia el sensor (trigger). |
| ECHO               | **11**           | Verde     | Entrada al GPIO desde el sensor (eco).    |

> ⚠️ **Importante**: si alimentas el sensor con 5V (pin 2), su ECHO
> devolverá 5V y puede **dañar el GPIO** (que es de 3.3V y no tolerante
> a 5V). En ese caso necesitas un divisor de tensión (2 resistencias)
> entre ECHO y el GPIO. Consulta [PINOUT.md](PINOUT.md) para más
> detalles de seguridad eléctrica.

## Cableado del GY-GPSV3-NEO (GPS u-blox NEO-M8N)

El módulo se comunica por **UART** (no GPIO), así que el driver solo
necesita la ruta del puerto serie. En la Orange Pi 5 Plus usamos
**UART1 en modo M1**, que mapea a los pines físicos 27 (RX) y 28 (TX)
del header y aparece como `/dev/ttyS1` una vez habilitado el overlay.

### Soldadura

El módulo trae una tira de 5 pines macho sueltos. **Suelda los 5** a
la placa aunque solo uses 4: separar la tira es engorroso y PPS puede
venir bien en el futuro. La pila de respaldo CR1220 (si la incluye)
viene ya colocada. La antena activa se clipa en el conector IPEX/U.FL
que ya está soldado de fábrica.

### Cableado

Con la OPi 5 Plus **apagada y desenchufada**, conecta 4 cables dupont
hembra-hembra (módulo → OPi). Empieza por GND.

| Pin del módulo | Pin OPi 5 Plus       | Color     | Notas                                     |
|----------------|---------------------:|-----------|-------------------------------------------|
| VCC            | **2** (5V)           | Rojo      | LDO del módulo baja a 3.3 V internamente  |
| GND            | **6**                | Negro     | Tierra común — conectar primero           |
| TX (del módulo)| **27** (UART1_RX_M1) | Verde     | Cruzado: TX del módulo → RX de la OPi     |
| RX (al módulo) | **28** (UART1_TX_M1) | Amarillo  | Cruzado: RX del módulo → TX de la OPi     |
| PPS            | *sin conectar*       | —         | Soldado pero al aire                      |

Convención de colores del proyecto: **rojo = VCC**, **negro = GND**,
**verde = datos saliendo del periférico** (TX del módulo), **amarillo =
datos entrando al periférico** (RX del módulo).

> ℹ️ El módulo tolera tanto 3.3 V como 5 V en VCC gracias a su LDO
> interno. Recomendamos **5 V (pin 2)** para dar más margen a la antena
> activa. Las señales TX/RX salen a 3.3 V en ambos casos, compatibles
> directas con el GPIO de la OPi (**no hace falta divisor de tensión**).

### Habilitar UART1 (overlay)

UART1 está **deshabilitada por defecto** en la Orange Pi 5 Plus
(`status = "disabled"` en el DTB base). Para activarla, edita
`/boot/armbianEnv.txt` y añade `rk3588-uart1-m1` a la línea `overlays=`:

```
overlays=panthor-gpu rk3588-uart1-m1
```

Reinicia. Tras el reinicio, `/dev/ttyS1` existe y la demo del GPS
puede abrirlo:

```bash
ls -l /dev/ttyS1          # Debe existir tras reiniciar.
sudo .venv/bin/python3 main.py gps
```

> ⚠️ **Coloca la antena con vista al cielo** antes de arrancar la
> demo. En interior cerrado el módulo puede no conseguir fix nunca,
> o tardar varios minutos. Cerca de una ventana suele bastar; exterior
> es lo ideal.

### Qué datos obtienes

El driver parsea todas las sentencias NMEA 0183 que emite el módulo
por defecto (`GGA`, `RMC`, `GSA`, `GSV`, `VTG`, `GLL`) y expone un
snapshot unificado `GPSFix` con:

- **Posición**: `latitude_deg`, `longitude_deg`, `altitude_m`,
  `geoid_separation_m`.
- **Tiempo**: `timestamp_utc` (datetime completo, zona UTC).
- **Movimiento**: `speed_knots`, `speed_kmh`, `course_deg`.
- **Calidad**: `fix_quality` (0..8), `fix_quality_label`, `fix_type`
  ("no_fix"/"2D"/"3D"), `satellites_used`, `hdop`, `vdop`, `pdop`.
- **Satélites en vista**: lista de `SatelliteInView` con `prn`,
  `elevation_deg`, `azimuth_deg`, `snr_db` y `system` ("GPS",
  "GLONASS", "Galileo", "BeiDou").
- **Propiedades derivadas**: `has_fix`, `has_3d_fix`,
  `satellites_in_view_count`.

## Cableado del Ra-02 (LoRa SX1278)

El Ra-02 se comunica por SPI + 2 GPIOs auxiliares (RESET, DIO0). Usando
los pines por defecto del demo `demos/lora.py`:

| Pin Ra-02 | Pin físico OPi | Color     | Función                    |
|-----------|----------------|-----------|----------------------------|
| 3.3V      | **17** (o 1)   | Rojo      | Alimentación 3.3V          |
| GND       | **9** (o 6)    | Negro     | Tierra                     |
| MOSI      | **19**         | Azul      | Salida de datos del master |
| MISO      | **21**         | Verde     | Entrada de datos al master |
| SCK       | **23**         | Amarillo  | Reloj SPI                  |
| NSS / CS  | **24**         | Blanco    | Chip select (activo bajo)  |
| RESET     | **22**         | Morado    | Reset activo-bajo          |
| DIO0      | **18**         | Gris      | Interrupción TX/RX done    |

> ⚠️ **NUNCA alimentes el Ra-02 a 5V** — es estrictamente 3.3V.
> Alimentarlo a 5V destruye el chip.

> ⚠️ **Conecta la antena al conector IPEX antes de encender.** Transmitir
> sin antena puede dañar el amplificador de potencia (PA) interno.

### ⚠️ Seguridad: las transmisiones van EN CLARO

Este driver **no cifra ni autentica** los bytes que transmite ni los que
recibe. Cualquier receptor con un SX127x (o un RTL-SDR) configurado con
los mismos parámetros de modulación puede leer TODO lo que envíes. Los
defaults que aplica `begin()` (`sync 0x12`, SF7/BW125) son los de la
librería LoRa de Arduino — es decir, literalmente el primer intento de
cualquier atacante. De hecho, `demos/lora_sniff.py` en este mismo
proyecto los capturaría sin configuración extra.

**Consecuencias prácticas**:

| Uso                                           | Riesgo en claro                           |
|-----------------------------------------------|-------------------------------------------|
| Telemetría pública (temperatura exterior...)  | Bajo                                      |
| Estados de sensores ("puerta abierta")        | Alto — vector de vigilancia física        |
| Comandos de control (abrir cerradura, riego)  | **Crítico** — un atacante puede ejecutarlos |
| Mensajes personales o identificadores         | **Crítico** — privacidad                  |

**Si transmites cualquier cosa sensible, el cifrado y la autenticación
son TU responsabilidad**, no de este driver. Opciones razonables:

- **AES-GCM** o **ChaCha20-Poly1305** (AEAD: confidencialidad + integridad
  en una operación). Disponibles en la librería `cryptography` de Python.
- **Contador de mensajes o nonce aleatorio** en cada paquete para evitar
  ataques de repetición (atacante graba tu `"abrir puerta"` y lo reemite).
- **Clave compartida** intercambiada fuera de banda — nunca por LoRa en claro.

El CRC que activa `begin()` protege contra **corrupción accidental**, no
contra manipulación: un atacante puede fabricar paquetes con CRC válido.

Un futuro `SecureRadio` que envuelva el driver y haga todo esto
transparentemente está previsto; mientras tanto, cifra tú el payload
antes de `radio.send(...)` y descífralo tras `radio.receive()`.

### SPI por software (bit-banging)

El driver del Ra-02 usa **SPI bit-banged vía `gpiod`** en lugar del bus
SPI hardware. Motivo: en algunas imágenes del OS de Orange Pi 5 Plus los
overlays de SPI0 registran `/dev/spidev0.0` pero no aplican el pinmux a
los pads físicos del header, así que el driver hardware no ve al chip.
Bit-banging los 4 pines como GPIOs normales evita el problema.

**No hace falta habilitar `/dev/spidev*` ni cargar ningún overlay SPI.**
Basta con tener `gpiod` instalado (ya está en `requirements.txt`).

Velocidad: ~10 kHz. Es bastante más lento que SPI hardware (MHz) pero
sobra para control LoRa (configuración de registros y TX/RX puntual).

## API de la librería

### `HCSR04(trig_pin, echo_pin, timeout_s=0.04)`

Crea un sensor ultrasónico.

- `trig_pin` (int): pin físico del header para TRIG.
- `echo_pin` (int): pin físico del header para ECHO.
- `timeout_s` (float): segundos máximos de espera por el eco.

#### `.read() -> float | None`

Realiza una medición. Devuelve la distancia en cm, o `None` si no hubo
eco dentro del timeout.

#### `.read_average(n=5, descartar_fallos=True) -> float | None`

Hace `n` mediciones y devuelve la media. Útil para suavizar ruido.

#### `.close()`

Libera los pines GPIO. Se llama automáticamente al salir de un `with`.

### `GPSNeoM8N(port="/dev/ttyS1", baudrate=9600, read_timeout_s=0.5)`

Abre el puerto UART del módulo GPS GY-GPSV3-NEO (chip u-blox NEO-M8N)
y mantiene un snapshot actualizado del receptor con cada sentencia
NMEA entrante.

- `port` (str): ruta del dispositivo serie. En la OPi 5 Plus con el
  overlay `rk3588-uart1-m1` habilitado, `/dev/ttyS1`.
- `baudrate` (int): velocidad en bps. El NEO-M8N sale de fábrica a
  9600 bps; no lo cambies salvo que hayas reconfigurado el módulo con
  u-center y persistido el cambio.
- `read_timeout_s` (float): timeout interno de `readline()` sobre el
  puerto serie. Solo afecta granularidad, no tiempo total.

Lanza `serial.SerialException` si el puerto no existe, no hay permisos
o ya lo usa otro proceso.

#### `.read(timeout_s=1.5) -> GPSFix`

Lee sentencias durante como mucho `timeout_s` segundos y devuelve el
snapshot actualizado. Devuelve **siempre** un `GPSFix` aunque todavía
no haya fix (en ese caso `has_fix` será False y la mayoría de campos
serán None).

#### `.read_until_fix(timeout_s=60.0) -> GPSFix`

Bloquea hasta obtener un fix válido o expirar el timeout. Útil al
arrancar el módulo (cold start puede tardar ~26 s). Comprueba
`.has_fix` en el resultado para distinguir "conseguí fix" de "timeout
con snapshot parcial".

#### `.stream() -> Iterator[GPSFix]`

Generador infinito: rinde un `GPSFix` tras cada sentencia NMEA válida.
El consumidor decide cuándo parar (`break`). Útil para dashboards en
tiempo real.

#### `.read_raw_sentence() -> str | None`

Devuelve la siguiente línea NMEA cruda (p. ej. `$GPGGA,123519,...*47`)
o None si vence el timeout sin recibir nada. No actualiza el estado
interno — útil para depuración o logging.

#### `.close()`

Cierra el puerto serie. Se llama automáticamente al salir de un `with`.

#### Dataclass `GPSFix`

Snapshot del receptor. Campos principales:

| Campo                    | Tipo                        | Descripción |
|--------------------------|-----------------------------|-------------|
| `timestamp_utc`          | `datetime \| None`          | Fecha + hora UTC del último fix (necesita RMC). |
| `latitude_deg`           | `float \| None`             | Latitud en grados decimales, +N / −S. |
| `longitude_deg`          | `float \| None`             | Longitud en grados decimales, +E / −W. |
| `altitude_m`             | `float \| None`             | Altitud sobre el nivel medio del mar (m). |
| `geoid_separation_m`     | `float \| None`             | Separación geoide-elipsoide WGS84 (m). |
| `fix_quality`            | `int`                       | 0..8 (0 = sin fix, 1 = GPS, 2 = DGPS, 4 = RTK fijo…). |
| `fix_quality_label`      | `str`                       | Etiqueta humana: `"sin_fix"`, `"gps"`, `"dgps"`, … |
| `fix_type`               | `str`                       | `"no_fix"` / `"2D"` / `"3D"`. |
| `satellites_used`        | `int \| None`               | Satélites usados en la solución actual. |
| `satellites_in_view`     | `list[SatelliteInView]`     | Lista de satélites visibles. |
| `hdop`, `vdop`, `pdop`   | `float \| None`             | Diluciones de precisión (más bajo = mejor). |
| `speed_knots`            | `float \| None`             | Velocidad sobre tierra en nudos. |
| `speed_kmh`              | `float \| None`             | Velocidad sobre tierra en km/h. |
| `course_deg`             | `float \| None`             | Rumbo verdadero (grados). |

Propiedades derivadas: `has_fix` (bool, `fix_quality > 0`), `has_3d_fix`
(bool, `fix_type == "3D"`), `satellites_in_view_count` (int).

#### Dataclass `SatelliteInView`

- `prn` (int): identificador del satélite.
- `elevation_deg`, `azimuth_deg`, `snr_db` (float | None).
- `system` (str): `"GPS"`, `"GLONASS"`, `"Galileo"`, `"BeiDou"` o
  `"Multi-GNSS"`.

### `LoRaSX127x(mosi_pin, miso_pin, sck_pin, cs_pin, reset_pin, dio0_pin)`

Crea un transceptor LoRa Ra-02 (chip SX1278) usando **SPI por software
(bit-banging)** vía `gpiod`. Reserva los 6 pines, hace un reset hardware
del chip y verifica que responde leyendo su registro de versión.

- `mosi_pin`, `miso_pin`, `sck_pin`, `cs_pin`: los 4 pines de SPI. Deben
  estar en el mismo `gpiochip`. En el header de la OPi 5 Plus eso se
  cumple con los pines 19/21/23/24 (todos en `gpiochip1`).
- `reset_pin`: pin para RESET del módulo (activo en bajo).
- `dio0_pin`: pin para DIO0 (interrupción de TxDone/RxDone).

Lanza `RuntimeError` si el chip no responde (cableado, alimentación o
soldadura).

El constructor solo verifica la vida del chip. Para transmitir o recibir
hay que llamar a `begin()` después.

#### `.begin(frequency_hz=433_000_000)`

Pone el chip en modo LoRa y aplica una configuración por defecto que
es compatible con la librería "LoRa" de Sandeep Mistry para Arduino:

| Parámetro          | Valor       |
|--------------------|-------------|
| Frecuencia         | 433 MHz     |
| Bandwidth          | 125 kHz     |
| Spreading factor   | 7           |
| Coding rate        | 4/5         |
| Preámbulo          | 8 símbolos  |
| Sync word          | 0x12 (privado) |
| Potencia TX        | +17 dBm (vía PA_BOOST) |
| CRC payload        | activo      |
| LNA boost          | activo      |
| AGC auto           | activo      |

Los setters (`set_spreading_factor`, `set_bandwidth`, `set_coding_rate`,
`set_preamble_length`, `set_sync_word`, `set_tx_power`) se pueden
llamar después de `begin()` para ajustar parámetros concretos.

#### `.send(data: bytes, timeout_s=5.0)`

Transmite un paquete LoRa y bloquea hasta que el chip confirma TxDone
por DIO0. `data` debe tener entre 1 y 255 bytes. Lanza `TimeoutError`
si no llega la confirmación dentro de `timeout_s` (5 s sobran con SF7;
con SF11/12 y payloads largos puede hacer falta más).

> ⚠️ **Los bytes se transmiten en claro**. Si el payload es sensible,
> cifralo y autentícalo tú antes de llamar a `send()` (ver sección
> [Seguridad](#-seguridad-las-transmisiones-van-en-claro) más arriba).

#### `.receive(timeout_s=10.0) -> bytes | None`

Escucha durante `timeout_s` segundos y devuelve el primer paquete
recibido, o `None` si el timeout expira sin recepción válida (también
devuelve `None` si llegó paquete pero con CRC incorrecto).

> ⚠️ **Los bytes vienen en claro** desde el aire. El CRC protege contra
> corrupción, no contra manipulación: descifra y verifica autenticidad
> tú después de recibir.

#### `.last_rssi_dbm() -> int` / `.last_snr_db() -> float`

Métricas del último paquete recibido. RSSI en dBm (valores típicos:
-30 muy fuerte, -120 borderline). SNR en dB (valores típicos: +10
señal limpia, -20 muy por debajo del ruido).

#### `.listen()`

Pone el chip en modo RX continuo sin esperar ningún paquete concreto.
Útil para mediciones de RSSI del canal actual (`current_rssi_dbm`)
sin comprometerse a un `receive()` bloqueante. El chip se queda
escuchando hasta que se le cambie de modo (p. ej. `set_standby()` o
la próxima `set_frequency()` + `listen()`).

#### `.current_rssi_dbm() -> int`

RSSI instantáneo del canal sintonizado, en dBm. Devuelve la potencia
que ve el receptor en este momento, sin depender de que haya llegado
ningún paquete. Para que el valor sea válido, el chip debe estar en
modo RX (llama a `listen()` antes). Típicamente entre -120 (suelo de
ruido) y -30 (señal muy fuerte cercana); valores > -90 suelen indicar
actividad real en el canal. El offset LF/HF se elige automáticamente
según la última frecuencia configurada (-164 para <525 MHz,
-157 para ≥525 MHz).

#### `.version() -> int`

Lee el registro de versión (0x42). Para SX1276/77/78/79 debería ser
`0x12`. Útil como prueba de vida.

#### `.read_register(address) -> int` / `.write_register(address, value)`

Acceso de bajo nivel a registros del chip para usos avanzados.

#### `.close()`

Libera los pines GPIO. Se llama automáticamente al salir de un `with`.

### `resolve_pin(pin: int) -> (str, int)`

Devuelve `(ruta_gpiochip, número_de_línea)` para un pin físico del
header. Lanza `ValueError` si el pin no es GPIO.

## Scripts de diagnóstico

Todos se ejecutan desde la raíz del proyecto y requieren `sudo`:

```bash
# Diagnóstico detallado del HC-SR04 (confirma si responde al disparo).
sudo .venv/bin/python3 scripts/diagnose.py

# Descubre empíricamente qué (chip, línea) corresponde a un pin físico.
sudo .venv/bin/python3 scripts/scan_pin.py

# Muestra en vivo el estado de dos pines (útil con un jumper).
sudo .venv/bin/python3 scripts/test_mapping.py
```

## Añadir un sensor nuevo

1. Crea `sensorio/sensors/mi_sensor.py`:

   ```python
   from sensorio.sensors.base import Sensor
   from sensorio.pinout import resolve_pin

   class MiSensor(Sensor):
       name = "Mi sensor"

       def __init__(self, pin: int):
           chip, linea = resolve_pin(pin)
           # ... reservar recursos GPIO/I2C/SPI ...

       def read(self):
           # ... leer el sensor y devolver un valor ...
           return ...

       def close(self):
           # ... liberar recursos ...
           pass
   ```

2. Expórtalo en `sensorio/sensors/__init__.py`:

   ```python
   from sensorio.sensors.mi_sensor import MiSensor
   __all__ = [..., "MiSensor"]
   ```

3. (Opcional) Reexpórtalo en `sensorio/__init__.py` para que esté
   disponible como `from sensorio import MiSensor`.

4. Crea un demo en `demos/mi_sensor.py` con esta plantilla:

   ```python
   import _bootstrap  # noqa: F401  (añade la raíz a sys.path)

   from sensorio import MiSensor


   def main() -> None:
       with MiSensor(pin=...) as sensor:
           print(sensor.read())


   if __name__ == "__main__":
       main()
   ```

   Aparecerá automáticamente en la lista de `python main.py` y se podrá
   ejecutar con `sudo .venv/bin/python3 main.py mi_sensor`.

## Añadir una radio nueva

Los módulos que TRANSMITEN/RECIBEN datos (LoRa, nRF24, ESP-NOW, etc.)
viven en `sensorio/radios/` en vez de `sensorio/sensors/`. El patrón es
análogo al de sensores, pero se hereda de `Radio` en lugar de `Sensor`:

1. Crea `sensorio/radios/mi_radio.py`:

   ```python
   from sensorio.radios.base import Radio
   from sensorio.pinout import resolve_pin

   class MiRadio(Radio):
       name = "Mi radio"

       def __init__(self, cs_pin: int, ...):
           chip, linea = resolve_pin(cs_pin)
           # ... reservar SPI/GPIO/UART según el protocolo ...

       def send(self, data: bytes) -> None:
           # ... transmitir ...
           pass

       def receive(self, timeout_s: float = 1.0) -> bytes | None:
           # ... recibir ...
           return None

       def close(self) -> None:
           # ... liberar recursos ...
           pass
   ```

2. Expórtala en `sensorio/radios/__init__.py` y, opcionalmente, en
   `sensorio/__init__.py` para `from sensorio import MiRadio`.

3. Crea un demo en `demos/mi_radio.py` con la misma plantilla que los
   sensores (importa `_bootstrap`, define `main()`, etc.).

## Documentación complementaria

- [`PINOUT.md`](PINOUT.md): tabla completa y detallada del header de
  40 pines, con mapeos `(chip, línea)` y notas de seguridad eléctrica.

## Licencia

Uso libre para fines personales y educativos.
