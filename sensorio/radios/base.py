"""Clase base abstracta para módulos de radio (LoRa, nRF24, etc.).

Los "radios" son distintos de los "sensores":
  - Un sensor mide algo del mundo físico (distancia, temperatura, ...).
  - Una radio envía o recibe datos por ondas electromagnéticas.

Por eso tienen interfaces distintas:
  - Sensor:  .read() -> valor medido.
  - Radio:   .send(datos) / .receive() -> datos transmitidos.

Esta clase base solo fija lo común entre radios: nombre descriptivo,
método `close()` para liberar recursos, y soporte de `with ... as`.
Cada radio concreta define su propio API de envío/recepción según el
protocolo (LoRa, FSK, nRF24, etc.), por eso aquí no hay un método
abstracto uniforme — imponer uno forzaría una API artificial.
"""

# ABC = Abstract Base Class. Aquí solo se usa como marcador semántico
# (no tenemos métodos abstractos), para que quede claro que `Radio` es
# una clase base pensada para heredar, no para instanciarse sola.
from abc import ABC


class Radio(ABC):
    """Transceptor de radio genérico.

    Hereda de esta clase cualquier módulo de radio nuevo que añadas a
    la librería. La clase no impone métodos abstractos porque cada
    protocolo tiene su propia API (un LoRa no se usa igual que un
    nRF24L01), pero sí fija el patrón común de lifecycle:

      - `name` para identificarlo en logs.
      - `close()` para liberar recursos (SPI, GPIO, ...).
      - Soporte de `with radio: ...` que llama a `close()` al salir.
    """

    # Nombre descriptivo del módulo, útil para logs. Las subclases
    # deberían sobrescribirlo (por ejemplo, "LoRa SX127x (Ra-02)").
    name: str = "radio genérica"

    def close(self) -> None:
        """Libera recursos reservados por el constructor (SPI, GPIO, ...).

        Implementación vacía por defecto. Las subclases que reservan
        recursos deben sobrescribir este método.
        """
        # No hacemos nada por defecto — no todas las radios reservan
        # recursos que requieran liberación explícita.
        pass

    def __enter__(self) -> "Radio":
        """Permite usar la radio con `with ... as radio:`.

        Al entrar al bloque `with`, devolvemos la propia instancia para
        que el usuario la reciba en la variable tras `as`.
        """
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        """Se ejecuta al salir del bloque `with`, con o sin excepción.

        Llama a `close()` para garantizar liberación de recursos
        aunque el programa falle dentro del bloque.
        """
        self.close()
