"""Demo de recepción LoRa: escucha paquetes y los imprime con RSSI/SNR.

⚠️ SEGURIDAD — RECEPCIÓN EN CLARO ⚠️
    Este demo imprime en pantalla lo que reciba, TAL CUAL llegó del aire.
    Si el emisor no cifró el payload (como es el caso de `lora_tx.py`),
    los bytes se muestran en claro. Además, el CRC que valida `receive()`
    protege contra corrupción accidental, **no contra manipulación**: un
    atacante puede fabricar paquetes con CRC válido y hacer que este
    demo los acepte como legítimos. Si vas a construir algo sobre este
    demo (p. ej. que un mensaje recibido dispare una acción real), es
    TU responsabilidad descifrar y **verificar la autenticidad** del
    payload antes de actuar sobre él. Ver README sección "Seguridad".

Abre el Ra-02 en modo LoRa a 433 MHz con la configuración por defecto
(SF7, BW 125 kHz, CR 4/5, sync 0x12) y se queda escuchando hasta que
llegue un paquete, un timeout, o pulses Ctrl+C.

Para probar este demo necesitas un segundo dispositivo LoRa
transmitiendo en la MISMA frecuencia y sync word. Por ejemplo:
  - Otro Ra-02 + SBC ejecutando `demos/lora_tx.py`.
  - Un ESP32 con la librería "LoRa" de Sandeep Mistry en Arduino.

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

    sudo .venv/bin/python3 demos/lora_rx.py
    sudo .venv/bin/python3 main.py lora_rx
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable al ejecutar este demo directamente.
import _bootstrap  # noqa: F401

from sensorio import LoRaSX127x


# Frecuencia del módulo Ra-02. Debe coincidir con la del transmisor.
FRECUENCIA_HZ = 433_000_000

# Tiempo máximo que esperamos por CADA paquete antes de imprimir un
# punto de "estoy vivo". Un valor bajo da más feedback visual; uno alto
# gasta menos CPU. 10 s es un buen compromiso.
TIMEOUT_POR_PAQUETE_S = 10.0


def main() -> None:
    """Inicializa LoRa y escucha paquetes en bucle hasta Ctrl+C."""

    with LoRaSX127x(
        mosi_pin=19,
        miso_pin=21,
        sck_pin=23,
        cs_pin=24,
        reset_pin=22,
        dio0_pin=18,
    ) as radio:
        radio.begin(frequency_hz=FRECUENCIA_HZ)

        print(f"{radio.name} escuchando en {FRECUENCIA_HZ / 1e6:.1f} MHz.")
        print("Pulsa Ctrl+C para parar.\n")

        try:
            while True:
                # receive() bloquea hasta que DIO0 (RxDone) suba o hasta
                # que pasen `timeout_s` segundos. Devuelve los bytes del
                # paquete o None si hubo timeout o CRC inválido.
                data = radio.receive(timeout_s=TIMEOUT_POR_PAQUETE_S)

                if data is None:
                    # Ni paquete ni error irrecuperable: probablemente
                    # simple silencio de radio. Seguimos escuchando.
                    print(".", end="", flush=True)
                    continue

                # Tenemos paquete. Consultamos las métricas del último
                # recibido ANTES de volver a llamar a receive, porque
                # esos registros se sobreescriben en la siguiente recepción.
                rssi = radio.last_rssi_dbm()
                snr = radio.last_snr_db()

                # Intentamos decodificarlo como texto (utf-8) para que
                # mensajes tipo "Hola LoRa" se lean bien. Si no es texto
                # válido, caemos al repr de los bytes.
                try:
                    texto = data.decode("utf-8")
                    repr_datos = repr(texto)
                except UnicodeDecodeError:
                    repr_datos = repr(data)

                print(
                    f"\nRX: {repr_datos} "
                    f"({len(data)} B, RSSI {rssi:+d} dBm, SNR {snr:+.1f} dB)"
                )
        except KeyboardInterrupt:
            print("\nCerrando receptor...")


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente, no si lo importa main.py.
if __name__ == "__main__":
    main()
