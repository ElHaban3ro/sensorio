# sensorlib — Librería de sensores para Orange Pi 5 Plus

Librería Python ligera para leer sensores conectados al header de 40
pines de la **Orange Pi 5 Plus** (y adaptable a otras SBC con GPIO
vía libgpiod). De momento incluye soporte para el sensor ultrasónico
**HC-SR04**, y una arquitectura pensada para añadir más sensores sin
fricción.

## Filosofía

- **API simple**: `HCSR04(trig_pin=7, echo_pin=11).read()` — los pines
  son números físicos del header (los mismos que cuentas en la placa),
  no números de línea del kernel.
- **Pinout oficial incluido**: el mapeo pin físico → `(gpiochip, línea)`
  vive en `sensorlib/pinout.py` y está verificado contra el código
  oficial de wiringOP de Orange Pi.
- **Extensible**: añadir un sensor nuevo es crear un módulo en
  `sensorlib/sensors/`, heredar de `Sensor` e implementar `read()`.
- **Testing incluido**: hay scripts en `scripts/` para diagnosticar,
  escanear pines y validar mapeos empíricamente.

## Estructura del proyecto

```
sensortest/
├── main.py                    Ejemplo de uso (lectura en bucle).
├── sensorlib/                 La librería propiamente dicha.
│   ├── __init__.py            API pública (HCSR04, Sensor, ...).
│   ├── pinout.py              Mapeo pin físico -> (chip, línea).
│   └── sensors/
│       ├── __init__.py        Reexporta los sensores disponibles.
│       ├── base.py            Clase abstracta `Sensor`.
│       └── ultrasonic.py      Implementación del HC-SR04.
├── scripts/                   Herramientas de diagnóstico y test.
│   ├── _bootstrap.py          Hace importable 'sensorlib' desde aquí.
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
from sensorlib import HCSR04

# Pines físicos del header de 40 pines
with HCSR04(trig_pin=7, echo_pin=11) as sensor:
    distancia_cm = sensor.read()
    print(f"Distancia: {distancia_cm:.1f} cm")
```

Lanza el ejemplo incluido:

```bash
sudo .venv/bin/python3 main.py
```

## Cableado del HC-SR04

Usando los pines por defecto del ejemplo:

| Patilla del sensor | Pin físico en Orange Pi | Notas                          |
|--------------------|-------------------------|--------------------------------|
| VCC                | **1** (3.3V)            | A 3.3V funciona con rango reducido (~1.5 m). Para 4 m usa 5V + divisor. |
| GND                | **6**                   | Tierra común.                  |
| TRIG               | **7**                   | Entrada del sensor (salida del GPIO).  |
| ECHO               | **11**                  | Salida del sensor (entrada al GPIO). |

> ⚠️ **Importante**: si alimentas el sensor con 5V (pin 2), su ECHO
> devolverá 5V y puede **dañar el GPIO** (que es de 3.3V y no tolerante
> a 5V). En ese caso necesitas un divisor de tensión (2 resistencias)
> entre ECHO y el GPIO. Consulta [PINOUT.md](PINOUT.md) para más
> detalles de seguridad eléctrica.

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

1. Crea `sensorlib/sensors/mi_sensor.py`:

   ```python
   from sensorlib.sensors.base import Sensor
   from sensorlib.pinout import resolve_pin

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

2. Expórtalo en `sensorlib/sensors/__init__.py`:

   ```python
   from sensorlib.sensors.mi_sensor import MiSensor
   __all__ = [..., "MiSensor"]
   ```

3. (Opcional) Reexpórtalo en `sensorlib/__init__.py` para que esté
   disponible como `from sensorlib import MiSensor`.

## Documentación complementaria

- [`PINOUT.md`](PINOUT.md): tabla completa y detallada del header de
  40 pines, con mapeos `(chip, línea)` y notas de seguridad eléctrica.

## Licencia

Uso libre para fines personales y educativos.
