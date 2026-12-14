# Fase 5.4.1 · Entorno portable del Game Builder

La Fase 5.4.1 deja una referencia reproducible en macOS ARM64 y un perfil
de dependencias Windows x64 listo para inspeccionar. En macOS se validaron
la preparación offline, la compilación limpia del NRO y una canción
completa en Switch. La Fase 5.4.2 empieza con la preparación y la primera
compilación nativa en Windows x64.

## Preparación

`tools/game_builder_env.py` resuelve el perfil del host, prepara un prefijo
de usuario y ejecuta los CLI existentes. En macOS ARM64,
`tools/bootstrap_game_builder.sh` arranca con el Python fijado en el catálogo
usando utilidades del sistema. El comando `build` ejecuta
`tools/build_user_nro.py --native-toolchain`. El comando `sdk` invoca
`tools/build_runtime_sdk.py` con el baseline Docker para el flujo local de
mantenimiento del SDK.

El catálogo fija las versiones, los tamaños y SHA-256 de las descargas.
El caché usa el digest como clave. Las descargas parciales se descartan y
solo se incorporan los archivos que pasan la verificación completa. Los
prefijos se preparan antes de hacerlos visibles. Antes de reutilizar un
prefijo se verifica su inventario de archivos. Si se corrompe, se repone
desde los archivos verificados y se conserva la copia defectuosa en
cuarentena para diagnóstico. `--offline` usa el caché y los archivos
locales autorizados. CMake macOS pasó la verificación Developer ID de
Kitware `W38PE5Y733`. El perfil Windows declara la comprobación
Authenticode de CMake para su ejecución en ese host.

El catálogo requiere dos archivos locales para completar un perfil. La
raíz de sus archivos tar debe conservar esta estructura.

| Archivo | Contenido |
| --- | --- |
| devkitPro | `devkitpro/devkitA64/`, `devkitpro/libnx/`, `devkitpro/tools/bin/` y `devkitpro/portlibs/switch/` |
| ReXGlue | `rexglue/bin/` y las bibliotecas de host requeridas por el ejecutable en su layout portable |

`pin-local` registra los archivos autorizados y sus hashes en un lockfile
privado. Este paso fija los bytes disponibles en el equipo y complementa
la validación que hace el Builder de la versión GCC, el triple Switch,
`switch.specs` y el enlace con TLS y LTO. El Runtime SDK preexistente es
otro insumo local. Ni el XEX ni los artefactos generados forman parte
del caché de dependencias.

## Inventario probado en macOS ARM64

| Componente | Versión | Archivo (bytes) | Prefijo lógico (bytes) | Licencia y procedencia |
| --- | --- | ---: | ---: | --- |
| Python Build Standalone | CPython 3.13.18+20261211 | 23.069.637 | 63.128.615 | PSF y avisos de terceros incluidos en el árbol. [Distribución de Astral](https://github.com/astral-sh/python-build-standalone/releases/tag/20261211) |
| CMake | 4.4.5 | 89.451.542 | 252.727.945 | BSD-3-Clause y licencias de los componentes incluidos. [Kitware](https://github.com/Kitware/CMake/releases/tag/v4.4.5) |
| Ninja | 1.13.2 | 314.051 | 828.128 | Apache-2.0. [Ninja](https://github.com/ninja-build/ninja/releases/tag/v1.13.2) |
| GNU Make | 4.4.1 | 430.188 | 1.328.190 | GPL-3.0-or-later. Bottle oficial de Homebrew para ARM64 Tahoe, con macOS 26.0 como mínimo del binario. [Fórmula](https://formulae.brew.sh/formula/make) |
| devkitPro | GCC 15.2.0 y binutils 2.45.1 | 116.890.285 | 433.471.864 | Copia privada de la toolchain de Fase 5.3. GCC y binutils GPL, excepción de runtime de GCC y licencias por componente para newlib, libnx, switch-tools y portlibs. [Proveniencia de Fase 5.3](2026-12-14-native-game-builder.md) |
| ReXGlue | v0.10.0 con parches del proyecto | 4.582.181 | 14.101.800 | BSD-3-Clause de ReXGlue y licencias de las dependencias incorporadas. Copia privada del ejecutable y su biblioteca de runtime. [ReXGlue](https://github.com/rexglue/rexglue-sdk/releases/tag/v0.10.0) |
| **Total** | | **234.737.884** | **765.586.542** | Excluye el Runtime SDK y los archivos del usuario |

El Runtime SDK de la prueba añade 60.280.684 bytes comprimidos. Las
condiciones de re-hosting y el inventario de fuente correspondiente de
los archivos locales requieren auditoría antes de distribuirlos. El
catálogo obtiene las descargas públicas desde sus proveedores.

La automatización de dependencias todavía requiere un archivo de
devkitPro y otro de ReXGlue parcheado, ambos autorizados y específicos
del host. El Runtime SDK compatible se prepara por separado con el flujo
Docker existente. El XEX original soportado y los datos del juego los
aporta el usuario en privado.

## CONFIRMADO · Build limpio portable

Se movió el entorno preparado a otra ruta y se retiraron temporalmente
el prefijo original de devkitPro y el árbol original de ReXGlue. El
bootstrap usó el caché en modo offline. El XEX se leyó localmente por una
ruta con espacios y tilde, y el Builder generó las 143 unidades y los
objetos guest en un directorio nuevo. Python, GNU Make y ReXGlue también
arrancaron en sondas separadas con las rutas de Xcode y Command Line
Tools bloqueadas. GNU Make del prefijo aportó el ejecutable que necesita
LTO sin usar el lanzador `/usr/bin/make` de Xcode.

| Métrica | Docker Fase 5.2 | macOS Fase 5.3 | macOS portable |
| --- | ---: | ---: | ---: |
| Codegen (s) | 22,696 | 22,361 | 20,790 |
| Compilación guest (s) | 111,783 | 76,677 | 40,791 |
| Link y empaquetado (s) | 238,246 | 165,107 | 116,350 |
| Tiempo total (s) | 374,037 | 266,936 | 179,116 |
| Pico de memoria registrado (MiB) | 3.014,72 | 4.269,59 | 4.008,03 |
| Pico lógico temporal (MiB) | 1.086,37 | 1.185,72 | 1.185,03 |

La corrida portable usó seis jobs en un Mac con 16 GiB de RAM. El RSS
es un pico muestreado de los procesos de build, no un mínimo de RAM
del sistema. Tres GiB libres cubren el prefijo y caché medidos, el Runtime
SDK, la copia temporal y las dos copias locales del NRO de una corrida.
Los tiempos corresponden a corridas observadas con cargas de host
distintas.

El NRO mide 65.599.542 bytes y pasó `check_nro.py`. SHA-256
`3c562b4a471c0d83c4c97c0c62307abe9cc29cebd2f902ed48ed680c46732efd`.
El ELF, el ELF sin símbolos, `.text`, `.rodata`, `.data` y el icono
coinciden por SHA-256 con Fase 5.3. El NRO difiere en siete bytes de la
versión visible del NACP, que pasó de `0.5.0-d5c2d39` a
`0.5.0-78d777e`. El PERF PASS de Fase 5.3 queda asociado al mismo código
ejecutable.

El registro privado de compilación está en
`out/phase54/macos-clean-nro/build-metrics.json`.

### Rutas con espacios y GCC 15.2.0 LTO

El enlace falló cuando el prefijo y el workspace contenían espacios.
Las recetas de GNU Make generadas por GCC 15.2.0 dividieron las rutas del
enlazador y de archivos temporales. Para la primera compilación en cada
host, usar rutas cortas, ASCII y sin espacios para el checkout, el caché
del Builder, la toolchain, la salida y el directorio temporal. En macOS
se validó por separado un XEX ubicado en una ruta con espacios y tilde.

## Pruebas y auditoría de publicación

`python -m pytest -q tests` completó **372 pruebas aprobadas** en macOS
ARM64 sobre una copia del árbol publicable sin XEX ni guest generado.
La suite completa usa ReXGlue parcheado y compilado con SPIRV-Tools y
xxHash, las referencias de project8-sw y Mesa con su driver SDK local.
La auditoría
`bash tools/check_no_game_content.sh` aprobó el árbol de la rama.
La revisión adicional del commit cubrió nombres y firmas de archivos
binarios, archivos temporales y patrones de credenciales.
`check_no_game_content.sh` también aprobó el paquete SD local de cuatro
archivos, que se conserva fuera de Git.

## CONFIRMADO · Hardware y gameplay del NRO portable

El NRO nuevo llegó al menú en Application Mode en la Switch física.
Completó *Hit Me With Your Best Shot* en Carrera, Easy y Backyard Bash
con 62.249 puntos, cinco estrellas y una racha de 240 notas. La ventana
medida registró 29,530 cuadros nuevos/s, p99 de 66,496 ms, máximo de
99,757 ms, cero intervalos ≥100 ms y cero PixelPeek. El receptor registró
7.834 paquetes PCM, cero saltos en su secuencia y cero muestras perdidas.

Se verificaron 720p portátil y 1785/614,4/1600 MHz efectivos. El hash del
NRO leído de la SD coincide con el generado en el Mac. Sys-clk volvió al
INI original con SHA-256
`5a1942cc16bb31f56dde4284d59552e9f59dee0b808740fe56e55cfc83bcbe29`.
Los logs, capturas y hashes están en el directorio privado
`out/phase54/switch-evidence/`. Las métricas del ensayo B54 corresponden
a 167,121 s de gameplay activo con el perfil indicado.

## Fase 5.4.2 · Continuar desde Windows x64

Instalar Git for Windows y Python 3.13 x64 con el comando `py`
disponible. En PowerShell, usar un directorio NTFS corto, ASCII, sin
espacios y con permiso de escritura. Los comandos usan `C:\gh3`.

```powershell
New-Item -ItemType Directory -Force -Path C:\gh3 | Out-Null
git clone --single-branch --branch feature/portable-builder https://github.com/erigold/gh3-ns.git C:\gh3\gh3-ns
Set-Location C:\gh3\gh3-ns
git rev-parse HEAD
git status --short --branch
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe tools/game_builder_env.py plan --host windows-x64
.\.venv\Scripts\python.exe -m pytest -q tests/test_game_builder_env.py
```

El plan permite comenzar solo con el código clonado. Debe mostrar
`windows-x64`, 103.305.630 bytes de descargas fijadas y
`devkitpro` y `rexglue` entre los archivos locales requeridos.

**CONFIRMADO · Resolución.** El plan resuelve Python, CMake y Ninja por
versión y SHA-256. El upstream ofrece un ReXGlue Windows AMD64 v0.10.0 de
44.751.910 bytes, SHA-256
`ad4485da853fbe932e9f5dbb643f9b5fe85dc73775ebbad4df6879fe6df0c11b`.
Su publicación corresponde al upstream. El Builder de referencia usa el
commit `f5337cd` con la serie completa del proyecto. El preset AMD64 del
SDK emplea Clang y Ninja Multi-Config. [ReXGlue v0.10.0](https://github.com/rexglue/rexglue-sdk/releases/tag/v0.10.0)

**HIPÓTESIS · Prefijo en espacio de usuario.** MSYS2 ofrece un archivo
base x86_64 extraíble con firma OpenPGP. El candidato fijado es
`msys2-base-x86_64-20261120.tar.xz` de 42.463.788 bytes, SHA-256
`bd267f65e3656706d5e3b27d4f7d6c498e8ee3a54fcc3be200b7079bfc01f74a`.
Se verificaron el SHA-256 y la firma contra la clave oficial
`0EBF782C5D53F7E5FB02A66746BD761F7A49B0EC`. MSYS2 documenta el formato
XZ como deprecado y recomienda un prefijo
corto, ASCII y en NTFS. Conviene verificar las rutas del XEX, SDK y salida
por separado de la ruta interna de MSYS2 y de las recetas LTO. [Release
de MSYS2](https://github.com/msys2/msys2-installer/releases/tag/2026-11-20) ·
[Documentación de instalación y firma](https://www.msys2.org/docs/installer/)

### Bloqueos y orden de trabajo

1. Obtener devkitA64 Windows 15.2.0 de una fuente verificada. El canal de
   paquetes de devkitPro devolvió HTTP 403 desde el Mac. Verificar el
   sysroot, libnx, `switch.specs`, switch-tools y portlibs contra el
   Runtime SDK. Identificar el GNU Make de Windows que usará GCC para LTO.
   [Toolchain de referencia](2026-12-14-native-game-builder.md#toolchain)
2. Preparar ReXGlue AMD64 en `f5337cd` con la serie de parches del
   proyecto y las DLL necesarias. Con esos dos archivos disponibles y con
   el layout indicado arriba, crear el lockfile local y probar
   `prepare` con una cuenta estándar. Verificar la firma Authenticode de
   CMake, el arranque de las herramientas y la experiencia de
   SmartScreen. [SmartScreen](https://learn.microsoft.com/en-us/windows/security/operating-system-security/microsoft-defender-smartscreen/)

   ```powershell
   $env:GH3_BUILDER_HOME = 'C:\gh3\builder-cache'
   .\.venv\Scripts\python.exe tools/game_builder_env.py pin-local --devkitpro C:\gh3\inputs\devkitpro-windows-x64.tar.gz --rexglue C:\gh3\inputs\rexglue-windows-x64.tar.gz --out out\builder-local-lock.json
   .\.venv\Scripts\python.exe tools/game_builder_env.py --local-lock out\builder-local-lock.json prepare
   .\.venv\Scripts\python.exe tools/game_builder_env.py --offline --local-lock out\builder-local-lock.json prepare
   ```

3. Adaptar el CLI nativo al host Windows. El bootstrap de shell acepta
   macOS ARM64 y el comando `build` del entorno rechaza Windows en
   esta fase. Quedan pendientes la detección de ejecutables PE y DLL, el
   uso de sufijos `.exe`, el muestreo de RSS sin `resource` y el manejo
   de procesos y rutas en Windows.
4. Ejecutar la sonda C++ de TLS/LTO con el Runtime SDK local. Generar
   el guest desde el XEX original del usuario y compilar el primer NRO
   con rutas simples. Probar después espacios, caracteres no ASCII y
   una unidad de datos distinta. Registrar tiempos, máximos de RAM y
   disco, secciones y hashes del NRO, y validar arranque y gameplay
   en Switch. Mantener los insumos, artefactos y registros en rutas
   locales ignoradas, como `out/` y `extracted/`, o fuera del checkout.
