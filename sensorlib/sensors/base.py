"""Clase base abstracta para todos los sensores de la librería.

Cualquier sensor concreto (HC-SR04, DHT22, etc.) debe heredar de
`Sensor` e implementar al menos el método `read()`. La clase base
proporciona:

  - Un protocolo uniforme (`read`, `close`).
  - Soporte para `with ... as sensor:` (gestión automática de recursos).
  - Nombre del sensor para mensajes y logs.

Así todos los sensores de la librería se usan igual desde fuera, y los
scripts pueden tratarlos de forma polimórfica.
"""

# 'ABC' (Abstract Base Class) fuerza a las subclases a implementar los
# métodos marcados como @abstractmethod, o Python rechazará instanciarlas.
from abc import ABC, abstractmethod
from typing import Any


class Sensor(ABC):
    """Sensor genérico.

    Hereda de esta clase cualquier sensor nuevo que añadas. Debes
    implementar obligatoriamente `read()`. Opcionalmente puedes
    sobrescribir `close()` para liberar recursos específicos.
    """

    # Nombre descriptivo del sensor, útil para logs y mensajes.
    # Las subclases deberían sobrescribirlo (por ejemplo, "HC-SR04").
    name: str = "sensor genérico"

    @abstractmethod
    def read(self) -> Any:
        """Realiza una medición y devuelve su resultado.

        El tipo devuelto depende del sensor concreto (float, dict, etc.).
        """
        # La palabra clave '...' (Ellipsis) actúa como cuerpo vacío en
        # métodos abstractos. Nunca se ejecuta porque las subclases
        # sustituyen este método.
        ...

    def close(self) -> None:
        """Libera recursos (pines GPIO, buses, etc.).

        Por defecto no hace nada. Las subclases deben sobrescribir este
        método si reservan recursos que haya que liberar explícitamente.
        """
        # Implementación vacía por defecto — no todos los sensores
        # reservan recursos que requieran limpieza.
        pass

    def __enter__(self) -> "Sensor":
        """Permite usar el sensor con 'with ... as sensor:'.

        Al entrar al bloque 'with', devolvemos el propio sensor.
        """
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        """Se ejecuta al salir del bloque 'with', incluso si hay error.

        Llama a `close()` para garantizar que los recursos se liberan
        aunque el programa falle dentro del bloque.
        """
        self.close()
