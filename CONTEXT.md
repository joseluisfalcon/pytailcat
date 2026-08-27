# Contexto del Proyecto: `pytailcat`

Este documento contiene la memoria técnica, el historial de decisiones, la arquitectura implementada y la hoja de ruta del proyecto `pytailcat` para garantizar la continuidad del desarrollo entre sesiones y agentes.

---

## 1. Identificadores de Sesión y Trazabilidad

- **ID de Conversación en Antigravity IDE**: `6f454946-8d3f-4e1b-83c7-9b34ef217830`
- **Ruta de artefactos y memoria del agente**:
  `/home/falcon/.gemini/antigravity-ide/brain/6f454946-8d3f-4e1b-83c7-9b34ef217830/`
- **Documentos generados en la sesión**:
  - `informe_viabilidad_tailcat.md`: Estudio detallado de viabilidad técnica y análisis de dependencias de Go.
  - `implementation_plan.md`: Plan de implementación aprobado por el usuario.
  - `walkthrough.md`: Resumen exhaustivo de la implementación y pruebas de verificación.
- **Ruta del Proyecto**: `/home/falcon/git/pytailcat`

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

### Entorno y Herramientas:
- **Gestor**: `uv` (v0.11.3).
- **Virtualenv**: `.venv/` en la raíz del proyecto (Python 3.11).
- **Activación rápida**: Symlink `activate -> .venv/bin/activate`.

### Estructura de Archivos:
- [`pyproject.toml`](pyproject.toml): Configuración estándar PEP 621 (`hatchling`) con punto de entrada `tailcat = "pytailcat.cli:main"`.
- [`src/pytailcat/__init__.py`](src/pytailcat/__init__.py):
  - `__version__ = "0.1.0"`.
  - `get_bin_path()`: Localiza el binario ejecutable para el sistema y arquitectura actual.
  - `run(args, ...)`: Wrapper flexible sobre `subprocess.run()`.
  - `ServerProcess`: Gestor de ciclo de vida de un servidor tailcat en segundo plano. Lee automáticamente el token `tcom...` en JSON vía `--json`.
  - `HAS_NATIVE_CFFI = False` (preparado para la Fase 2).
- [`src/pytailcat/cli.py`](src/pytailcat/cli.py): CLI que ejecuta `os.execv` en Linux/macOS o llamada directa en Windows.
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
- [`tests/test_cli.py`](tests/test_cli.py): 5 pruebas con `pytest` (100% pasadas en 0.39s).
- [`.github/workflows/release.yml`](.github/workflows/release.yml): CI/CD con GitHub Actions para publicar en PyPI con Trusted Publishing (OIDC) al crear tags `v*`.
- [`README.md`](README.md): Documentación completa con guía de CLI, API Python y arquitectura.
- [`LICENSE`](LICENSE): BSD 3-Clause.

---

## 4. Guía Rápida de Publicación en PyPI

1. Tener cuenta y API Token en [pypi.org](https://pypi.org/account/).
2. Desde la terminal en `/home/falcon/git/pytailcat`:
   ```bash
   uv publish --token pypi-TU_TOKEN_OFICIAL
   ```
3. El paquete queda publicado en `https://pypi.org/project/pytailcat/`.

---

## 5. Estrategia de Repositorio en GitHub

- **Decisión**: Crear un repositorio **NUEVO e independiente** en GitHub (`pytailcat`), **NO un fork** de `tailscale/tailcat`, ya que pertenece al ecosistema Python.
- **Gestión del código Go original**:
  - Forma recomendada: como submódulo Git (`git submodule add https://github.com/tailscale/tailcat tailcat`). El workflow de GitHub Actions ya tiene `submodules: recursive`.
  - Forma alternativa: monorepo integrado borrando `tailcat/.git`.
- **Subida al remoto sin mover carpetas**:
  ```bash
  git remote add origin git@github.com:TU_USUARIO/pytailcat.git
  git branch -M main
  git add .
  git commit -m "feat: initial release of pytailcat"
  git push -u origin main
  ```

---

## 6. Hoja de Ruta para la Fase 2 (Opción A: Bindings CFFI)

Cuando se desee dar el siguiente paso para soportar `socket` / `asyncio` directos en memoria:
1. Crear en `tailcat/` un archivo `c_api.go` con directivas `//export`.
2. Compilar con `go build -buildmode=c-shared -o libtailcat.so`.
3. Crear en `src/pytailcat/native.py` un binding con `cffi`.
4. Conectar los canales de red de Go a descriptores de socket o pipes Unix accesibles por `socket.fromfd()` o `asyncio.open_connection()`.
5. Activar `HAS_NATIVE_CFFI = True`.
