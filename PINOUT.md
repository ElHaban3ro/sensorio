# Pinout del header de 40 pines — Orange Pi 5 Plus

**Fuente oficial**: tabla `physToGpio_5PLUS` del repositorio oficial
[wiringOP](https://github.com/orangepi-xunlong/wiringOP/blob/next/wiringPi/wiringPi.c)
de Orange Pi (Xunlong). Cada pin físico se mapea a un "GPIO number" sysfs
global, que se convierte a `(gpiochip, línea)` así:

- `chip = sysfs_number / 32`
- `línea = sysfs_number % 32`

Esto funciona porque los chips GPIO del RK3588 están en `/dev/gpiochipN`
con `N = 0..4` y cada uno expone 32 líneas, con bases sysfs en 0, 32, 64,
96 y 128 respectivamente (lo verificamos con `cat /sys/class/gpio/gpiochip*/base`).

El nombre "clásico" (`GPIO1_D6`, etc.) se deriva de la línea:
- `grupo = línea / 8` → letra A=0, B=1, C=2, D=3
- `pin en grupo = línea % 8`

Ejemplo: línea 30 → 30/8 = 3 (D), 30%8 = 6 → `GPIO1_D6`.

---

## Disposición física del header

Mirando la placa con el header horizontal y el pin 1 a la izquierda
(normalmente marcado con un cuadrado blanco o una flecha en la placa):

```
            IZQUIERDA (impares)    DERECHA (pares)
                      ┌──────────────────────────────┐
Pin  1 — 3.3V         │  ·  ·  │  5V            — Pin  2
Pin  3 — GPIO         │  ·  ·  │  5V            — Pin  4
Pin  5 — GPIO         │  ·  ·  │  GND           — Pin  6
Pin  7 — GPIO ✅      │  ·  ·  │  GPIO          — Pin  8
Pin  9 — GND          │  ·  ·  │  GPIO          — Pin 10
Pin 11 — GPIO ✅      │  ·  ·  │  GPIO          — Pin 12
Pin 13 — GPIO         │  ·  ·  │  GND           — Pin 14
Pin 15 — GPIO         │  ·  ·  │  GPIO          — Pin 16
Pin 17 — 3.3V         │  ·  ·  │  GPIO          — Pin 18
Pin 19 — GPIO         │  ·  ·  │  GND           — Pin 20
Pin 21 — GPIO         │  ·  ·  │  GPIO          — Pin 22
Pin 23 — GPIO         │  ·  ·  │  GPIO          — Pin 24
Pin 25 — GND          │  ·  ·  │  GPIO          — Pin 26
Pin 27 — GPIO         │  ·  ·  │  GPIO          — Pin 28
Pin 29 — GPIO         │  ·  ·  │  GND           — Pin 30
Pin 31 — GPIO         │  ·  ·  │  GPIO          — Pin 32
Pin 33 — GPIO         │  ·  ·  │  GND           — Pin 34
Pin 35 — GPIO         │  ·  ·  │  GPIO          — Pin 36
Pin 37 — GPIO         │  ·  ·  │  GPIO          — Pin 38
Pin 39 — GND          │  ·  ·  │  GPIO          — Pin 40
                      └──────────────────────────────┘
```

- ✅ = pin verificado con `scan_pin.py` en esta placa concreta.

---

## Tabla completa (40 pines)

| Pin físico | Función       | sysfs GPIO | Chip             | Línea | Nombre GPIO |
|-----------:|---------------|-----------:|:-----------------|------:|:------------|
| 1          | **3.3V**      | —          | —                | —     | —           |
| 2          | **5V**        | —          | —                | —     | —           |
| 3          | GPIO          | 16         | /dev/gpiochip0   | 16    | GPIO0_C0    |
| 4          | **5V**        | —          | —                | —     | —           |
| 5          | GPIO          | 15         | /dev/gpiochip0   | 15    | GPIO0_B7    |
| 6          | **GND**       | —          | —                | —     | —           |
| **7**      | GPIO ✅       | 62         | /dev/gpiochip1   | **30**| GPIO1_D6    |
| 8          | GPIO          | 33         | /dev/gpiochip1   | 1     | GPIO1_A1    |
| 9          | **GND**       | —          | —                | —     | —           |
| 10         | GPIO          | 32         | /dev/gpiochip1   | 0     | GPIO1_A0    |
| **11**     | GPIO ✅       | 36         | /dev/gpiochip1   | **4** | GPIO1_A4    |
| 12         | GPIO          | 97         | /dev/gpiochip3   | 1     | GPIO3_A1    |
| 13         | GPIO          | 39         | /dev/gpiochip1   | 7     | GPIO1_A7    |
| 14         | **GND**       | —          | —                | —     | —           |
| 15         | GPIO          | 40         | /dev/gpiochip1   | 8     | GPIO1_B0    |
| 16         | GPIO          | 109        | /dev/gpiochip3   | 13    | GPIO3_B5    |
| 17         | **3.3V**      | —          | —                | —     | —           |
| 18         | GPIO          | 110        | /dev/gpiochip3   | 14    | GPIO3_B6    |
| 19         | GPIO          | 42         | /dev/gpiochip1   | 10    | GPIO1_B2    |
| 20         | **GND**       | —          | —                | —     | —           |
| 21         | GPIO          | 41         | /dev/gpiochip1   | 9     | GPIO1_B1    |
| 22         | GPIO          | 34         | /dev/gpiochip1   | 2     | GPIO1_A2    |
| 23         | GPIO          | 43         | /dev/gpiochip1   | 11    | GPIO1_B3    |
| 24         | GPIO          | 44         | /dev/gpiochip1   | 12    | GPIO1_B4    |
| 25         | **GND**       | —          | —                | —     | —           |
| 26         | GPIO          | 45         | /dev/gpiochip1   | 13    | GPIO1_B5    |
| 27         | GPIO / UART1_RX_M1 | 47    | /dev/gpiochip1   | 15    | GPIO1_B7    |
| 28         | GPIO / UART1_TX_M1 | 46    | /dev/gpiochip1   | 14    | GPIO1_B6    |
| 29         | GPIO          | 63         | /dev/gpiochip1   | 31    | GPIO1_D7    |
| 30         | **GND**       | —          | —                | —     | —           |
| 31         | GPIO          | 96         | /dev/gpiochip3   | 0     | GPIO3_A0    |
| 32         | GPIO          | 35         | /dev/gpiochip1   | 3     | GPIO1_A3    |
| 33         | GPIO          | 114        | /dev/gpiochip3   | 18    | GPIO3_C2    |
| 34         | **GND**       | —          | —                | —     | —           |
| 35         | GPIO          | 98         | /dev/gpiochip3   | 2     | GPIO3_A2    |
| 36         | GPIO          | 101        | /dev/gpiochip3   | 5     | GPIO3_A5    |
| 37         | GPIO          | 113        | /dev/gpiochip3   | 17    | GPIO3_C1    |
| 38         | GPIO          | 100        | /dev/gpiochip3   | 4     | GPIO3_A4    |
| 39         | **GND**       | —          | —                | —     | —           |
| 40         | GPIO          | 99         | /dev/gpiochip3   | 3     | GPIO3_A3    |

---

## Funciones alternativas (overlays)

Algunos pines se pueden reconfigurar como buses de hardware cargando
un overlay en `/boot/armbianEnv.txt`. Mientras el overlay esté
activo, esos pines **dejan de funcionar como GPIO libre** y quedan
conectados al controlador de bus correspondiente del SoC.

| Pines físicos | Overlay                 | Función alternativa         | Dispositivo que aparece |
|---------------|-------------------------|-----------------------------|-------------------------|
| 27 + 28       | `rk3588-uart1-m1`       | UART1_RX_M1 (27) / TX (28)  | `/dev/ttyS1`            |

Ejemplo — línea `overlays=` tras habilitar UART1:

```
overlays=panthor-gpu rk3588-uart1-m1
```

Para revertir, basta con quitar el overlay de la línea y reiniciar.
Los pines vuelven a ser GPIO normal.

---

## Cómo usar esta tabla en tu código

Con la librería `gpiod` (Python) que ya usas, para cualquier pin físico
de la tabla basta con:

```python
import gpiod
from gpiod.line import Direction, Value

# Ejemplo: usar el pin físico 13 (GPIO1_A7)
CHIP = "/dev/gpiochip1"
LINEA = 7

with gpiod.request_lines(
    CHIP,
    consumer="mi-programa",
    config={LINEA: gpiod.LineSettings(direction=Direction.OUTPUT)},
) as req:
    req.set_value(LINEA, Value.ACTIVE)   # Pin a alto (3.3V)
```

---

## ⚠️ Notas de seguridad eléctrica

- Los GPIO de la Orange Pi 5 Plus son de **3.3V**, NO tolerantes a 5V.
- Conectar 5V a un GPIO puede **dañar el SoC** de forma irreversible.
- El HC-SR04 alimentado a 5V saca 5V por el ECHO → **necesita divisor
  de tensión** para proteger el GPIO.
- Alimentar el HC-SR04 a 3.3V es seguro para el GPIO pero reduce el
  alcance del sensor (de ~4m a ~1-1.5m).
- **Nunca** conectes 5V directamente a 3.3V ni a GND sin resistencia:
  provoca corto y puede dañar la placa o la fuente de alimentación.

---

## 🔌 Cómo verificar un pin (opcional, por seguridad)

Aunque la tabla es oficial y fiable, si quieres ir totalmente seguro
antes de cablear algo crítico, puedes verificar un pin concreto con
`scan_pin.py` siguiendo los pasos que ya conoces.
