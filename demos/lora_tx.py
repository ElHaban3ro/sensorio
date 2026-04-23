"""Demo de transmisión LoRa: envía un paquete cada 5 segundos.

⚠️ SEGURIDAD — TRANSMISIÓN EN CLARO ⚠️
    Este demo envía los mensajes SIN cifrar. Cualquiera con un SX127x
    configurado en 433 MHz + SF7 + BW125 + sync 0x12 (los defaults de
    Arduino — el primer intento de cualquier atacante) puede leer los
    bytes transmitidos. No uses este demo tal cual para enviar nada
    sensible: los mensajes "Hola LoRa #N" son inofensivos, pero si lo
    adaptas para enviar comandos, identificadores o datos personales,
    **es TU responsabilidad cifrar el payload antes de `radio.send()`**
    (p. ej. con AES-GCM o ChaCha20-Poly1305 + contador anti-replay).
    Ver README sección "Seguridad" y docstring de LoRaSX127x.

Abre el Ra-02 en modo LoRa a 433 MHz con la configuración por defecto
(SF7, BW 125 kHz, CR 4/5, sync 0x12, potencia +17 dBm) y envía mensajes
del tipo 'Hola LoRa #N' hasta que pulses Ctrl+C.

Los parámetros de modulación coinciden con los defaults de la librería
"LoRa" de Sandeep Mistry para Arduino, así que un segundo dispositivo
(otro Ra-02 + SBC, o un ESP32 con esa librería) escuchando en la misma
frecuencia y sync word recibirá los mensajes sin configuración extra.

Cableado (idéntico a demos/lora.py):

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

Ejecutar:

    sudo .venv/bin/python3 demos/lora_tx.py
    sudo .venv/bin/python3 main.py lora_tx
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable al ejecutar este demo directamente.
import _bootstrap  # noqa: F401 (import con efecto lateral)

import time

from sensorio import LoRaSX127x


# Frecuencia del módulo Ra-02 (banda ISM 433 MHz en Europa).
# Cámbiala a 868e6 (Europa 868) o 915e6 (América/Asia) si usas un
# SX1276 en otra banda.
FRECUENCIA_HZ = 433_000_000

# Cada cuánto se transmite un paquete, en segundos.
INTERVALO_TX_S = 5.0


def main() -> None:
    """Inicializa LoRa y transmite periódicamente hasta Ctrl+C."""

    # 'with' garantiza liberar SPI y GPIOs al salir, incluso con error.
    with LoRaSX127x(
        mosi_pin=19,
        miso_pin=21,
        sck_pin=23,
        cs_pin=24,
        reset_pin=22,
        dio0_pin=18,
    ) as radio:
        # begin() pone el chip en modo LoRa con todos los defaults
        # razonables. Si quisiéramos cambiar spreading factor, bandwidth,
        # etc., lo haríamos aquí después de begin(), antes de enviar.
        radio.begin(frequency_hz=FRECUENCIA_HZ)

        print(f"{radio.name} listo para transmitir en {FRECUENCIA_HZ / 1e6:.1f} MHz.")
        print(f"Enviando cada {INTERVALO_TX_S:.1f} s. Pulsa Ctrl+C para parar.\n")

        # Contador de paquetes para que cada mensaje sea distinto (útil
        # para verificar en el receptor que todos llegan en orden).
        contador = 0
        try:
            while True:
                # Construimos el mensaje. Encode a bytes porque el driver
                # trabaja a nivel de bytes (LoRa es agnóstico del contenido).
                mensaje = f"Hola LoRa #{contador}".encode()

                # send() bloquea hasta que el chip confirma TxDone por DIO0
                # o hasta el timeout (5 s por defecto). Con SF7 + BW125
                # un mensaje corto se transmite en ~50-100 ms.
                print(f"TX #{contador}: {mensaje!r} ({len(mensaje)} B)")
                radio.send(mensaje)
                print("  -> TxDone")

                contador += 1
                time.sleep(INTERVALO_TX_S)
        except KeyboardInterrupt:
            # Ctrl+C: salimos del bucle limpiamente. El 'with' llama a
            # close() al salir para liberar pines.
            print("\nCerrando transmisor...")


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente, no si lo importa main.py.
if __name__ == "__main__":
    main()
