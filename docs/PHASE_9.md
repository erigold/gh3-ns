# GH3-NS — Phase 9: Release & Consolidation Report

**Fecha:** 28 de diciembre de 2026  
**Estado:** FEATURE FREEZE — Candidato definitivo consolidado y validado en hardware físico (sin push, merge a `main`, tags remotos ni publicación hasta autorización expresa).

---

## Veredictos independientes

| Compuerta | Veredicto | Base de evidencia |
|---|---|---|
| **GH3-NS RELEASE READINESS** | **GO** | `0.6.0` bit-idéntico (`run1 == run2`), Combined4 `29.965 FPS`, 5 idiomas, 3 modos de control + sens. `2.00`, caché híbrida + recuperación SPIR-V, standalone PASS, Dock PASS, contenido `limpo`. |
| **LAUNCHER RELEASE READINESS** | **GO** | `1.0.0` bit-idéntico (`run1 == run2`), `11/11` CTest (ASan+UBSan), E2E 14 pasos en Switch OLED (SHA-256 `0.6.0`, Settings, HTTP upload CSPRNG, Achievements, Backup/Restore bit-exacto, HTTPS staging, NextLoad). |
| **INSTALLER RELEASE READINESS** | **GO** | `2026.12.28.1` (`64/64` Node, `8/8` Python/WASM, `out/site` `43` archivos `limpo`), `public_binaries_authorized: false` intacto, Clean Install y Upgrade `0.5.0-69d4437 -> 0.6.0` PASS en host y Switch. |
| **PERF PASS GLOBAL STOCK** | **GO** | Combined4 obligatorio (`p9-combined4-r6`, 720p portátil, `1020.0/460.8/1331.2 MHz` 110/110 stock): **`29.965 FPS`** (`>= 29.900`), `p95=33.479 ms`, `p99=33.590 ms`, `0` huecos `>= 100 ms`, `0` underruns en gameplay activo, `4/4` 5★. |
| **SECURITY & DISTRIBUTION READINESS** | **GO** | Endurecimiento aplicado (`CURLOPT_PROXY=""` en `libcurl 7.69.1`, `csrngGetRandomBytes` + comparación constant-time en sesión HTTP, `LICENSE` GPL-3.0 + `THIRD_PARTY.md`), auditorías `limpo`, `public_binaries_authorized: false`. |
| **DATA INTEGRITY** | **GO** | Auditoría final `inventory.nro` sobre `/switch/gh3-nx/`: **`78/78` PASS** (`missing=0`, `extra=0`, `changed=0`). Checkout raíz de `gh3-ns` intacto. |
| **PUBLICATION READINESS** | **GO** | Artefactos congelados, manifiestos verificados por contrato cruzado C++, release notes honestas y orden de publicación/rollback documentados; bloqueado solo por autorización expresa del usuario. |

### Veredicto final

> **`GO FOR PUBLICATION`** (sujeto al orden de publicación de la Sección 12 y a autorización expresa del usuario para ejecutar merges a `main`, push, tags y despliegues públicos).

---

## 1. Estado inicial y final de repositorios y estrategia de consolidación (Phase 9.1)

### 1.1 Inventario inicial y estrategia

Se inspeccionaron los tres repositorios independientes antes de cualquier cambio, confirmando **fast-forward limpio (cero divergencias)** en los tres:

- **`gh3-ns`:** `main` (`b0b06a6`) y `origin/main` (`5e4b43d`, `v2026.12.21.1`) son ancestros estrictos del candidato aprobado `feature/guitar-tap-mode` (`15e3bfcf2a79740ce10734887a7cc44a5bd2cdcd`). La rama experimental descartada `feature/motion-strumming-research` (`b9e150c`) **no** es ancestro y tiene `0` referencias en `src/`, `patches/` y `switch/`. El checkout raíz con 80 archivos locales preexistentes del usuario se preservó intacto sin operaciones destructivas.
- **`gh3-ns-launcher`:** `main` (`cd16255`) es ancestro estricto de `feature/guitar-tap-mode` (`9aaa7bbc128b595d0f8c7d59b826be00d214ce5a`). Nota: el repositorio local no tiene remoto Git configurado todavía (`git remote` vacío; se debe configurar `origin` antes del push autorizado).
- **`gh3-ns-installer`:** `main` (`8fa5e33`) coincide con `origin/main` (último tag `v2026.12.21.2`).

### 1.2 Ramas y commits definitivos consolidados (`release/phase9`)

Todos los cambios de Phase 9 se realizaron exclusivamente en worktrees aislados sobre ramas `release/phase9`:

| Repositorio | Worktree aislado | Commit base aprobado | Commit consolidado (`release/phase9`) | Versión pública aprobada | Tag propuesto |
|---|---|---|---|---|---|
| **GH3-NS** | `gh3-ns-release-phase9` | `15e3bfcf2a79740ce10734887a7cc44a5bd2cdcd` | *(commit de cierre de este informe en `release/phase9`)* | **`0.6.0`** | `v0.6.0` |
| **GH3-NS Launcher** | `gh3-ns-launcher-release-phase9` | `9aaa7bbc128b595d0f8c7d59b826be00d214ce5a` | `a9c929d5c315cf2937eaaed02393a402a52eaed0` | **`1.0.0`** | `v1.0.0` |
| **GH3-NS Installer** | `gh3-ns-installer-release-phase9` | `8fa5e33d...` (`main` / `v2026.12.21.2`) | `53d99f8ae4a5053130b4313776ce7afc10f2b7f9` | **`2026.12.28.1`** | `v2026.12.28.1` |

Consistencia de versionado verificada entre NACP (`0.6.0` / `1.0.0`), versiones internas (`GH3_VERSION`, `kLauncherVersion`, `Makefile`), manifiestos (`release/manifest.json`, `release/launcher-manifest.json`, `src/install/manifest.hpp`), detección de capacidades (con preservación de hashes anteriores `0.5.0-*`), `README.md`, `CHANGELOG.md` y `docs/RELEASES.md`.

---

## 2. Inventario de funcionalidades preservadas y exclusiones

### Preservadas y verificadas
- **GH3-NS `0.6.0`:** rendimiento stock 30 FPS 720p portátil (`0001..0021`), corrección de micropantallazos negros, guardados compartidos entre los 5 idiomas (`user_language`: `1=EN, 3=DE, 4=FR, 5=ES, 6=IT`), canciones personalizadas con fusión automática de catálogo (`_gh3ns_catalog_cache`), exportación independiente de `achievements/names.toml`, compatibilidad de formato de logros con PortZone, caché SPIR-V + Vulkan Pipeline Cache + compilación híbrida durante gameplay y recuperación automática de entradas SPIR-V corruptas (ver [SHADER_CACHE_PREPARATION.md](SHADER_CACHE_PREPARATION.md)), tres modalidades de control (`Controller` por defecto, `Guitar Strumming`, `Guitar Tap`), Whammy y Star Power independientes con sensibilidad configurable (`0.50–2.00`), recalibración al reconectar Joy-Con y fusión 6-DOF Joy-Con R (ver [PHASE_8_2.md](PHASE_8_2.md) y [PHASE_8_2_1.md](PHASE_8_2_1.md)).
- **GH3-NS Launcher `1.0.0`:** interfaz SDL2, Installation Manager + verificación SHA-256 (`0.6.0` y versiones anteriores), Settings Manager (idioma, 3 modalidades de control, sensibilidades Whammy/Star Power, Reset Sensitivity), Custom Songs Manager + transferencia inalámbrica HTTP, Update Manager (HTTPS + `public_binaries_authorized: false`), Achievements Viewer, Backup & Restore con journaling y rollback, detección de capacidades, escrituras transaccionales, recuperación ante interrupciones y NextLoad con liberación limpia de recursos SDL/sockets.
- **GH3-NS Installer `2026.12.28.1`:** selección por defecto de `0.6.0` (`x360-multi5`), preservación de `input_guitar_alt` en actualizaciones sin inyectar `input_control_mode`, plantilla archivada `gh3-2026.12.21.2.toml`, enlace opcional al Launcher `1.0.0` y manifiesto público `release/launcher-manifest.json`.

### Exclusiones confirmadas
- **Cero** código de Motion Strumming por acelerómetro/giroscopio.
- **Cero** interfaces nuevas de compilación de shaders, remapeo avanzado, integración directa con PortZone o cambios a `guillermedev75/gh3-nx`.
- **`public_binaries_authorized: false`** mantenido estrictamente para GH3-NS; cero contenido propietario del juego en los 3 repositorios y en `out/site`.

---

## 3. Revisión de seguridad, dependencias y licencias (Phase 9.2)

### 3.1 Seguridad del Launcher (`src/songs`, `src/update`, `src/backup`, `src/settings`, `src/install`)
Se auditaron todas las rutas que procesan entradas externas o escriben en SD:
- **Controles ya sólidos confirmados:** rechazo de path traversal (`..`, rutas absolutas, caracteres inseguros), rechazo de symlinks en ZIP (`zip_extract.hpp`) y rutas de instalación, límites estrictos de tamaño y anti-zip-bomb, validación SHA-256 antes de activar actualizaciones, escrituras atómicas con journaling y rollback en Settings/Backup/Updates, cierre explícito de sockets y workers antes de NextLoad.
- **Correcciones mínimas aplicadas en `a9c929d`:**
  1. `src/update/http_client.cpp`: añadido `CURLOPT_PROXY, ""` (bloqueo defensivo ante superficie SOCKS5 / CVE-2023-38545 en `libcurl 7.69.1`) y `User-Agent` dinámico (`GH3-NS-Launcher/1.0.0`).
  2. `src/songs/transfer_server.cpp`: migrado el generador del código de sesión de 6 dígitos en Switch a `csrngGetRandomBytes` (fallback tick) y comparación en tiempo constante de `X-Session-Code`.
  3. Añadido archivo `LICENSE` (GPL-3.0) y actualizado `THIRD_PARTY.md` con inventario preciso de dependencias reales.

### 3.2 Dependencias realmente enlazadas en Switch
| Dependencia | Versión real enlazada | Licencia | Evaluación de riesgo alcanzable |
|---|---|---|---|
| `libnx` | `4.12.0-1` | ISC | Sin CVEs aplicables al alcance; provee SSL nativo de Horizon y CSPRNG. |
| `SDL2` | `2.28.5-4` | zlib | Solo renderiza sprites/UI empotrados locales en el Launcher (sin decodificar imágenes externas). |
| `libcurl` | `7.69.1` | curl/MIT | TLS delegado a Horizon SSL; proxies deshabilitados explícitamente (`CURLOPT_PROXY=""`); solo HTTPS `GET` con verificación de certificado y límite de tamaño. |
| `zlib` | `1.3.1` | zlib | Versión reciente sin vulnerabilidades críticas conocidas; protegida por topes de descompresión en `zip_extract.hpp`. |
| `Mesa / NVK` | `20.1.0-5` + `libdrm_nouveau 1.0.1-2` | MIT | Sin entrada de red; usada solo por el motor gráfico local. |
| `ReXGlue` | `v0.10.0` (`f5337cd` + 16+21 parches) | BSD-3-Clause | Motor de recompilación estática; atribución preservada en `NOTICE`. |
| Fuentes (`Oswald`, `Noto Sans`) | Empotradas en `art.bin` | SIL OFL 1.1 | Atribución preservada en `THIRD_PARTY.md`. |
| `smol-toml` (Installer) | `1.9.1` | BSD-3-Clause | Aviso preservado en `NOTICES.md`. |

### 3.3 Licencias y seguridad de distribución
- Autoría NACP verificada en GH3-NS (`Guillerme Manhaes (original) / erigold (GH3-NS)`) y Launcher.
- Auditorías de ausencia de contenido propietario:
  - `gh3-ns-release-phase9`: `tools/check_no_game_content.sh` -> **`279` archivos, `limpo`**.
  - `gh3-ns-installer-release-phase9`: `tools/check_no_game_content.sh .` (`157` archivos) y `out/site` (`43` archivos) -> **`limpo`**.
  - `gh3-ns-launcher-release-phase9`: solo código fuente, `en.json` y assets UI propios; cero archivos del juego.

---

## 4. Artefactos reproducibles congelados (Phase 9.3)

Cada binario Switch se compiló dos veces en directorios limpios equivalentes (`run1` y `run2`), confirmando **SHA-256 bit-idénticos**:

| Artefacto | Bytes | SHA-256 (`run1 == run2`) | Distribución |
|---|---:|---|---|
| `gh3-nx-0.6.0.nro` (`out/p9/builds/run1/gh3-nx-0.6.0.nro`) | `65,853,494` | `234146193d5708a07f863a7abaa740578b7a5b598591b9dc0f7540b0fac53598` | **Privado** (`public_binaries_authorized: false`) |
| `gh3-nx-0.6.0.elf` (ELF interno) | — | `e78271cadc96aa05991307304b198a603a20da68f4e2530fba02193be770ac22` | Privado |
| `gh3-ns-launcher.nro` (`build/p9-run1/gh3-ns-launcher.nro`) | `10,354,744` | `ceed67d450ca6df8817aa1bed8a44659663907d2dea600c3a8730058ac960846` | **Autorizado** (GitHub Releases `v1.0.0`) |
| `release/gh3.toml` (`2026.12.28.1`) | `7,568` | `4ab10fedacc26915b4f4b76757116aeb3be9c137a2934cf33b0ae54df71417c7` | Público (GitHub Pages) |
| `release/gh3-2026.12.21.2.toml` (archivado) | `6,211` | `5864845f2dbee1925bf257acad0d3e8e940ed4e1908ac0ac89d65d5e9afb674e` | Público (rollback) |
| `release/manifest.json` | `10,626` | `9bbb27edd850940ba99be0e9a04708a146d7b7e201cb55af394a34384d817509` | Público (GitHub Pages) |
| `release/launcher-manifest.json` | `510` | `ab7c3e310e77ce76d17d57dafd00a66c47cd205a29a950e716182d0b2bdfc924` | Público (GitHub Pages, publicar tras verificar Release `v1.0.0`) |

---

## 5. Resultados de pruebas en host

| Suite | Resultado | Detalle |
|---|---|---|
| **GH3-NS `pytest`** | **PASS** (`374/375`, `39/39` suite Phase 8/9) | El único fallo esperado en worktree es `test_sdk_check` por apuntar el symlink `sdk/` al checkout raíz inmutable; los 21 parches fueron aplicados y compilados en el SDK aislado `out/p9/sdk`. `check_nro.py` OK. |
| **Launcher `CTest` (ASan+UBSan)** | **PASS** (`11/11`) | `lifecycle`, `host_smoke`, `resources_and_binary`, `navigation`, `installation_manager`, `settings_manager`, `custom_songs`, `update_manager`, `achievements_viewer`, `render`, `backup_restore`. `tools/check.py` OK. |
| **Installer Node (`npm test`)** | **PASS** (`64/64`) | Incluye validación de `launcher-manifest.json`, `public_binaries_authorized: false`, y regresión de preservación de `input_guitar_alt` sin inyectar `input_control_mode`. |
| **Installer Python/WASM (`pytest`)** | **PASS** (`8/8`) | Conversor `xma1.wasm` y equivalencia nativa. `tools/build_site.py --out out/site` (`43` archivos, `533,205` B). |
| **Contrato cruzado C++ Launcher ↔ Installer** | **PASS** | `UpdateManager::parseGh3Manifest`, `parseLauncherManifest` y `kDefaultManifest` validaron directamente los manifiestos generados de `2026.12.28.1` y el hash de `0.6.0`. |
| **Empaquetado real host Clean Install & Upgrade** | **PASS** | `package_node.mjs` sobre `extracted/` + `gh3-nx-0.6.0.nro` (`663` entradas, `3.66 GB`, `unzip -t` `0` errores) y preservación TOML `0.5.0-69d4437 -> 0.6.0`. |

---

## 6. Resultados de validación en hardware físico (Phase 9.4)

Hardware: **Nintendo Switch OLED (Mariko)**, IP local `192.168.1.134`, binarios congelados (`0.6.0` + `1.0.0`), directorios aislados `/switch/p9/...`, instalación habitual `/switch/gh3-nx/` intacta.

### 6.1 Combined4 obligatorio — 720p portátil, frecuencias stock (Phase 9.4.2)

#### Registro transparente de corridas (completas vs. inválidas/incompletas)
- **Corrida completa válida (`p9-combined4-r6`):** **4/4 canciones completadas y aprobadas (5★ en las 4)**, `799.437 s`, `110/110` muestras de reloj estrictamente stock (`1020.0 / 460.8 / 1331.2 MHz`).
- **Corridas inválidas/incompletas de calibración del harness (descartadas, registradas por separado):**
  - `r1` (inválida): menú de dificultad OCR no reconoció `HARD` truncado a `HAR`.
  - `r2` (inválida): OCR del setlist gótico no coincidió con patrón ASCII antes de canción 1.
  - `r3` (incompleta, 1/4): canción 1 PASS (5★, 240 racha); umbral de cue de *Slow Ride* (`0.56`) superó la correlación inter-escenario (`0.541`).
  - `r4` y `r5` (incompletas, 1/4 cada una): canción 1 PASS (97%, 5★, 47,996); *Slow Ride* falló en 21% por desfase acumulado en la extracción inicial de WAV (`+41.5 ms` en `first_frame`) + corrimiento tardío del schedule heredado de `d65-combined4-bf-fix` + `+32 ms` de intro en *Mitch's Moose Lounge*. Corregido con re-extracción exacta y centrado de ventana de disparo en `r6`.

#### Métricas por canción y agregado (`p9-combined4-r6`)
| Canción (Quickplay Easy) | Resultado | Duración | Fresh / Swaps | FPS | p50 | p95 | p99 | p99.9 | Max gap | >50 ms | >66.67 ms | >=100 ms | Worst 1s | Latencia ctrl max | PCM faltantes | SoC max |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1. *Hit Me With Your Best Shot* | **PASS 5★** (50,175 / 157) | 167.121 s | 5,007 / 5,014 | **29.960** | 33.335 ms | 33.484 ms | 33.597 ms | 66.825 ms | 67.002 ms | 7 | 7 | **0** | 27 | 2.048 ms | 0 | 42.1 °C |
| 2. *Slow Ride* | **PASS 5★** (74,416 / 280) | 244.334 s | 7,321 / 7,330 | **29.963** | 33.335 ms | 33.478 ms | 33.582 ms | 66.648 ms | 66.916 ms | 9 | 7 | **0** | 27 | 2.159 ms | 0 | 42.2 °C |
| 3. *Talk Dirty to Me* | **PASS 5★** (93,173 / 367) | 220.861 s | 6,617 / 6,626 | **29.960** | 33.335 ms | 33.482 ms | 33.594 ms | 66.744 ms | 66.976 ms | 9 | 9 | **0** | 26 | 3.049 ms | 0 | 42.3 °C |
| 4. *Hit Me With Your Best Shot* (2) | **PASS 5★** (53,425 / 240 FC) | 167.121 s | 5,010 / 5,014 | **29.978** | 33.332 ms | 33.470 ms | 33.590 ms | 33.796 ms | 66.800 ms | 4 | 2 | **0** | 27 | 2.073 ms | 0 | 42.7 °C |
| **Agregado Combined4 (`0.6.0`)** | **4/4 PASS (5★)** | **799.437 s** | **23,955 / 23,984** | **29.965** | **33.334 ms** | **33.479 ms** | **33.590 ms** | **66.692 ms** | **67.002 ms** | **29** | **25** | **0** | **26–27** | **3.049 ms** | **0** | **42.7 °C** |

- **Relojes efectivos (110/110 muestras):** `CPU 1020.0 MHz / GPU 460.8 MHz / MEM 1331.2 MHz` (stock verificado).
- **Audio:** `51,689` paquetes PCM recibidos (`0` inválidos, `0` frames faltantes en las 4 canciones, `0` muestras saturadas). En `rex_perfil.log`, las 109 ventanas de gameplay activo registraron **`0` underruns** (`35` solicitudes sin datos ocurrieron únicamente en la última ventana de cierre/salida tras finalizar la canción 4, equivalente al baseline histórico que registró `18` en transición).
- **Memoria:** pico `442 MB` invitado / `3,281 MB` proceso. **Térmica:** SoC `38.6–42.7 °C`, placa `40.4–43.6 °C` (límite de seguridad `60 °C`).

#### Comparación contra baseline histórico aprobado (720p portátil stock)
| Métrica | Baseline histórico `f242b80` R1 / R2 (`2026-12-20`) | Baseline pre-bf-fix `be732a0` | Candidato congelado `0.6.0` (`p9-combined4-r6`) | Umbral |
|---|---|---|---|---|
| **Combined4 FPS** | `29.899` / `29.891 FPS` | `29.925 FPS` | **`29.965 FPS`** | `>= 29.900 FPS` (**PASS**) |
| **Frametime p95** | `33.493–33.510 ms` | — | **`33.479 ms`** | Sin regresión (**PASS**) |
| **Frametime p99** | `33.634–33.650 ms` | — | **`33.590 ms`** | Sin regresión (**PASS**) |
| **Huecos `>= 100 ms`** | `0` | `0` | **`0`** (`max 67.002 ms`) | `0` (**PASS**) |
| **SoC máx.** | `42.3–42.6 °C` | — | **`42.7 °C`** | `< 60 °C` (**PASS**) |

### 6.2 Regresión gráfica y de controles (Phases 9.4.3 & 9.4.4)
- **Gráficos y caché:** Sin cambios de código respecto a Phase 8.1 ([SHADER_CACHE_PREPARATION.md](SHADER_CACHE_PREPARATION.md)). Reconfirmado en `0.6.0` congelado mediante `p9_clean_install` (0 KiB caché fría -> gameplay visible completo sin objetos faltantes ni pantallazos negros -> persistencia en `/switch/p9/clean/cache/shaders`) y validación humana.
- **Controles y sensibilidad máxima `2.00`:** Validación física directa por el usuario en `/switch/p9/human/` sobre `0.6.0` congelado (`input_control_mode="guitar_tap"`, `input_guitar_motion_physical=true`, `whammy_sensitivity=2.00 -> 15.0°`, `star_power_sensitivity=2.00 -> 12.5°`, confirmados en `human_session.log` L833–834). El usuario confirmó que los Joy-Con y la sensibilidad máxima `2.00` de Whammy y Star Power funcionaron correctamente durante las dos canciones probadas. Las regresiones de `Controller` y `Guitar Strumming` permanecen acreditadas por [PHASE_8_2.md](PHASE_8_2.md), [PHASE_8_2_1.md](PHASE_8_2_1.md), `p9-combined4-r6` (`Controller`) y `p9_upgrade` (`Guitar Strumming`).

### 6.3 Compatibilidad funcional (Phase 9.4.5)
Validación dirigida sobre `0.6.0` congelado (`p9_functional/summary.json`) compartiendo el mismo `user_data_root`:
- **Cinco idiomas verificados en consola:** `en_1` (`CAREER`), `de_3` (`KARRIERE`), `fr_4` (`CARRIERE`), `es_5` (`CARRERA`), `it_6` (`CARRIERA`) — **5/5 PASS** sin pérdida de guardado.
- **Modos de juego:** `Career`, `Quickplay` y `Training / Practice` accesibles — **PASS**.
- **Logros:** `achievements/names.toml` exportado automáticamente (`57,740` bytes) — **PASS**.
- *Alcance:* cobertura funcional representativa (no campaña completa).

### 6.4 Ciclo integral de 14 pasos del Launcher `1.0.0` (Phase 9.4.6)
Ejecutado en `/switch/p9/e2e/` (`p9_launcher_e2e/summary.json`):
1. Arranque del Launcher `1.0.0`: **PASS**.
2. Detección y verificación SHA-256: **`READY | 0.6.0 (manifest SHA-256)`** — **PASS**.
3. Modificación y guardado en Settings (`Guitar Tap`, movimiento ON, sensibilidades, idioma): **PASS** (`input_control_mode = "guitar_tap"` confirmado en TOML en SD).
4. Transferencia inalámbrica HTTP: código de sesión CSPRNG (`274599`), `POST /upload` -> `HTTP 200 {"ok":true,"title":"Synthetic Riff"}`, `1 package (270.1 KiB)` en biblioteca — **PASS**.
5. Achievements Viewer: `1/1 (100%) | 5G/5G | Bronze Streaker` — **PASS**.
6. Creación de backup manual: `created and verified` — **PASS**.
7. Lanzamiento de GH3 `0.6.0` vía NextLoad: cierre limpio de SDL/sockets, `nextload-gh3.log` (`58,460 B`), menú principal en idioma configurado — **PASS**.
8. Mutación controlada de `gh3.toml` y `s000.d` para prueba de restauración.
9. Regreso al Launcher `1.0.0` y **10.** Restauración del backup: `restored and verified` — **PASS**.
11. Verificación bit-exacta SHA-256 de archivos restaurados: `toml_restored_exact: true`, `save_restored_exact: true` — **PASS**.
12. Eliminación de canción de prueba: `0 packages (0 B)`, `test_song_removed: true` — **PASS**.
13. Consulta de actualizaciones por **HTTPS staging con verificación TLS**: `Up to date` en ambos manifiestos (`https_hits: {"gh3": 1, "launcher": 1, "nro": 0}`, confirmando cero descarga no autorizada de NRO GH3) — **PASS**.
14. Persistencia tras reinicio del Launcher (`Guitar Tap` conservado) + **arranque independiente (standalone) de GH3 `0.6.0` sin Launcher** — **PASS**.

### 6.5 Validación en modo Dock (Phase 9.4.7)

#### A. Validación física humana y análisis de `human_session.log`
- El usuario confirmó funcionamiento de imagen en pantalla externa, audio, navegación y controles en modo Dock durante dos canciones.
- **Observación de baja prioridad (suspensión accidental durante pantalla de carga):** En la primera canción (*Slow Ride*), el usuario salió accidentalmente al menú HOME durante la carga en el entorno aislado `/switch/p9/human/cache` que partía de **caché fría** (`0 of 0 pipelines from the cache`, L851). El análisis de `human_session.log` (`452 KB`) y `human_rex_perfil.log` (`461 KB`) confirmó:
  - **0 líneas `[error]`**, **0 corrupción de caché** (`0 fallbacks` SPIR-V), **0 errores persistentes** ni fallos de dispositivo Vulkan.
  - La salida a HOME registró un único frame suspendido de `71,364 ms` (`20:18:54`, L1337); al reanudar, los shaders restantes en frío (`71 -> 112 shaders`, `59 -> 96 prewarm_entries`) terminaron de compilarse durante el inicio de *Slow Ride*.
  - Con la caché ya caliente en la segunda canción (`133 shaders`, `32 hits`, `133 stored`, `0 fallbacks`), el juego registró **`0` frames > 50 ms y `0` frames > 100 ms** a `60.1–60.4 FPS`.
  - No requiere modificación del candidato congelado.

#### B. Corrida representativa de una canción completa en modo Dock con caché caliente (`p9-dock-single-r2`)
Ejecutada sin overclock, sin interrupciones, sobre caché caliente (`/switch/p9/study/cache-p9`), *Hit Me With Your Best Shot* (Quickplay Easy, `167.121 s`, **PASS 5★**, 49,185 pts, 128 racha, `corr=0.994`):

| Parámetro | Modo Dock (`p9-dock-single-r2`, 1 canción) | Referencia portátil (`p9-combined4-r6` `run1_hitme`) |
|---|---|---|
| **Estado físico / Reverse-NX** | **`26/26` sobremesa (`0` portátil)** | `110/110` portátil |
| **Frecuencias stock efectivas** | **`CPU 1020.0 / GPU 768.0 / MEM 1600.0 MHz`** | `CPU 1020.0 / GPU 460.8 / MEM 1331.2 MHz` |
| **Resolución interna de render** | **`1280×720`** (`gh3_native_scene_scale = 1.0`) | `1280×720` |
| **Resolución swapchain de salida** | **`1920×1080`** (`1 vblank`, 60 Hz present) | `1280×720` (`2 vblanks`, 30 Hz present) |
| **Swaps totales / Fresh frames** | `10,018` swaps / `5,014` fresh (`0` no_resolve) | `5,014` swaps / `5,007` fresh (`7` no_resolve) |
| **Fresh FPS** | **`30.002 FPS`** *(simulación guest a paso 2 vblanks sobre swapchain 60 Hz)* | `29.960 FPS` |
| **Frametime p50 / p95 / p99 / p99.9** | **`33.334 / 33.528 / 49.993 / 50.163 ms`** | `33.335 / 33.484 / 33.597 / 66.825 ms` |
| **Gap máximo** | **`50.541 ms`** (`worst_1s = 29 FPS`) | `67.002 ms` (`worst_1s = 27 FPS`) |
| **Frames > 50 ms / > 66.67 ms / >= 100 ms** | **`46` / `0` / `0`** | `7` / `7` / `0` |
| **Audio underruns (`rex_perfil.log`)** | **`0` en 26/26 ventanas** (`12,140` PCM, `0` faltantes) | `0` en gameplay activo |
| **Temperatura SoC / placa** | `39.5–43.6 °C` / `45.5–49.5 °C` | `38.6–42.1 °C` / `40.4–43.3 °C` |

*Nota descriptiva:* Las condiciones de Dock y portátil no son idénticas (relojes stock de Dock `768 / 1600 MHz` vs `460.8 / 1331.2 MHz`, salida `1080p` vs `720p`, y `gh3_frame_vblanks_docked = 1` a 60 Hz con `gh3_recovery_vblank_step = 2`). En Dock el juego entrega `30.002` frames nuevos/s con `0` frames `> 66.67 ms`, `0` huecos `>= 100 ms` y `0` underruns; un deslizamiento de 1 vblank a 60 Hz produce `50.0 ms` (`p99 = 49.993 ms`, `max = 50.541 ms`) en lugar de `66.67 ms` en portátil. No se extrapola este resultado a otras resoluciones o revisiones de Switch.

### 6.6 Instalación limpia y actualización en hardware (Phases 9.5.1 & 9.5.2)
- **Instalación limpia (`p9_clean_install`, `/switch/p9/clean/`):** **PASS** — arranque sin caché (`0 KiB`) ni partidas previas -> `mode=controller` por defecto -> gameplay *Slow Ride* -> generación automática de `/switch/p9/clean/cache/shaders` y partida nueva (`s000.d`, `toc.dat`, `__thumbnail.png`) -> reinicio limpio cargando caché caliente y perfil guardado.
- **Actualización desde `0.5.0-69d4437` (`p9_upgrade`, `/switch/p9/upgrade/`):** **PASS** — plantilla heredada `gh3-2026.12.21.2.toml` con `input_guitar_alt=true`, `input_guitar_motion_physical=true`, `user_language=5` fusionada con `lib/update-config.js` -> al arrancar `0.6.0` preservó menú en español (`CARRERA`), fallback automático `mode=guitar_strumming`, partida `s000.d`, logros `415607F7.toml` y canción personalizada `ch_syntheticrif_8caac1e7` sin sobrescribir ninguna preferencia.

### 6.7 Integridad de archivos protegidos (Phase 9.4.8)
Verificación final ejecutada con `inventory.nro` tras finalizar todas las pruebas de hardware (incluido Dock):
- **Baseline:** `78` archivos protegidos (`/switch/gh3-nx/` + `/config/sys-clk/config.ini`).
- **Resultado (`out/p9/hw/p9_inventory/summary.json`):** **`78/78` PASS — `missing = 0`, `extra = 0`, `changed = 0`**.

---

## 7. Limitaciones conocidas y riesgos residuales

1. **Distribución del NRO de GH3-NS (`public_binaries_authorized: false`):** El NRO recompilado contiene código guest derivado de `default.xex` y no puede distribuirse públicamente; los usuarios generan su copia desde el installer privado o compilación local con su propio disco/dump.
2. **Cobertura de hardware:** El rendimiento 30 FPS stock (portátil) y la referencia en Dock están medidos únicamente en **Nintendo Switch OLED (Mariko)**; no se extrapolan garantías a Switch Erista/Lite ni a otros modos de salida.
3. **Suspensión en pantalla de carga con caché fría (observación baja):** Salir al menú HOME durante la carga inicial en caché fría puede alargar la carga al reanudar mientras terminan de compilarse los shaders en frío, sin causar corrupción ni errores persistentes.
4. **Modo Dock y cadencia `1 vblank` + `vblank_step = 2`:** En Dock la presentación corre a 60 Hz (`1 vblank`) con paso de simulación a 30 Hz (`30.002 fresh FPS`, `max_gap = 50.541 ms`, `0` frames `> 66.67 ms`). No es un defecto bloqueante y se mantiene sin cambios bajo feature freeze.
5. **Escritura directa Web File System Access a microSD / Safari ISO:** Permanece experimental en el web installer (la descarga ZIP funciona de forma estable).
6. **Remoto Git de `gh3-ns-launcher`:** El repositorio local `gh3-ns-launcher` aún no tiene configurado `origin` en Git; deberá configurarse `https://github.com/erigold/gh3-ns-launcher.git` antes de publicar el release `v1.0.0`.
7. **Dependencia `libcurl 7.69.1` (devkitPro portlibs):** Versión congelada en portlibs de Switch; mitigada con `CURLOPT_PROXY=""`, HTTPS exclusivo con verificación de certificados y validación SHA-256 obligatoria antes de cualquier escritura.

---

## 8. Release Notes propuestas (Phase 9.5.4)

### GH3-NS `0.6.0` (`v0.6.0`)
- **Stock 30 FPS Handheld Performance (Nintendo Switch OLED, 720p):** Validated across the 4-song Combined4 battery (`29.965 FPS`, `p95 = 33.48 ms`, `p99 = 33.59 ms`, `0` gaps `>= 100 ms`, `0` active-gameplay audio underruns) at stock clocks (`1020 / 460.8 / 1331.2 MHz`).
- **Automatic Shader & Pipeline Cache Preparation:** Hybrid background gameplay pipeline compilation reduces cold-cache and Star Power hitches; automatic structural validation and recovery of corrupted SPIR-V cache files.
- **Three Control Modes & Independent Motion Sensitivity:** `Controller` (default), `Guitar Strumming`, and `Guitar Tap` (gamepad frets/chords without manual strum + Joy-Con 6-DOF fused motion Whammy and Star Power) with independent `0.50–2.00` sensitivities and automatic Joy-Con reconnect recalibration.
- **5 Languages, Unified Saves, Custom Songs & Achievements Export:** English, German, French, Spanish, and Italian sharing a single save slot; automatic multi-song custom catalog merging; automatic `achievements/names.toml` export.
- **Important:** `gh3-nx.nro` is **not** distributed publicly (`public_binaries_authorized: false`). Build locally with your own supported `default.xex` or use the official web installer workflow. Motion strumming is not included.

### GH3-NS Launcher `1.0.0` (`v1.0.0`)
- Standalone optional companion NRO (`gh3-ns-launcher.nro`, SHA-256 `ceed67d450ca6df8817aa1bed8a44659663907d2dea600c3a8730058ac960846`) for Nintendo Switch (Application Mode).
- Includes Installation Status & SHA-256 verification (recognizing GH3-NS `0.6.0` and prior builds), GUI Settings Manager (language, `Controller` / `Guitar Strumming` / `Guitar Tap`, independent Whammy & Star Power sensitivities, Reset Sensitivity), Custom Songs Manager with CSPRNG-protected wireless HTTP upload, Achievements Viewer, transactional Backup & Restore with rollback, and HTTPS Update Manager (self-update for authorized Launcher releases; installer notification for GH3-NS).
- Security hardening: proxy disabled (`CURLOPT_PROXY=""`), CSPRNG session codes with constant-time validation, strict path/symlink/ZIP-bomb checks.

### GH3-NS Installer `2026.12.28.1` (`v2026.12.28.1`)
- Updated default `x360-multi5` target to GH3-NS `0.6.0` with updated `gh3.toml` template documenting control modes and motion sensitivities while preserving existing `input_guitar_alt` and language settings during upgrades.
- Publishes `release/launcher-manifest.json` for GH3-NS Launcher `1.0.0` updates and links the optional Launcher companion without making it a mandatory dependency.
- Preserves `public_binaries_authorized: false` for GH3-NS and ships zero proprietary game files.

---

## 9. Procedimiento ordenado de publicación y rollback (Phase 9.5.5)

> **NO EJECUTADO TODAVÍA.** Requiere autorización expresa del usuario.

### Orden obligatorio de publicación (nunca publicar manifiestos apuntando a artefactos inexistentes)
1. **Merge local fast-forward a `main` y creación de tags** en los tres repositorios (`v0.6.0`, `v1.0.0`, `v2026.12.28.1`), verificando `git diff` limpio.
2. **Publicar `gh3-ns-launcher` (`v1.0.0`) primero:** configurar remoto `origin`, hacer `git push origin main v1.0.0`, crear el GitHub Release `v1.0.0` y adjuntar **únicamente** el artefacto autorizado `gh3-ns-launcher.nro` (`10,354,744` B, SHA-256 `ceed67d450ca6df8817aa1bed8a44659663907d2dea600c3a8730058ac960846`).
3. **Verificar disponibilidad real del artefacto autorizado:** confirmar `HTTP 200`, tamaño `10,354,744` B y SHA-256 `ceed67d4...` en `https://github.com/erigold/gh3-ns-launcher/releases/download/v1.0.0/gh3-ns-launcher.nro`.
4. **Publicar `gh3-ns` (`v0.6.0`):** `git push origin main v0.6.0` y GitHub Release solo de código fuente y notas (**sin adjuntar `gh3-nx.nro`**).
5. **Publicar `gh3-ns-installer` (`v2026.12.28.1`) y GitHub Pages al final:** `git push origin main v2026.12.28.1`, ejecutar workflow `.github/workflows/pages.yml` primero con `publish=false` y después con `publish=true`. Confirmar en producción `HTTP 200` en `manifest.json` y `launcher-manifest.json`, y `HTTP 404` en rutas `release/builds/*.nro`.

### Procedimiento de rollback
- **Launcher (`1.0.0`):** si una actualización impide arrancar al Launcher, sustituir manualmente `sdmc:/switch/gh3-ns-launcher/gh3-ns-launcher.nro` (o restaurar `.bak` si existe) desde una copia previa; GH3-NS sigue funcionando de forma 100% independiente desde hbmenu.
- **Installer / GitHub Pages:** revertir `main` al tag `v2026.12.21.2` y redesplegar `.github/workflows/pages.yml` (`publish=true`).
- **GH3-NS en consola:** cerrar el juego y reemplazar `sdmc:/switch/gh3-nx/gh3-nx.nro` por la copia privada anterior (`0.5.0-69d4437`, SHA-256 `cdc70107d79b70643365ddf0d8527a2b7cbca4c5e99371ada88fcbad76d976d7`), conservando `gh3.toml`, partidas, logros y canciones personalizadas.
