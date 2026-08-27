<p align="center">
  <a href="README.md">English</a> · <b>Español</b>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/joseluisfalcon/pytailcat/main/assets/tailcat.png" alt="Tailcat" width="140" height="165">
</p>

<p align="center">
  <em>"Tailscale without Tailscale, for Python"</em>
</p>

<p align="center">
  <a href="https://pypi.org/project/pytailcat/"><img src="https://img.shields.io/pypi/v/pytailcat.svg?color=blue" alt="PyPI version"></a>
  <a href="https://pypi.org/project/pytailcat/"><img src="https://img.shields.io/pypi/pyversions/pytailcat.svg" alt="Python Versions"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-BSD--3--Clause-green.svg" alt="License"></a>
</p>

---

# pytailcat

**`pytailcat`** es la distribución y librería para Python de [**Tailcat**](https://github.com/tailscale/tailcat), una canalización de red punto a punto (P2P) de código abierto construida sobre el plano de datos de Tailscale (`magicsock`), que proporciona cifrado WireGuard® de extremo a extremo y traspaso automático de NAT **sin necesidad de una cuenta de Tailscale, permisos de root ni un servidor de coordinación**.

Al instalarse mediante `pip` o `uv`, `pytailcat` incluye binarios nativos precompilados e independientes para tu sistema operativo y arquitectura de CPU exactos, permitiendo usar de inmediato el comando `tailcat` en tu terminal junto a una API de gestión en Python.

---

## Características Principales

- 🚀 **Instalación en 1 segundo**: No requiere tener Go ni compiladores de C instalados.
- 🔒 **Cifrado WireGuard® de extremo a extremo**: Túneles punto a punto directos mediante Noise IK.
- 🌐 **Traspaso de NAT automático (`magicsock`)**: Salta firewalls y NATs simétricos mediante STUN y relés DERP públicos o privados; se actualiza a conexión UDP directa automáticamente cuando es posible.
- 🛡️ **Sin permisos de Administrador (`root`)**: Utiliza una pila de red TCP/IP completa en espacio de usuario (Google gVisor), sin alterar tablas de rutas ni crear interfaces `tun0` en el kernel.
- 📦 **Multiplataforma**: *Wheels* binarios oficiales para Linux (x86_64 y ARM64), macOS (Intel y Apple Silicon M1-M4) y Windows (x86_64).

---

## Instalación

Con **`pip`**:
```bash
pip install pytailcat
```

Con **`uv`**:
```bash
uv add pytailcat
```

---

## Uso desde la Terminal (CLI)

Al instalar `pytailcat`, el comando `tailcat` queda disponible directamente en tu terminal:

### 1. Tubería simple de stdin / stdout entre dos máquinas
En la máquina **servidor**:
```bash
$ tailcat
# Selected bootstrap relay region 302, San Francisco
# 🐈 Server listening with new address: tcomFwWCCcjS5nKNqAod034nWoJZW0LZqDhhC8U_dKdnDRYQ8uNGFpGQEu
```

En la máquina **cliente**:
```bash
$ echo "Hola a través de WireGuard!" | tailcat tcomFwWCCcjS5nKNqAod034nWoJZW0LZqDhhC8U_dKdnDRYQ8uNGFpGQEu
```
¡El texto aparecerá de inmediato en la terminal del servidor!

### 2. Transferir archivos con progreso en tiempo real (usando `dd`)
Puedes transferir archivos completos entre dos máquinas y monitorear la velocidad y progreso en tiempo real encadenando `dd status=progress`.

> **Importante**: Ejecuta siempre primero el comando en el **receptor** (`tailcat | dd of=...`) para que Tailcat inicie la escucha y genere el token de conexión necesario. Después, usa ese token en la máquina **emisora**.

**Paso 1: En la máquina receptora (inicia el servidor y espera los datos):**
```bash
tailcat | dd of=archivo_recibido.iso status=progress bs=1M
# Selected bootstrap relay region 303, Frankfurt
# 🐈 Server listening with new address: tcomFwWCCcjS5nKNqAod034n...
```
*(Tailcat muestra el token de conexión por stderr para que puedas copiarlo, mientras redirige los datos entrantes de stdout directamente a `dd`)*.

**Paso 2: En la máquina emisora (se conecta usando el token y envía el archivo):**
```bash
dd if=mi_archivo.iso status=progress bs=1M | tailcat tcomFwWCCcjS5nKNqAod034n...
```
Ambas terminales mostrarán estadísticas de transferencia en vivo (bytes transferidos, tiempo transcurrido y velocidad en MB/s).

### 3. Exponer un puerto local a través del túnel
Servidor:
```bash
tailcat --serve=8080
```
Cliente:
```bash
tailcat tcXXXXXXXXX 8080
```

### 4. Servidor SSH sin contraseña
```bash
tailcat --serve=no-auth-ssh
```
Cliente:
```bash
tailcat ssh tcXXXXXXXXX
```

### 5. Modo Proxy SOCKS5
Enruta el tráfico de cualquier comando a través del túnel seguro:
```bash
tailcat socks <token> curl http://server.tailcat:8080/
```

### 6. Probar conectividad y actualizar a ruta UDP directa
```bash
tailcat ping --until-direct <token>
```

---

## Uso desde Python (`import pytailcat`)

Además del comando CLI, `pytailcat` incluye clases y utilidades para controlar Tailcat desde tus propios scripts de Python:

### Iniciar un servidor en segundo plano
```python
from pytailcat import ServerProcess

# Iniciar servidor exponiendo el puerto local 8080
with ServerProcess(serve="8080") as server:
    print(f"Servidor listo! Token de conexión: {server.token}")
    # El servidor se mantendrá activo dentro del bloque 'with'
    input("Presiona Enter para detener el servidor...")

print("Servidor detenido.")
```

### Ejecutar comandos de Tailcat mediante la API
```python
import pytailcat

# Ejecutar el comando tailcat y capturar su salida
res = pytailcat.run(["parse", "tcomFwWCCcjS5n..."], capture_output=True)
print("Información del token:")
print(res.stdout)
```

---

## Arquitectura de Distribución (Wheels de PyPI)

`pytailcat` resuelve la complejidad de empaquetar Go en Python mediante *Platform Wheels* (`.whl`) precompilados conformes a PEP 427:

| Plataforma | Arquitectura | Wheel Tag | Binario incluido |
| :--- | :--- | :--- | :--- |
| **Linux** | x86_64 (Intel/AMD) | `manylinux_2_17_x86_64` | `tailcat` (estático) |
| **Linux** | aarch64 (ARM 64-bit / RPi) | `manylinux_2_17_aarch64` | `tailcat` (estático) |
| **macOS** | arm64 (Apple Silicon M1-M4)| `macosx_11_0_arm64` | `tailcat` |
| **macOS** | x86_64 (Intel) | `macosx_10_9_x86_64` | `tailcat` |
| **Windows** | x86_64 (64-bit) | `win_amd64` | `tailcat.exe` |

Cuando un usuario final hace `pip install pytailcat`, el gestor de paquetes de Python descarga exclusivamente el archivo correspondiente a su máquina y lo instala en milisegundos.

---

## Desarrollo Local y Compilación

Si deseas colaborar o compilar el proyecto tú mismo utilizando **`uv`**:

### 1. Clonar y crear entorno virtual
```bash
git clone --recursive https://github.com/joseluisfalcon/pytailcat.git
cd pytailcat
uv venv .venv
source .venv/bin/activate
```

### 2. Compilar binario local e instalar en modo editable
```bash
# Compila el binario local para tu host
uv run python scripts/build_binaries.py --local

# Instala pytailcat y herramientas de test
uv pip install -e ".[dev]"
```

### 3. Ejecutar suite de pruebas
```bash
uv run pytest tests/ -v
```

### 4. Compilar todos los wheels multiplataforma
```bash
uv run python scripts/build_binaries.py --all
ls -lh dist/
```

---

## Hoja de Ruta (Roadmap)

- [x] **Fase 1 (Completada - Opción B)**: 
  - Empaquetado multiplataforma en *wheels* de PyPI.
  - Comando CLI `tailcat` transparente con soporte para todas las opciones originales.
  - Helper `ServerProcess` y función `run()` para Python.
  - CI/CD automatizado en GitHub Actions para publicación en PyPI.
- [ ] **Fase 2 (Próxima - Opción A)**:
  - Wrapper en Go C-Shared (`libtailcat.so` / `.dll`).
  - Bindings en memoria con `cffi` para interactuar con streams TCP de Python (`socket` y `asyncio`) directamente en memoria sin subprocesos.

---

## Licencia

Este proyecto está bajo la licencia **BSD 3-Clause License**, idéntica a la licencia original de Tailscale / Tailcat. Consulta el archivo [LICENSE](LICENSE) para más detalles.
