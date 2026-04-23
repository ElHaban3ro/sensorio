"""Mapeo del header de 40 pines a líneas GPIO del kernel.

Cada entrada del diccionario asocia un **pin físico** del header
(numerado del 1 al 40, tal como se cuenta físicamente en la placa) con
la tupla `(ruta_del_chip, número_de_línea)` que `gpiod` necesita para
controlar ese pin.

Fuente oficial: tabla `physToGpio_5PLUS` de wiringOP (fork de Orange Pi):
https://github.com/orangepi-xunlong/wiringOP/blob/next/wiringPi/wiringPi.c

Conversión del número sysfs global al par (chip, línea):
    chip  = sysfs_number // 32   ->  /dev/gpiochip{chip}
    línea = sysfs_number %  32

Solo aparecen los pines que son GPIO. Los pines de alimentación (3.3V,
5V) y tierra (GND) no se incluyen porque no son controlables.

Para añadir soporte a otra placa en el futuro, crea un nuevo diccionario
análogo (p. ej. `RPI5`) y amplía `resolve_pin` para aceptar un parámetro
de placa.
"""

# Diccionario: pin físico (int) -> (ruta del gpiochip, número de línea).
# Inmutable a efectos prácticos (no debe modificarse en tiempo de ejecución).
OPI5_PLUS: dict[int, tuple[str, int]] = {
    # Pines del chip 0 (GPIO0_*)
    3:  ("/dev/gpiochip0", 16),  # GPIO0_C0 (a veces I2C8_SDA)
    5:  ("/dev/gpiochip0", 15),  # GPIO0_B7 (a veces I2C8_SCL)

    # Pines del chip 1 (GPIO1_*) — la mayoría del header
    7:  ("/dev/gpiochip1", 30),  # GPIO1_D6
    8:  ("/dev/gpiochip1",  1),  # GPIO1_A1 (a veces UART2_TX)
    10: ("/dev/gpiochip1",  0),  # GPIO1_A0 (a veces UART2_RX)
    11: ("/dev/gpiochip1",  4),  # GPIO1_A4
    13: ("/dev/gpiochip1",  7),  # GPIO1_A7
    15: ("/dev/gpiochip1",  8),  # GPIO1_B0
    19: ("/dev/gpiochip1", 10),  # GPIO1_B2 (a veces SPI0_MOSI)
    21: ("/dev/gpiochip1",  9),  # GPIO1_B1 (a veces SPI0_MISO)
    22: ("/dev/gpiochip1",  2),  # GPIO1_A2
    23: ("/dev/gpiochip1", 11),  # GPIO1_B3 (a veces SPI0_CLK)
    24: ("/dev/gpiochip1", 12),  # GPIO1_B4 (a veces SPI0_CS0)
    26: ("/dev/gpiochip1", 13),  # GPIO1_B5
    27: ("/dev/gpiochip1", 15),  # GPIO1_B7 (UART1_RX_M1 con overlay rk3588-uart1-m1; o I2C4_SDA)
    28: ("/dev/gpiochip1", 14),  # GPIO1_B6 (UART1_TX_M1 con overlay rk3588-uart1-m1; o I2C4_SCL)
    29: ("/dev/gpiochip1", 31),  # GPIO1_D7
    32: ("/dev/gpiochip1",  3),  # GPIO1_A3 (a veces PWM)

    # Pines del chip 3 (GPIO3_*)
    12: ("/dev/gpiochip3",  1),  # GPIO3_A1
    16: ("/dev/gpiochip3", 13),  # GPIO3_B5
    18: ("/dev/gpiochip3", 14),  # GPIO3_B6
    31: ("/dev/gpiochip3",  0),  # GPIO3_A0
    33: ("/dev/gpiochip3", 18),  # GPIO3_C2
    35: ("/dev/gpiochip3",  2),  # GPIO3_A2
    36: ("/dev/gpiochip3",  5),  # GPIO3_A5
    37: ("/dev/gpiochip3", 17),  # GPIO3_C1
    38: ("/dev/gpiochip3",  4),  # GPIO3_A4
    40: ("/dev/gpiochip3",  3),  # GPIO3_A3
}


def resolve_pin(pin: int) -> tuple[str, int]:
    """Devuelve `(ruta_chip, línea)` para un pin físico del header.

    Argumentos:
        pin: número de pin físico del header (1..40).

    Devuelve:
        Tupla con la ruta del `/dev/gpiochipN` y el número de línea
        dentro de ese chip.

    Lanza:
        ValueError: si el pin no existe, es de alimentación o tierra,
                    o no está mapeado como GPIO en esta placa.
    """
    # Comprobamos rango básico del header.
    if not 1 <= pin <= 40:
        raise ValueError(f"El pin físico debe estar entre 1 y 40 (recibido: {pin})")

    # Buscamos en la tabla; si no está, el pin no es GPIO accesible.
    if pin not in OPI5_PLUS:
        raise ValueError(
            f"El pin {pin} no es un GPIO controlable en Orange Pi 5 Plus "
            "(probablemente es 3.3V, 5V, GND, o no está mapeado). "
            "Consulta PINOUT.md para ver los pines disponibles."
        )

    return OPI5_PLUS[pin]
