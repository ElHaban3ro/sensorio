"""Driver para el sensor ultrasónico HC-SR04.

El HC-SR04 mide distancia por tiempo de vuelo del sonido:
  1) Le mandamos un pulso de 10 µs en el pin TRIG.
  2) El sensor emite 8 ciclos de ultrasonido (40 kHz) y pone ECHO en alto.
  3) Cuando detecta el eco del sonido rebotado, baja ECHO.
  4) La duración del pulso alto en ECHO es proporcional a la distancia.

Uso típico:

    from sensorlib import HCSR04

    with HCSR04(trig_pin=7, echo_pin=11) as sensor:
        distancia_cm = sensor.read()
"""

import time

# 'gpiod' es la librería que habla con el kernel Linux vía /dev/gpiochipN.
import gpiod
from gpiod.line import Direction, Value

# Importamos la tabla de mapeo de pines físicos y la clase base.
# Usamos imports absolutos (desde la raíz 'sensorlib.') para que el
# módulo funcione igual ejecutándose directamente o como paquete.
from sensorlib.pinout import resolve_pin
from sensorlib.sensors.base import Sensor


class HCSR04(Sensor):
    """Sensor ultrasónico de distancia HC-SR04.

    Atributos de clase:
        name: nombre descriptivo (mostrado como "HC-SR04").
        SOUND_CM_PER_US: centímetros recorridos por el sonido en un
            microsegundo, ya dividido entre 2 (ida y vuelta). El sonido
            viaja a ~343 m/s ≈ 0.0343 cm/µs; como mide el eco, dividimos
            entre 2 para obtener la distancia al objeto.
    """

    name = "HC-SR04"
    SOUND_CM_PER_US = 0.0343 / 2

    def __init__(
        self,
        trig_pin: int,
        echo_pin: int,
        timeout_s: float = 0.04,
    ) -> None:
        """Inicializa el sensor y reserva los pines GPIO.

        Argumentos:
            trig_pin: pin FÍSICO del header conectado a TRIG del sensor.
            echo_pin: pin FÍSICO del header conectado a ECHO del sensor.
            timeout_s: tiempo máximo en segundos para esperar el eco.
                Por defecto 40 ms (suficiente para ~6.8 m de ida+vuelta,
                muy por encima del alcance real del HC-SR04 de ~4 m).

        Lanza:
            ValueError: si algún pin no es GPIO válido, o si TRIG y ECHO
                están en `/dev/gpiochip` distintos (gpiod no permite
                mezclar chips en la misma reserva de líneas).
        """
        # Convertimos el número de pin físico al par (chip, línea) que
        # entiende gpiod. Si el pin no es GPIO, resolve_pin lanza error.
        trig_chip, self._trig_line = resolve_pin(trig_pin)
        echo_chip, self._echo_line = resolve_pin(echo_pin)

        # gpiod pide todas las líneas de una sola reserva en el mismo
        # chip; si TRIG y ECHO están en chips distintos haría falta hacer
        # dos reservas separadas. Lo dejamos fuera por simplicidad —
        # en la práctica pin 7 y 11 están ambos en gpiochip1.
        if trig_chip != echo_chip:
            raise ValueError(
                f"TRIG (pin {trig_pin}) y ECHO (pin {echo_pin}) están en "
                f"chips distintos ({trig_chip} vs {echo_chip}). "
                "Elige pines que compartan el mismo gpiochip."
            )

        # Guardamos valores para usarlos luego.
        self._chip = trig_chip
        self._timeout_s = timeout_s

        # Reservamos las dos líneas: TRIG como salida (empieza en bajo),
        # ECHO como entrada. El objeto devuelto nos permite leer/escribir
        # y debe liberarse con .release() al terminar.
        self._request = gpiod.request_lines(
            self._chip,
            consumer="hcsr04",
            config={
                self._trig_line: gpiod.LineSettings(
                    direction=Direction.OUTPUT,
                    output_value=Value.INACTIVE,
                ),
                self._echo_line: gpiod.LineSettings(
                    direction=Direction.INPUT,
                ),
            },
        )

        # Pequeña pausa para que el sensor se estabilice tras encender.
        time.sleep(0.1)

    def read(self) -> float | None:
        """Realiza una medición y devuelve la distancia en centímetros.

        Devuelve:
            float: distancia en cm si se recibió eco.
            None:  si el eco no llegó dentro del tiempo máximo
                   (objeto fuera de rango o no hubo reflexión).
        """
        # --- Paso 1: disparo (pulso de 10 µs en TRIG) ---
        # Nos aseguramos de empezar desde 0 para que el flanco de subida
        # sea limpio.
        self._request.set_value(self._trig_line, Value.INACTIVE)
        time.sleep(0.000002)  # 2 µs de margen

        # Flanco de subida: el sensor detecta el inicio del disparo.
        self._request.set_value(self._trig_line, Value.ACTIVE)
        time.sleep(0.00001)   # 10 µs (mínimo por la hoja de datos)
        # Flanco de bajada: termina el disparo.
        self._request.set_value(self._trig_line, Value.INACTIVE)

        # --- Paso 2: esperar a que ECHO suba a alto ---
        # Marca el instante en que el sensor empieza a medir el eco.
        deadline = time.monotonic() + self._timeout_s
        while self._request.get_value(self._echo_line) == Value.INACTIVE:
            if time.monotonic() > deadline:
                # Nunca subió: no hubo eco válido.
                return None
        t_start = time.monotonic()

        # --- Paso 3: esperar a que ECHO baje ---
        # La duración del pulso alto es proporcional a la distancia.
        deadline = t_start + self._timeout_s
        while self._request.get_value(self._echo_line) == Value.ACTIVE:
            if time.monotonic() > deadline:
                # Se quedó atascado en alto: lectura inválida.
                return None
        t_end = time.monotonic()

        # --- Paso 4: convertir duración a distancia ---
        # (t_end - t_start) está en segundos; pasamos a microsegundos
        # multiplicando por 1.000.000, y aplicamos la constante cm/µs.
        duracion_us = (t_end - t_start) * 1_000_000
        return duracion_us * self.SOUND_CM_PER_US

    def read_average(self, n: int = 5, descartar_fallos: bool = True) -> float | None:
        """Hace `n` mediciones y devuelve la media.

        Útil para suavizar lecturas ruidosas (el HC-SR04 puede dar
        valores erráticos, sobre todo alimentado a 3.3V).

        Argumentos:
            n: número de mediciones a promediar.
            descartar_fallos: si True, ignora las mediciones None
                (sin eco) y promedia solo las válidas. Si False,
                devuelve None en cuanto falle alguna.

        Devuelve:
            float con la media en cm, o None si no hubo suficientes
            lecturas válidas.
        """
        lecturas: list[float] = []
        for _ in range(n):
            d = self.read()
            if d is None:
                # Si no queremos descartar fallos, abortamos al primer None.
                if not descartar_fallos:
                    return None
            else:
                lecturas.append(d)
            # Pequeña pausa entre lecturas para evitar interferencia
            # entre ecos consecutivos (mínimo recomendado: 60 ms).
            time.sleep(0.06)

        # Si no conseguimos ninguna lectura válida, devolvemos None.
        if not lecturas:
            return None

        # sum(...) / len(...) es la media aritmética.
        return sum(lecturas) / len(lecturas)

    def close(self) -> None:
        """Libera los pines GPIO reservados por el constructor.

        Se llama automáticamente al salir de un bloque 'with', o
        manualmente si no se usó 'with'.
        """
        # `release()` devuelve el control de los pines al kernel para
        # que otros procesos puedan usarlos. Protegemos con try/except
        # por si el objeto nunca se llegó a crear (error en __init__).
        try:
            self._request.release()
        except AttributeError:
            # Nunca se creó self._request (el __init__ falló antes).
            pass
