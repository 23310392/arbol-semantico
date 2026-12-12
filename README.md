# Sistema Experto — Árbol Semántico (Tableau), Encadenamiento y Voz

Aplicación de escritorio en Python (`tkinter`) para evaluar bases de conocimiento en lógica proposicional mediante **Árboles Semánticos (Tableaux)**, **Encadenamiento hacia Adelante y hacia Atrás**, carga de ejemplos desde archivos `.txt` e **interfaz de voz bidireccional** con explicaciones en lenguaje natural.

## Requisitos previos

* **Python 3.10 o superior** (en Windows, asegúrate de marcar la opción *Add Python to PATH* durante la instalación).
* **Micrófono** funcional (para el dictado de reglas, hechos y preguntas).
* **Conexión a internet** (requerida por `SpeechRecognition` al usar el reconocedor de voz de Google en español `es-MX`).
* **Sistema operativo:** compatible con Windows, macOS y Linux (en Windows se incluye compatibilidad con `pythoncom` y respaldo de voz nativo con `System.Speech`).

## Dependencias

| Librería | Comando `pip` | Estado | Función |
| :--- | :--- | :--- | :--- |
| `SpeechRecognition` | `SpeechRecognition` | Recomendada (voz) | Convierte voz a texto (micrófono → reglas/preguntas). |
| `pyttsx3` | `pyttsx3` | Recomendada (voz) | Convierte texto a voz (respuestas y explicaciones habladas). |
| `PyAudio` | `pyaudio` | Audio (opción 1) | Backend por defecto para capturar el micrófono con `sr.Microphone()`. |
| `sounddevice` + `numpy` | `sounddevice numpy` | Audio (opción 2) | Respaldo automático si `PyAudio` no está instalado o falla al compilar. |
| `pywin32` | `pywin32` | Recomendada en Windows | Provee `pythoncom` para inicializar `pyttsx3` en hilos secundarios sin bloqueos. |
| `graphviz` | `graphviz` | Opcional | Renderizado profesional del árbol semántico en PNG (si falta, usa dibujo nativo en `Canvas`). |
| `tkinter` | *Incluida en Python* | Obligatoria | Interfaz gráfica de escritorio. |

## Instalación

Clona o descarga el repositorio y ejecuta los comandos desde tu terminal (en la carpeta del proyecto).

### 1. Instalación recomendada (Windows con PyAudio)

```powershell
python -m pip install --upgrade pip
python -m pip install SpeechRecognition pyttsx3 pyaudio pywin32 graphviz
```

### 2. Alternativa si `pyaudio` falla al instalar

En versiones recientes de Python en Windows (por ejemplo 3.13+) es común que `pyaudio` falle si no tienes instalados los *Visual C++ Build Tools*. El proyecto incluye respaldo automático con `sounddevice` y `numpy`:

```powershell
python -m pip install SpeechRecognition pyttsx3 sounddevice numpy pywin32 graphviz
```

### 3. Linux / macOS

Si usas Linux y aparece `ModuleNotFoundError: No module named 'tkinter'`, instala `tkinter` y las librerías de audio del sistema antes de instalar los paquetes de Python:

```bash
# Ubuntu / Debian
sudo apt update
sudo apt install python3-tk portaudio19-dev espeak graphviz
python3 -m pip install SpeechRecognition pyttsx3 pyaudio graphviz
```

## Opcional: `requirements.txt`

Puedes crear un archivo `requirements.txt` en la raíz del repositorio con este contenido:

```text
SpeechRecognition
pyttsx3
sounddevice
numpy
graphviz
pywin32; sys_platform == "win32"
```

E instalar todo en un solo paso:

```bash
python -m pip install -r requirements.txt
```

*(Si prefieres usar `PyAudio` en lugar de `sounddevice`, añade `pyaudio` a la lista).*

## Configuración opcional de Graphviz

El paquete `pip install graphviz` es solo la interfaz de Python. Para renderizar y exportar el árbol semántico en `.png`, también necesitas el programa Graphviz instalado en el sistema y agregado al `PATH`:

* **Windows:** instala desde el instalador oficial de Graphviz (marcando *Add Graphviz to the system PATH*) o con `winget`:
  ```powershell
  winget install Graphviz.Graphviz
  ```
* **macOS:**
  ```bash
  brew install graphviz
  ```
* **Linux (Ubuntu/Debian):**
  ```bash
  sudo apt install graphviz
  ```

Si no instalas Graphviz, la aplicación seguirá funcionando y dibujará el árbol directamente en el lienzo nativo de `tkinter` (con exportación en formato `.ps`).

## Cómo ejecutar

```bash
python Prueba1.py
```

## Solución de problemas comunes

* **`Could not find PyAudio; check installation`:** instala `pyaudio` o utiliza el respaldo ejecutando `python -m pip install sounddevice numpy`.
* **El sistema escucha pero no responde en voz (Windows):** verifica que `pywin32` esté instalado (`python -m pip install pywin32`) y que el volumen del sistema no esté silenciado. Si `pyttsx3` falla, el código intenta usar automáticamente `System.Speech` de Windows.
* **No detecta el micrófono:** revisa en la configuración de privacidad de tu sistema que las aplicaciones de escritorio / terminal tengan permiso para acceder al micrófono.
* **El árbol no aparece con Graphviz:** reinicia tu terminal o VS Code después de instalar Graphviz para que reconozca la variable `PATH`.
