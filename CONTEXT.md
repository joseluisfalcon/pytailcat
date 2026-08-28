# Contexto del Proyecto: `pytailcat`

Este documento contiene la memoria técnica completa, el historial de decisiones, la arquitectura implementada, los comandos para configurar el entorno en un equipo nuevo y la hoja de ruta del proyecto `pytailcat` para garantizar la continuidad fluida del desarrollo entre sesiones y máquinas.

---

## 1. Identificadores de Sesión y Repositorio

- **ID de Conversación en Antigravity IDE**: `6f454946-8d3f-4e1b-83c7-9b34ef217830`
- **Repositorio Oficial en GitHub**: [https://github.com/joseluisfalcon/pytailcat](https://github.com/joseluisfalcon/pytailcat)
- **Ruta de artefactos y memoria del agente**:
  `/home/falcon/.gemini/antigravity-ide/brain/6f454946-8d3f-4e1b-83c7-9b34ef217830/`
- **Documentos generados en la sesión**:
  - `informe_viabilidad_tailcat.md`: Estudio detallado de viabilidad técnica y análisis de dependencias de Go.
  - `implementation_plan.md`: Plan de implementación aprobado por el usuario.
  - `walkthrough.md`: Resumen exhaustivo de la implementación y pruebas de verificación.
- **Ruta local original**: `/home/falcon/git/pytailcat`

---

## 2. Origen del Proyecto y Estudio de Viabilidad

El objetivo del usuario es crear un port / paquete en Python de **`tailcat`** (herramienta de Tailscale escrita en Go que proporciona túneles WireGuard® P2P con NAT traversal automático y sin servidor de coordinación), de modo que pueda instalarse directamente desde la tienda de **PyPI** con:
```bash
pip install pytailcat
```

### Hallazgo Clave del Estudio Técnico:
- `tailcat` tiene ~4.800 líneas de código propio en Go, pero depende de **529 paquetes compilados** (~30 MB).
- **Por qué NO es viable reescribir todo a Python puro**: `tailcat` funciona **sin root** y **sin interfaces virtuales `tun0`** en el sistema operativo gracias a **Google gVisor** (`gvisor.dev/gvisor/pkg/tcpip`), una implementación completa de la pila TCP/IP en espacio de usuario, y **`magicsock`** de Tailscale (NAT traversal con STUN y switching dinámico entre DERP y UDP directo). No existen equivalentes funcionales en Python puro.
- **Solución elegida (Estrategia en 2 Fases)**:
  - **Fase 1 (Opción B - Completada)**: Empaquetar el binario nativo compilado dentro de *Platform Wheels* de Python (`.whl`) para PyPI, con CLI transparente y API de control en Python mediante `uv`.
  - **Fase 2 (Opción A - Próxima)**: Compilar el core de Go como biblioteca dinámica compartida en C (`c-shared`) y exponer una API en memoria mediante `cffi` para interactuar con sockets y `asyncio` sin subprocesos.

---

## 3. Estado Actual de la Implementación (Fase 1 Completada)

### Estructura de Archivos del Proyecto:
- [`.gitmodules`](.gitmodules): Configuración del submódulo Git que enlaza `tailcat/` con `https://github.com/tailscale/tailcat`.
- [`pyproject.toml`](pyproject.toml): Configuración estándar PEP 621 (`hatchling`) con punto de entrada de consola `tailcat = "pytailcat.cli:main"`.
- [`src/pytailcat/__init__.py`](src/pytailcat/__init__.py):
  - `__version__ = "0.1.0"`.
  - `get_bin_path()`: Localiza el binario ejecutable nativo para el sistema y arquitectura actual. Incluye verificación de cabeceras mágicas (`ELF`, `Mach-O`, `PE`) y auto-compilación al vuelo en desarrollo si Go está instalado.
  - `run(args, ...)`: Wrapper flexible sobre `subprocess.run()`.
  - `ServerProcess`: Gestor de ciclo de vida de un servidor tailcat en segundo plano. Lee automáticamente el token `tcom...` en JSON vía `--json`.
  - `HAS_NATIVE_CFFI = False` (preparado para la Fase 2).
- [`src/pytailcat/cli.py`](src/pytailcat/cli.py): CLI que ejecuta `os.execv` en Linux/macOS o llamada directa en Windows con salvaguarda contra recursión infinita.
- [`src/pytailcat/__main__.py`](src/pytailcat/__main__.py): Permite `python -m pytailcat`.
- [`scripts/build_binaries.py`](scripts/build_binaries.py):
  - Modo `--local`: Compila para el host actual en `src/pytailcat/bin/tailcat` con `CGO_ENABLED=0`.
  - Modo `--all`: Compilación cruzada para los 5 targets oficiales y empaquetado en `dist/`:
    1. `pytailcat-0.1.0-py3-none-manylinux_2_17_x86_64.whl` (Linux x86_64)
    2. `pytailcat-0.1.0-py3-none-manylinux_2_17_aarch64.whl` (Linux ARM64 / RPi)
    3. `pytailcat-0.1.0-py3-none-macosx_11_0_arm64.whl` (Mac Apple Silicon M1-M4)
    4. `pytailcat-0.1.0-py3-none-macosx_10_9_x86_64.whl` (Mac Intel)
    5. `pytailcat-0.1.0-py3-none-win_amd64.whl` (Windows x86_64)
    6. `pytailcat-0.1.0.tar.gz` (sdist)
- [`tests/test_cli.py`](tests/test_cli.py): 5 pruebas con `pytest` (100% pasadas).
- [`.github/workflows/release.yml`](.github/workflows/release.yml): CI/CD con GitHub Actions para publicar en PyPI con Trusted Publishing (OIDC) al crear tags `v*`.
- [`README.md`](README.md): Documentación principal en inglés (versión por defecto para GitHub y PyPI).
- [`README.es.md`](README.es.md): Versión completa en español. Ambos archivos mantienen enlaces de navegación mutuos en la cabecera y deben actualizarse de forma sincronizada.
- [`LICENSE`](LICENSE): BSD 3-Clause.

### Correcciones Críticas Realizadas:
1. **Commit `2aeb9f4` (Recursión infinita)**:
   - Al clonar en limpio o hacer `pip install -e .` sin compilar previamente el binario nativo, `shutil.which("tailcat")` encontraba el propio script wrapper `.venv/bin/tailcat`, provocando un bucle de recursión infinita en `os.execv`.
   - Solución: validación de cabeceras mágicas reales (`\x7fELF`, `MZ`, `Mach-O`), salvaguarda en `cli.py` y auto-compilación local de Go.
2. **Versión 0.1.1 (Permisos de ejecución al instalar desde wheels de pip)**:
   - Al desempaquetar wheels, `pip` suele aplicar la máscara de permisos del sistema (`0664`), eliminando el bit de ejecución (`+x`) del archivo `bin/tailcat`. `os.access(..., os.X_OK)` fallaba con "binary not found".
   - Solución: `_is_executable_binary` detecta la cabecera ELF/Mach-O y restaura automáticamente el bit `+x` (`chmod +x`) de forma transparente en tiempo de ejecución. Además se añadió `create_system = 3` (Unix) en el generador de zipfiles y soporte estándar PEP 517 para `PKG-INFO` en el sdist.
3. **Recursión infinita en Windows (`.venv/Scripts/tailcat.exe`)**:
   - En Windows, `uv` y `pip` generan los entry points de consola como ejecutables Win32 compilados (`.venv/Scripts/tailcat.exe` con cabecera `MZ`).
   - `shutil.which("tailcat.exe")` encontraba ese lanzador de Python en el PATH, y como tenía cabecera `MZ`, `_is_executable_binary` lo consideraba un binario nativo válido y lo ejecutaba, provocando un bucle de subprocesos infinito.
   - Solución: función `_is_python_launcher` que descarta cualquier ejecutable situado en carpetas `Scripts` o `bin` dentro de `sys.prefix`, y salvaguarda reforzada en `cli.py`.
4. **Versión 0.1.2 (Falso positivo en salvaguarda al instalar desde wheel)**:
   - Al instalar el wheel en Windows, el binario nativo queda en `.venv/Lib/site-packages/pytailcat/bin/tailcat.exe`. La salvaguarda de recursión comprobaba si la carpeta padre se llamaba `bin`, bloqueando por error el propio binario empaquetado legítimo.
   - Solución: comprobar explícitamente si la ruta está dentro de `site-packages`. Si está en `site-packages`, nunca es un lanzador y se ejecuta con normalidad.
5. **Versión 0.1.4 (Soporte de `tailcat ssh` en Windows)**:
   - `tailcat/cmd/tailcat/ssh.go` utilizaba `syscall.Exec(sshExe, argv, os.Environ())` para reemplazar el proceso actual por `ssh`.
   - En Windows, la llamada POSIX `exec()` no existe a nivel de kernel, y Go devuelve el error `failed to exec: not supported by windows`.
   - Solución: en Windows (`runtime.GOOS == "windows"`), invocar `exec.Command` conectado a `os.Stdin/Stdout/Stderr`, ejecutarlo con `cmd.Run()` y propagar el código de salida exacto (`os.Exit(exitErr.ExitCode())`). Además, se normaliza la ruta del ejecutable en `ProxyCommand` usando `filepath.ToSlash(exe)` y comillas por si la ruta contiene espacios. Se añadió la función `apply_submodule_patches()` en `build_binaries.py` para asegurar que este parche se aplique siempre antes de compilar.

---

## 4. Guía para Clonar y Compilar en un Equipo Nuevo (`k1`)

Cuando abras el proyecto en el ordenador nuevo:

### Paso 1: Clonar el repositorio con sus submódulos
```bash
git clone --recursive https://github.com/joseluisfalcon/pytailcat.git
cd pytailcat

# (Si ya lo habías clonado sin --recursive, inicializa el submódulo tailcat):
git submodule update --init --recursive
```

### Paso 2: Crear el entorno virtual con `uv`
```bash
uv venv .venv
source .venv/bin/activate

# Crear acceso directo opcional 'activate':
ln -s .venv/bin/activate activate
```

### Paso 3: Compilar el binario local e instalar en modo editable
```bash
# Compilar el binario nativo de Go para el sistema actual:
uv run python scripts/build_binaries.py --local

# Instalar pytailcat y herramientas de testing:
uv pip install -e ".[dev]"
```

### Paso 4: Validar con la suite de pruebas
```bash
uv run pytest tests/ -v
# (Deben pasar 5/5 tests)

# Comprobar el CLI directamente:
tailcat --help
tailcat --readme
```

### Paso 5: Generar todos los *wheels* multiplataforma (Opcional)
```bash
uv run python scripts/build_binaries.py --all
ls -lh dist/
```

---

## 5. Guía de Publicación en PyPI

1. Registrar cuenta y generar API Token en [pypi.org/account/](https://pypi.org/account/).
2. Desde la terminal en la raíz del proyecto:
   ```bash
   uv publish --token pypi-TU_TOKEN_OFICIAL
   ```
3. El paquete queda publicado y disponible mundialmente en `https://pypi.org/project/pytailcat/`.
4. A partir de ese momento, cualquier usuario puede instalarlo con:
   ```bash
   pip install pytailcat
   ```

---

## 6. Hoja de Ruta para la Fase 2 (Opción A: Bindings CFFI)

Cuando se desee continuar hacia la integración de llamadas en memoria sin subprocesos:
1. Crear en `tailcat/` el archivo `c_api.go` exportando funciones con `//export`:
   - `TailcatStartServer`
   - `TailcatDial`
   - `TailcatClose`
2. Compilar como librería compartida: `go build -buildmode=c-shared -o libtailcat.so`.
3. Implementar en `src/pytailcat/native.py` los bindings con `cffi`.
4. Conectar los canales de red a sockets de Python (`socket.fromfd()` o `asyncio.open_connection()`).
5. Activar `HAS_NATIVE_CFFI = True`.
