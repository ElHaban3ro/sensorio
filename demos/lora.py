"""Demo del módulo LoRa Ra-02 (SX1278): prueba de vida por SPI bit-bang.

Esta primera iteración solo verifica que la comunicación con el chip
funciona. No envía ni recibe paquetes todavía — el objetivo es confirmar
cableado, alimentación y protocolo básico antes de construir funcionalidad
encima.

Nota de seguridad (aplicable a TODA la familia de demos LoRa de este
proyecto): cuando pases a `lora_tx` / `lora_rx`, ten en cuenta que el
driver **NO cifra ni autentica** los payloads. Los bytes viajan por el
aire en claro y cualquiera con los mismos parámetros los lee. Si
construyes algo encima que envíe información sensible, el cifrado es
TU responsabilidad. Ver README sección "Seguridad" y docstring de
`LoRaSX127x` para detalles.

Qué hace exactamente:
  1. Reserva los 6 pines GPIO (MOSI, MISO, SCK, CS, RESET, DIO0).
  2. Aplica un pulso de reset hardware al chip.
  3. Lee el registro de versión (0x42) bit-banging la señal SPI.
     Si el chip responde 0x12, sabemos que es un SX1276/77/78/79 y que
     el cableado y soldaduras están bien.

Por qué bit-bang en vez de hardware SPI:
  En Orange Pi 5 Plus con algunas imágenes del OS, los overlays de SPI0
  registran /dev/spidev0.0 pero no aplican correctamente el pinmux a
  los pads físicos. El driver hardware no encuentra al chip aunque el
  cableado sea correcto. Bit-bang usa los 4 pines como GPIOs normales,
  no depende de overlays ni del driver SPI del kernel.

Cableado asumido (header de 40 pines de la Orange Pi 5 Plus),
con el código de colores convenido para este proyecto:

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

Requisitos previos:
  - gpiod instalado en el venv (ya está en requirements.txt).
  - Antena conectada al conector IPEX del Ra-02. NUNCA enciendas el
    módulo sin antena: el PA interno puede dañarse al transmitir.
  - No requiere habilitar /dev/spidev en el kernel.

Ejecutar (desde la raíz del proyecto, con sudo por acceso a GPIO):

    sudo .venv/bin/python3 demos/lora.py
    sudo .venv/bin/python3 main.py lora
"""

# Bootstrap: añade la raíz del proyecto a sys.path para que `sensorio`
# sea importable cuando ejecutamos el demo directamente. Si se llama
# desde main.py ya está en sys.path, pero el import es inofensivo.
import _bootstrap  # noqa: F401 (import con efecto lateral)

# Importamos la clase del driver LoRa desde la librería. `sensorio/__init__.py`
# la reexporta para poder usar este path corto.
from sensorio import LoRaSX127x


def main() -> None:
    """Inicializa el Ra-02 vía SPI bit-bang y comprueba su versión."""

    # Usamos 'with' para garantizar que los pines GPIO se liberan
    # siempre, incluso si hay un error. LoRaSX127x hereda el protocolo
    # de Radio, que proporciona __enter__/__exit__.
    #
    # Pines por defecto acordados al cablear:
    #   MOSI  = 19 (azul)
    #   MISO  = 21 (verde)
    #   SCK   = 23 (amarillo)
    #   CS    = 24 (blanco)
    #   RESET = 22 (morado)
    #   DIO0  = 18 (gris)
    with LoRaSX127x(
        mosi_pin=19,
        miso_pin=21,
        sck_pin=23,
        cs_pin=24,
        reset_pin=22,
        dio0_pin=18,
    ) as radio:
        print(f"{radio.name} inicializado correctamente.\n")

        # El registro de versión (0x42) debe leer 0x12 para SX1276/77/78/79.
        # Si leyéramos 0x00 o 0xFF, típicamente es problema de cableado:
        # 0x00 -> MISO o alimentación sin llegar; 0xFF -> bus flotante.
        version = radio.version()
        print(f"Registro de versión (0x42): 0x{version:02X}")

        if version == 0x12:
            # Éxito: el chip es SX1276/77/78/79 y responde.
            # A partir de aquí se pueden añadir pasos de configuración
            # (frecuencia, modo LoRa, etc.) en futuras iteraciones.
            print("OK: el chip SX127x responde correctamente.")
            print("Cableado y bit-bang SPI validados.")
        else:
            # Versión distinta: puede ser otro chip o un problema eléctrico.
            # Damos al usuario pistas útiles para depurar.
            print(
                f"Aviso: versión inesperada (0x{version:02X}). Comprueba:\n"
                f"  - Cableado (MOSI=19, MISO=21, SCK=23, CS=24).\n"
                f"  - Alimentación 3.3V (pin 1 o 17) llegando al Ra-02.\n"
                f"  - Soldaduras de los pads castellados del módulo.\n"
                f"  - Que no haya cables cruzados o sueltos."
            )


# Punto de entrada estándar: solo ejecutamos main() si el archivo se
# llama directamente (python demos/lora.py), no si lo importa main.py
# (en ese caso es él quien invoca main()).
if __name__ == "__main__":
    main()
