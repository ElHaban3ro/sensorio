"""Demos ejecutables por sensor.

Cada módulo de esta carpeta muestra cómo usar un sensor concreto de la
librería `sensorio`. Un demo se puede ejecutar de dos formas:

    # Directamente (usa _bootstrap para encontrar 'sensorio'):
    sudo .venv/bin/python3 demos/ultrasonic.py

    # Vía el lanzador de la raíz del proyecto:
    sudo .venv/bin/python3 main.py ultrasonic

Convención: cada demo expone una función `main()` sin argumentos, y el
lanzador (`main.py`) la localiza por el nombre del módulo.
"""
