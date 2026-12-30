# GH3-NS — Phase 10.1: Multiplayer Input Compatibility & Native Controller Support

## 1. Resumen ejecutivo

Phase 10.1 extiende la compatibilidad de entrada de GH3-NS a **dos jugadores locales independientes** reutilizando la infraestructura existente (`SwitchInputDriver`, `SlotAssignment`, `InputSystem`, `GuitarMotionWorker`, `gh3.toml` global y las pantallas multijugador originales de Guitar Hero III) e integra el applet nativo **Change Grip/Order** de Nintendo Switch.

Resultados principales en Switch OLED (HOS 22.5.0, modo Application, frecuencias stock):

- **Las tres modalidades de control** (`controller`, `guitar_strumming`, `guitar_tap`) operan para ambos jugadores (`user_index 0..1`) compartiendo la configuración global de `gh3.toml` sin nuevas claves TOML ni perfiles individuales, manteniendo estados de entrada, calibración, filtrado, histéresis, Whammy y Star Power estrictamente independientes por jugador.
- **Applet nativo Change Grip/Order:** se descubrió y validó un hook mínimo sobre `GetActiveControllers (0x82103A18)` en `menu_select_controller.qb`. En HOS 22.5.0 modo Application/portátil, `hidLaShowControllerSupport()` cierra inmediatamente con `0x00005D59` sin mostrar UI; la API oficial `hidLaShowControllerSupportForSystem(&res, &arg, false)` abre correctamente el applet nativo, cancela con `B` sin entradas fantasma y retoma GH3 en 4 ms a **30.6 FPS** y **0 audio underruns**, omitiéndose cuando ya hay 2 mandos conectados (`T14`).
- **Rendimiento portátil stock (`Phase 10.1.G`):** canción completa de *Hit Me With Your Best Shot* (Pro Face-Off Easy, `guitar_tap` 2P, sensores físicos habilitados, sensibilidad `2.0`, Star Power simultáneo, `1020/460.8/1331.2 MHz`): **29.966 Fresh FPS**, `p50=33.333 ms`, `p95=33.502 ms`, `p99=33.631 ms`, `max=66.951 ms`, **`0` frames ≥100 ms**, CPU **`213.68%`** (`+0.08 pp` vs. Phase 10.0), RAM invitado **`442 MB`** (`+0 MB`), **`0` audio underruns**, **`0` frames PCM faltantes**, P1 **99%** (240 streak, 62,509 pts) y P2 **86%** (7 streak, 12,934 pts).
- **Veredicto global:** **CONDITIONAL GO** — toda la validación de software, host (`17/17` + `101/101`), applet nativo, regresión 1P, rendimiento stock e integridad de datos (`79/79`) es **PASS**; permanecen **PENDIENTES** las pruebas con intervención física humana (**T12**, **T15** híbrido T16C+Joy-Con, **T16** dos pares de Joy-Con físicos con IMU simultáneo) y el desbloqueo futuro del manifiesto de **Launcher 1.0.0** para un eventual NRO `0.7.0`.

---

## 2. Estado del baseline y reproducibilidad

- **Rama base:** `main` en `5064deacee221784f2027ba25b377ab4081435b2` (tag `v0.6.0`), intacta.
- **Rama experimental:** `feature/local-multiplayer-input` creada desde `main`.
- **Launcher / Installer:** `gh3-ns-launcher v1.0.0` (`a9c929d`) y `gh3-ns-installer v2026.12.28.1` (`53d99f8`) verificados sin modificaciones.
- **Aclaración pendiente #1 de Phase 10.0 (reproducibilidad SHA-256) — `CONFIRMADO`:** la compilación limpia desde el entorno consolidado (`CMake + LTO` sobre `5064dea`) produce `06b2903d...` frente al NRO oficial congelado `234146193d5708a07f863a7abaa740578b7a5b598591b9dc0f7540b0fac53598` debido a la metadata embebida en la sección NACP/build-tree del pipeline de release Phase 9; funcionalmente y en rendimiento 1P (`29.996 FPS`) existe paridad total.
- **Aclaración pendiente #2 y #3 (`src/rexglue_script_input.h`) — `CONFIRMADO`:** `--input_udp_port` (`UdpDualInputDriver`) es instrumentación estrictamente de pruebas automatizadas (inactiva por defecto con `0`, cero impacto sobre mandos físicos). Se mantuvo separada de los cambios de producción en `sdk/` y `src/switch_controller_applet.h`.

---

## 3. Hallazgos de la arquitectura existente

Auditoría de `SwitchInputDriver`, `SlotAssignment`, `InputSystem`, `xam_input.cpp`, `guitar_alt.h`, `guitar_motion.h`, `guitar_motion_sensor.h`, `window_switch.cpp`, `switch_audio_system.cpp` y del ejecutable original `default.xex` + `qb.{pak,pab}.xen`:

| Hallazgo | Estado | Evidencia |
|---|---|---|
| `SIO::Manager::Update` (`0x821527E0`), `XInputGetState`, `XInputGetCapabilities`, `XInputSetState` y `SlotAssignment` soportan hasta 4 usuarios independientes (`user_index 0..3`). | **CONFIRMADO** | `sdk/src/kernel/xam/xam_input.cpp`, `sdk/src/input/slot_assignment.cpp` |
| `SwitchInputDriver` disponía de 4 slots Npad (`No1..No4`, con `No1` fusionado con `Handheld`), vibración y síntesis de keystrokes independientes por slot. | **CONFIRMADO** | `sdk/src/input/switch/switch_input_driver.cpp` |
| `ResolveGuitarControlMode` y `UseGuitarAlt` limitaban los modos guitarra estrictamente a `user_index == 0`, forzando a Player 2 a `Controller` incluso en `guitar_strumming` y `guitar_tap`. | **CONFIRMADO** | `sdk/include/rex/input/guitar_alt.h` |
| `SwitchInputDriver::GuitarMotionWorker` mantenía un único par de canales (`left_`, `right_`), una sola `requested_` y una sola publicación seqlock global compartida; imposible dar Whammy/Star Power físicos independientes a P1 y P2. | **CONFIRMADO** | `sdk/src/input/switch/switch_input_driver.cpp` |
| `ReadDualSyntheticMotion`, `SyntheticGuitarRy` y `TraceGuitarAlt` usaban variables `static` únicas en `input_system.cpp`, causando interferencia cruzada directa entre P1 y P2. | **CONFIRMADO** | `sdk/src/input/input_system.cpp` |
| `DispatchMenuShortcuts` (`L+R+...`) aceptaba atajos desde cualquier slot `0..3`, y `ReadGuitarMotion` aplicaba el fallback `HidNpadIdType_Handheld` a cualquier slot. | **CONFIRMADO** | `sdk/src/input/switch/switch_input_driver.cpp` |
| `SwitchInputDriver::Setup()` llamaba `padConfigureInput(4, HidNpadStyleSet_NpadStandard)`, habilitando Joy-Con horizontal individual (`JoyLeft`/`JoyRight`). | **CONFIRMADO** | `sdk/src/input/switch/switch_input_driver.cpp` |
| En `default.xex` / `qb.pab.xen`, `GetActiveControllers` (`sub_82103A18`, QBKey `0x29324230`) aparece **exactamente una vez**: en `scripts\guitar\menu\menu_select_controller.qb` (`0xAEAB400A`, script `0x6316C3CE`), nunca en 1P ni durante gameplay activo. | **CONFIRMADO** | Tabla CFunc (`0x828E8A98..0x828EAE20`) y descompresión raw deflate de `qb.pab.xen` |
| En HOS 22.5.0 (Application takeover portátil), `hidLaShowControllerSupport()` (`flag1=0`) retorna `0x00005D59` inmediatamente sin UI; `hidLaShowControllerSupportForSystem(&res, &arg, false)` (`flag1=1`) abre la UI nativa Change Grip/Order limpiamente. | **CONFIRMADO** | Desensamblado de `libnx.a` (`_hidLaShowControllerSupportCore` / `_hidLaShow`), `hidla_probe.nro` y Sesión 1B en Switch OLED |

---

## 4. Componentes que ya soportaban dos jugadores (mantenidos intactos)

- **`xam_input.cpp`:** rutas `XamInputGetState`, `XamInputGetCapabilities`, `XamInputSetState`, `XamInputGetKeystrokeEx` ya indexadas por `user_index` (`0..3`).
- **`SlotAssignment`:** ya mantiene asignación determinista por `DeviceId` sin reordenar usuarios conectados al desconectarse otro slot.
- **Vibración y keystrokes en `SwitchInputDriver::Slot`:** ya independientes por slot `0..3`.
- **Renderer nativo, sistema de audio (`switch_audio_system.cpp`), ciclo de foco (`windowed_app_context_switch.cpp`) y parseo de `gh3.toml`:** sin cambios necesarios.
- **Multijugador original de GH3 (`Select Controller`, `Pro Face-Off`, `Face-Off`, `Co-op Career`, `Battle`):** reutilizado íntegramente.

---

## 5. Bloqueos identificados y resolución

1. **Bloqueo de modos guitarra en P2 (`guitar_alt.h`):** `user_index == 0` hardcoded bloqueaba `guitar_strumming` y `guitar_tap` para Player 2 -> **Resuelto** extendiendo `kMaxGuitarControlUsers = 2` (dejando usuarios `2..3` en `kController`).
2. **Estado global de sensores físicos y sintéticos (`switch_input_driver.cpp`, `input_system.cpp`):** un único worker channel-pair y `static` globals compartidos mezclaban calibración y salidas entre P1 y P2 -> **Resuelto** particionando `GuitarMotionWorker` por slot (`slots_[kSlotCount]`, un único hilo worker) y `ReadDualSyntheticMotion`/`SyntheticGuitarRy`/`TraceGuitarAlt` en `std::array<..., kMaxGuestUsers>`.
3. **Rechazo inmediato de `hidLaShowControllerSupport` en HOS 22.5.0 (`0x00005D59`):** el desensamblado de `libnx.a` y la sonda `hidla_probe.nro` demostraron que el único byte distinto respecto a `hidLaShowControllerSupportForSystem(..., false)` es `HidLaControllerSupportArgPrivate::flag1` (`0` vs `1`), y que `ForSystem(..., false)` abre Change Grip/Order sin sonido de qlaunch y sin error -> **Resuelto** usando `hidLaShowControllerSupportForSystem(&result, &arg, false)`.
4. **Joy-Con horizontal habilitado por `NpadStandard`:** actualizado a `HidNpadStyleSet_NpadFullCtrl` (`FullKey | Handheld | JoyDual`).
5. **Compatibilidad con Launcher 1.0.0 (`BLOCKED` para futuro `0.7.0`):** documentado en la Sección 18; no se modificó el Launcher por restricción de alcance.

---

## 6. Cambios mínimos realizados

- **Sin nuevas claves TOML**, **sin cambios en el renderer**, **sin nueva arquitectura de sensores**, **sin UI propia de asignación**, **sin cambios en Launcher ni Installer**.
- Un único patch local de SDK (`0022-xinput-multiplayer-input.patch`) integrado en `patches/rexglue-local/series` y validado con `tools/setup_sdk.sh --check` (`16 patches de f5337cd + 21 local(is)`).
- Un único header de integración del applet (`src/switch_controller_applet.h`, 141 líneas) conectado mínimamente en `src/gh3_app.h`.
- Incorporación selectiva de `--input_udp_port` (`src/rexglue_script_input.h`) de Phase 10.0 exclusivamente para automatización dual.
- Suite host dedicada (`tests/test_multiplayer_input.py`) cubriendo modos, independencia, desconexión/reconexión, calibración, sensibilidades `0.50/1.00/2.00` y `AppletGate`.

---

## 7. Archivos y funciones modificados

| Archivo | Funciones / Componentes modificados | Tipo |
|---|---|---|
| `patches/rexglue-local/0022-xinput-multiplayer-input.patch` | Patch consolidado del SDK (`series` actualizado) | Producción |
| `sdk/include/rex/input/guitar_alt.h` | `kMaxGuitarControlUsers = 2`, `UseGuitarAlt`, `ResolveGuitarControlMode` | Producción |
| `sdk/include/rex/input/switch/switch_input_driver.h` | `ShowControllerSupport(...)` | Producción |
| `sdk/src/input/switch/switch_input_driver.cpp` | `GuitarMotionWorker` per-slot (`Read`, `ClearSlot`, `Run`), `Setup` (`HidNpadStyleSet_NpadFullCtrl`), `ReadGuitarMotion` (Handheld solo slot 0), `DispatchMenuShortcuts` (solo slot 0), `Poll` (neutralización en desconexión/reconexión y `suppress_until_release`), `ShowControllerSupport` (`hidLaShowControllerSupportForSystem`) | Producción |
| `sdk/include/rex/input/input_system.h` & `sdk/src/input/input_system.cpp` | `ReadDualSyntheticMotion`, `SyntheticGuitarRy`, `TraceGuitarAlt` por `user_index`, guardia `DeviceId::kInvalid`, `ShowControllerSupport`, `RefreshDevices` | Producción |
| `src/switch_controller_applet.h` & `src/gh3_app.h` | `AppletGate`, hook `REX_HOOK_RAW(sub_82103A18)` sobre `GetActiveControllers`, `Install` / `Shutdown` | Producción |
| `src/rexglue_script_input.h` | `UdpDualInputDriver` (`--input_udp_port`, default `0` deshabilitado) | Automatización |
| `tests/test_multiplayer_input.py` | 6 casos de pruebas host de multijugador e independencia | Pruebas host |

---

## 8. Integración y viabilidad del applet nativo

- **Viabilidad:** **CONFIRMADO — VIABLE** en modo Application mediante `hidLaShowControllerSupportForSystem(&result, &arg, false)`.
- **Punto de disparo:** `GetActiveControllers (0x82103A18)` llamado únicamente por `menu_select_controller.qb` al entrar a `MULTIPLAYER` o `CO-OP CAREER`.
- **Protección contra reaperturas (`AppletGate`):** `kVisitResetNs = 1.5 s` + `MarkPostApplet` garantiza que se muestre **una sola vez** por entrada al menú cuando `!(p1 && p2)`, nunca se reabra tras cancelar con `B` y nunca se ejecute en 1P ni durante gameplay activo.
- **Evidencia en Switch OLED (`Sesión 1B`):**
  - `19:04:38.303`: `SwitchInputDriver: launching native Change Grip/Order applet (min=2, max=2)` -> `Switch: out of focus` -> captura `03_applet_open.jpg` muestra la interfaz nativa con Slot 1 (Pro Controller) y Slot 2 disponible.
  - `19:04:44.608`: cancelación con `B` (`rc=0x00005D59`, `ok=false`) -> `Switch: in focus` en **4 ms** (`19:04:44.612`) -> `04_after_cancel.jpg` muestra *Select Controller* con P1 intacto en su escudo, sin botón fantasma (`suppress_until_release`), **30.6 FPS** y **0 audio underruns** (`478/478` buffers PCM activos).
  - **Sin apertura innecesaria (`T14`, `Sesión 2` y `Sesión 3B`):** al entrar a `MULTIPLAYER` con P1 y P2 conectados, `Change Grip lines: 0`.
- **Nota técnica del applet `ForSystem`:** en HOS 22.5.0, `ForSystem(..., false)` permite pulsar `A` incluso con 1 mando y muestra el banner superior informativo del sistema; si el usuario confirma con `<2` mandos, `SwitchInputDriver` reporta `ok=false`, no fuerza reasignación destructiva y GH3 mantiene *Select Controller* sin bloqueo.

---

## 9. Asignación y orden de dispositivos

- `SwitchInputDriver::Setup()` inicializa 4 slots (`HidNpadIdType_No1..No4`; solo slot 0 fusiona `HidNpadIdType_Handheld`) con `HidNpadStyleSet_NpadFullCtrl`, excluyendo Joy-Con horizontales individuales.
- Al confirmar Change Grip/Order (`ok=true`) o al cambiar el estado de conexión de un slot, `ShowControllerSupport` incrementa `connection_counter_` y `InputSystem::RefreshDevices()` realinea `SlotAssignment` en el orden exacto de Switch (`No1 -> P1`, `No2 -> P2`), reinicializando vibración y sensores solo en los slots afectados.
- Al cancelar (`ok=false`), se preservan los `DeviceId` existentes de los slots que no cambiaron, evitando desconectar momentáneamente a P1, pero neutralizando `slot.state` y activando `suppress_until_release` para evitar fugas del botón `B`.
- **Pendiente físico (`T12`):** el intercambio interactivo de orden `L+R` entre dos mandos físicos reales dentro de Change Grip/Order requiere validación física humana.

---

## 10. Resultados de las tres modalidades de control

| Modalidad | Configuración (`gh3.toml` / CLI) | Subtype P1 / P2 | Evidencia 2P | Resultado |
|---|---|---|---|---|
| **Controller** | `input_control_mode="controller"` | `0x01` / `0x01` | Phase 10.0 (`3` partidas Pro Face-Off) + Phase 10.1 host + `T11/T13/T17/T08` | **PASS** |
| **Guitar Strumming** | `input_control_mode="guitar_strumming"` | `0x07` / `0x07` (`mask=0xF13F`) | Host + Switch OLED `Sesión 2`: ambos escudos muestran guitarra (`01_select_controller_2p_guitar.jpg`), trastes `A/B/Y/X/L` + rasgueo `DD/DU` + acordes + Whammy/Star Power independientes, `0` underruns | **PASS** |
| **Guitar Tap** | `input_control_mode="guitar_tap"` | `0x01` / `0x01` (mapeo `ZL/L/R/ZR/A` sin rasgueo) | Host + Switch OLED `Sesión 3B` (canción completa Pro Face-Off Easy: P1 **99% / 240 streak / 62,509 pts**, P2 **86% / 7 streak / 12,934 pts**) + `Sesión 4 T05-synth` | **PASS** |

---

## 11. Independencia de Whammy y Star Power

- **Nivel 1 (Host + Switch OLED dual-synthetic) — `CONFIRMADO`:**
  - `Guitar Strumming` (`Sesión 2`, `whammy_sensitivity=0.50`, `star_power_sensitivity=2.00`):
    - Whammy P1 solo, P2 solo, ambos simultáneos (`16056 -> 32767`) y retorno a `0` sin cruce entre `user=0` y `user=1`.
    - Star Power P1 solo (`ly=28000 -> ry=32767`), P2 solo (`ly=28000 -> ry=32767`), ambos simultáneos y retorno a `-13057` sin cruce.
  - `Guitar Tap` (`Sesión 4 T05-synth`, sensibilidad `1.00`):
    - Whammy inyectado en `rx=32513` de forma aislada para `user=0`, para `user=1` y en simultáneo.
    - Star Power inyectado en `BACK (0x0020)` de forma aislada para `user=0`, para `user=1` y en simultáneo.
  - **Gameplay visual (`Sesión 3`, `03_gameplay_mid_sp.jpg`):** Star Power azul eléctrico (`x8`, rayos en el mástil izquierdo) activo exclusivamente en Player 1 mientras Player 2 continúa en modo normal sin activación cruzada.
- **Nivel 3 (Dos pares de Joy-Con físicos reales, `T16`) — `PENDIENTE`:** la separación per-slot de handles SixAxis (`slots_[0..3]` en `GuitarMotionWorker`) está implementada y auditada, pero requiere prueba física con dos pares de Joy-Con reales.

---

## 12. Resultados de calibración y reconexión

- **Calibración independiente (`CONFIRMADO` en host y Switch dual-synthetic; `PENDIENTE` en IMU físico dual):**
  - Cada slot en `GuitarMotionWorker` y cada `user_index` en `ReadDualSyntheticMotion` posee su propio `PhysicalGuitarTilt` (calibración en reposo, rechazo de pose inclinada inicial, filtrado exponencial, histéresis y timestamps independientes).
  - Verificados los extremos de sensibilidad **`0.50`**, **`1.00`** y **`2.00`** en `tests/test_multiplayer_input.py`, `Sesión 2` (`0.50` Whammy / `2.00` Star Power), `Sesión 3B` (`2.00` ambos -> `17.0 deg` SP, `7.5..18.0 deg` Whammy) y `Sesión 4` (`1.00` ambos -> `25.0 deg` SP, `10.0..30.0 deg` Whammy).
- **Desconexión y reconexión (`T06`, `CONFIRMADO` en host y Switch OLED `Sesión 2`):**
  - Al desconectar P2 (`set_connected(1, False)`), P1 continuó operando trastes (`0x1002`) y Whammy (`rx=32513`) sin ninguna interrupción ni cambio de `DeviceId`.
  - Al reconectar P2 (`set_connected(1, True)`), `user=1` volvió en neutro (`buttons=0x0000`, `rx=-27903`, `subtype=0x07`, cero entradas fantasma), recalibró en ~1 s y respondió inmediatamente a Whammy (`14593 -> 32513`) y traste (`0x8000`).

---

## 13. Combinaciones físicas de mandos verificadas

| Combinación | Estado | Evidencia / Limitación |
|---|---|---|
| T16C (Pro Controller virtual) + 2P virtual UDP (`Nivel 1`) | **CONFIRMADO (PASS)** | Sesiones 1B, 2, 3, 3B y 4 en Switch OLED |
| T16C + 1 par de Joy-Con físicos (`Nivel 2`, `T15`) | **PENDIENTE** | Requiere intervención humana física (desacoplar Joy-Con y emparejar con `L+R`) |
| Dos pares de Joy-Con físicos (`Nivel 3`, `T16`) | **PENDIENTE** | Requiere dos pares físicos de Joy-Con e intervención humana |
| Dos Pro Controller / 1 par Joy-Con + 1 Pro Controller | **PENDIENTE** | Sin hardware físico dual conectado durante la ejecución automatizada |

---

## 14. Compatibilidad con T16C

- **CONFIRMADO (PASS):** `T16C 2.5` (Pro Controller virtual `FullKey`) es 100% compatible con `HidNpadStyleSet_NpadFullCtrl`, `hidLaShowControllerSupportForSystem`, `study_runner.py`, captura `pixelPeek` (fuera de ventana activa de rendimiento), `inventory.nro`, `ftpd-classic.nro` y `UdpDualInputDriver`.
- La suite `out/automation/tests` pasó **`101/101`** sin cambios ni regresiones (`T19`).
- **Distinción explícita:** T16C emula un Pro Controller sin sensores SixAxis físicos independientes; por ello no sustituye la validación física de Nivel 2/3 (`T15`, `T16`).

---

## 15. Matriz de resultados (Host, Virtual, Híbrido y Físico)

**NRO evaluado:** `build/switch/gh3.nro` — SHA-256 `0f9d640b604cbec2a02027efe2741694311a0ed60c8b5fc5934f95f943a35a91` (`0x3dff000` bytes).

### Pruebas Host

- `tools/setup_sdk.sh --check`: **PASS** (`16 patches de f5337cd + 21 local(is)`).
- `pytest tests/test_multiplayer_input.py tests/test_guitar_tap_mode.py tests/test_joycon_motion_sensitivity.py tests/test_guest_waits.py`: **`17/17` PASS** (`2.96 s`).
- `pytest out/automation/tests`: **`101/101` PASS** (`0.35 s`).

### Matriz mínima en Switch OLED (T01–T19)

| ID | Escenario | Jug. | Tipo | Resultado observado | Veredicto |
|---|---|---:|---|---|---|
| T01 | Controller 2P | 2 | Virtual | Validado en Phase 10.0 (`3` partidas Pro Face-Off) + host + `T08`/`T11` | **PASS** |
| T02 | Guitar Strumming 2P | 2 | Virtual | `Sesión 2`: ambos `subtype=0x07`, dos iconos guitarra en *Select Controller*, trastes/rasgueo/acordes independientes | **PASS** |
| T03 | Guitar Tap 2P | 2 | Virtual | `Sesión 3B`: canción completa Pro Face-Off Easy (P1 99% / 240 streak / 62,509; P2 86% / 7 streak / 12,934) | **PASS** |
| T04 | Guitar Strumming Whammy/SP | 2 | Virtual (dual-synthetic) | `Sesión 2`: Whammy (`0.50`) y SP (`2.00`) independientes P1, P2 y simultáneos (físico dual -> `T16`) | **PASS (Nivel 1)** |
| T05 | Guitar Tap Whammy/SP | 2 | Virtual (dual-synthetic) | `Sesión 4 T05-synth` + `Sesión 3`: `rx=32513` y `BACK=0x0020` independientes; SP azul exclusivo P1 visual (`03_gameplay_mid_sp.jpg`) | **PASS (Nivel 1)** |
| T06 | Desconexión y reconexión | 2 | Virtual | `Sesión 2`: desconexión de P2 sin afectar a P1; reconexión neutra (`0x0000`), cero fantasma, recalibración inmediata | **PASS** |
| T07 | Sensibilidades `0.50` / `2.00` | 2 | Host + Virtual | Host (`0.50/1.00/2.00`) + `Sesión 2` (`0.50`/`2.00`) + `Sesión 3B` (`2.00`) + `Sesión 4` (`1.00`) | **PASS** |
| T08 | Controller 1P regresión | 1 | Virtual (`udp=0`) | `Sesión 4`: entrada a Quickplay y gameplay sin applet, `0` underruns | **PASS** |
| T09 | Guitar Strumming 1P regresión | 1 | Virtual (`udp=0`) | `Sesión 4`: `subtype=0x07`, sensores físicos activos (`25.0°` / `10..30°`), Quickplay OK, `0` underruns | **PASS** |
| T10 | Guitar Tap 1P regresión | 1 | Virtual (`udp=0`) | `Sesión 4`: sensores físicos activos, Quickplay OK, `0` underruns | **PASS** |
| T11 | Apertura applet nativo (`1P -> MP`) | 1→2 | Virtual (`T16C`) | `Sesión 1B`: Change Grip/Order abierto automáticamente al entrar a `MULTIPLAYER` (`03_applet_open.jpg`) | **PASS** |
| T12 | Conexión y orden en Change Grip/Order | 2 | Físico | Requiere 2 mandos físicos reales presionando `L+R` dentro del applet | **PENDING** |
| T13 | Cancelación segura del applet | 1 | Virtual (`T16C`) | `Sesión 1B`: `B` cierra el applet, vuelve a *Select Controller* sin reabrirse (`04_after_cancel.jpg`, `05_stable_no_reopen.jpg`) | **PASS** |
| T14 | Continuar sin applet innecesario | 2 | Virtual | `Sesión 2` y `Sesión 3B`: con 2 jugadores conectados, `Change Grip lines: 0` | **PASS** |
| T15 | T16C + par de Joy-Con físicos | 2 | Híbrido | Requiere desacoplar e interactuar físicamente con Joy-Con reales | **PENDING** |
| T16 | Dos pares de Joy-Con físicos | 2 | Físico | Requiere dos pares físicos de Joy-Con reales para IMU simultáneo | **PENDING** |
| T17 | Retorno del applet (audio/render) | 1 | Virtual (`T16C`) | `Sesión 1B`: foco recuperado en 4 ms, **30.6 FPS**, **0 audio underruns**, P1 intacto | **PASS** |
| T18 | Retorno al modo individual | 1 | Virtual (`T16C`) | `Sesión 1B` + `Sesión 4`: regreso al menú principal y arranque 1P limpio sin estados residuales | **PASS** |
| T19 | Automatización existente | 1/2 | Host + Virtual | `101/101` tests de automatización + ejecución completa de sesiones 1B–4 sobre `study_runner.py` | **PASS** |

---

## 16. Comparativa de rendimiento (`Phase 10.1.G`)

Escenario equivalente a Phase 10.0: *Hit Me With Your Best Shot*, Pro Face-Off (Easy), caché caliente (`/switch/p9/study/cache-p9`), Nintendo Switch OLED en **portátil stock verificado** (`1020.0 / 460.8 / 1331.2 MHz`).

| Métrica | Phase 10.0 — 1P caliente | Phase 10.0 — 2P Controller caliente | Phase 10.1 (`Sesión 3B`) — 2P Guitar Tap + sensores físicos (`sens=2.0`) | Delta vs. P10.0 2P |
|---|---:|---:|---:|---:|
| Fresh FPS | 29.996 | 29.990 | **29.966** | -0.024 FPS |
| Frametime p50 | 33.333 ms | 33.333 ms | **33.333 ms** | 0.000 ms |
| Frametime p95 | 33.445 ms | 33.486 ms | **33.502 ms** | +0.016 ms |
| Frametime p99 | 33.589 ms | 33.592 ms | **33.631 ms** | +0.039 ms |
| Frametime p99.9 | — | — | **66.419 ms** | — |
| Frametime máximo | 66.8 ms | 66.9 ms | **66.951 ms** | +0.05 ms |
| 1% low / worst 1s | — | — | **26.56 FPS / 28 FPS** | — |
| Frames ≥100 ms | 0 | 0 | **0** | 0 |
| Draw calls/frame | 551.8 | 608.6 | **683.1** (max 746.8) | +74.5 (partículas 99%/86% + SP) |
| Shaders / pipelines en song | 0 | 0 | **0 / 0** (`147/147` prewarm) | 0 |
| CPU acumulada avg | 191.7% | 213.6% | **213.68%** (max 234.0%) | **+0.08 pp** |
| RAM invitado / proceso | 442 MB | 442 MB | **442 MB / 3281 MB** | **0 MB** |
| Audio underruns | 0 | 0 | **0** (`11,209` pkts, `0` inv, `0` faltantes) | 0 |
| Temp SoC / placa | — | — | **37.6–41.0 °C / 39.8–42.1 °C** | Stock estable |
| Latencia despacho P1 / P2 | — | — | **p50 2.84 / 8.04 ms; max 5.15 / 10.46 ms** | Sin impacto |
| Notas acertadas P1 / P2 | — | — | **99% (240 streak) / 86% (7 streak)** | Independientes |

*Nota metodológica:* una captura preliminar (`Sesión 3`) que invocó `T16C pixelPeek` a `song_t=50.549 s` registró un único salto de `266.984 ms` atribuible al compositor de capturas (el renderer nativo reportó `0` slow frames durante toda la canción); al repetir sin `pixelPeek` intermedio (`Sesión 3B`), los frames `≥100 ms` fueron exactamente **`0`**. El coste medido del `GuitarMotionWorker` multi-slot + modo `guitar_tap` + hook del applet fue **indistinguible del ruido (`+0.08 pp` de CPU, `0 MB` RAM)**.

---

## 17. Regresión individual

- **CONFIRMADO (PASS):** las pruebas `T08` (`controller`), `T09` (`guitar_strumming` + sensores físicos) y `T10` (`guitar_tap` + sensores físicos) con `--input_udp_port=0` confirmaron arranque limpio a Quickplay y gameplay en Switch OLED sin disparar Change Grip/Order, preservando `subtype=0x07` en strumming, inicialización física de sensores y `0` audio underruns.
- Las suites históricas `tests/test_guitar_tap_mode.py`, `tests/test_joycon_motion_sensitivity.py` y `tests/test_guest_waits.py` pasaron íntegras sin modificación.

---

## 18. Compatibilidad futura con Launcher 1.0.0

Auditoría de solo lectura sobre `gh3-ns-launcher v1.0.0` (`a9c929d`):

- `src/install/manifest.hpp` define `kKnownBuilds[]` con hashes SHA-256 explícitos hasta GH3-NS `0.6.0` (`234146193d5708a07f863a7abaa740578b7a5b598591b9dc0f7540b0fac53598`).
- **Impacto confirmado si se sustituyera `gh3-nx.nro` por un futuro `0.7.0` sin actualizar el Launcher:**
  1. **Reconocimiento:** se clasifica como `InstallState::UnknownBuild` (`src/platform/switch/main.cpp:46`).
  2. **Bloqueo de NextLoad (`BLOCKED`):** `mapStateToCoreKey` devuelve `Key::invalid` -> `statusOf()` devuelve `Key::badNro` -> `Core` (`src/app/core.cpp:23`) marca `launchEligible = false` (`main.cpp:1087`), **bloqueando el lanzamiento desde Launcher 1.0.0**.
  3. **Settings Manager:** `capabilitiesForVerifiedSha256` devuelve todas las capacidades en `false`, ocultando/deshabilitando `Guitar Tap`, toggles independientes de Whammy/Star Power, sensibilidades y `user_language`.
  4. **Lanzamiento directo vía hbmenu (Application Mode):** no resulta afectado.
- **Alternativa recomendada (para autorización futura, fuera de Phase 10.1):** publicar una actualización menor sincronizada de Launcher (`v1.0.1` o `v1.1.0`) añadiendo la entrada `0.7.0` a `kKnownBuilds[]` con sus capacidades antes o junto con el release de GH3-NS `0.7.0`, sin relajar ni evadir la verificación por SHA-256.

---

## 19. Limitaciones y pruebas pendientes

1. **Pruebas físicas con intervención humana (`PENDIENTE`):**
   - **T12:** conexión y reordenamiento interactivo (`L+R`) de dos mandos físicos reales dentro de Change Grip/Order.
   - **T15 (Nivel 2 híbrido):** convivencia simultánea de T16C (Pro Controller virtual) + 1 par de Joy-Con físicos desacoplados.
   - **T16 (Nivel 3 físico dual):** dos pares de Joy-Con físicos reales validando calibración IMU independiente, Whammy simultáneo, Star Power simultáneo y desconexión/reconexión física tras el applet.
2. **Alcance reservado para Phase 10.2:** campañas completas de `Face-Off`, `Co-op Career`, `Battle`, escenarios gráficamente más exigentes, modo **Dock** stock y campaña extendida de estabilidad multijugador.
3. **Launcher 1.0.0:** bloqueo de NextLoad para un futuro NRO `0.7.0` hasta actualizar su manifiesto SHA-256.

---

## 20. Commit experimental y SHA-256 del NRO

- **Rama experimental:** `feature/local-multiplayer-input` (basada en `main` `5064dea`, sin merge ni push).
- **Commit de implementación:** `bdae9dc678fad7a39e453c2ec6f0249dbc23ea31` (`bdae9dc`).
- **Artefacto compilado:** `build/switch/gh3.nro` (`65,007,616` bytes / `0x3dff000`, `check_nro.py` OK).
- **SHA-256 del NRO experimental:** `0f9d640b604cbec2a02027efe2741694311a0ed60c8b5fc5934f95f943a35a91`.

---

## 21. Integridad de datos y estado del almacenamiento

- **Instalación principal (`/switch/gh3-nx/`) y `sys-clk`:**
  - `inventory.nro` BEFORE vs. AFTER: **`79/79` archivos idénticos por SHA-256 (`missing=0, extra=0, changed=0`)**.
  - `sys-clk` verificado en perfil `stock` (`5a1942cc16bb31f56dde4284d59552e9f59dee0b808740fe56e55cfc83bcbe29`).
- **Limpieza SD:** eliminados `/switch/p9/study/gh3-p101.nro`, `/switch/p9/study/logs/rex/rex_perfil.log` y los 8 directorios temporales `runs/p101_*`; preservados `/switch/p9/study/cache-p9`, `user-clean` y todas las herramientas vigentes.
- **Almacenamiento local:** `build/switch/gh3.nro` (`62 MiB`), `out/` (`2.8 GiB`, consolidado de fases previas), `scratch/` reducido a `97 MiB` tras eliminar WAVs crudos y dumps intermedios (`gh3_image.bin`, `hidla_probe.{elf,o,nro}`).

---

## 22. Veredicto final y recomendación

### Tabla de veredictos independientes

| Componente | Veredicto | Evidencia principal |
|---|---|---|
| BUILD ENVIRONMENT | **PASS** | Docker build OK, `setup_sdk.sh --check` OK (`16+21`), `check_nro.py` OK, `17/17` + `101/101` tests PASS |
| CONTROLLER 2P | **PASS** | Phase 10.0 (`3` partidas Pro Face-Off) + host + `Sesión 1B` |
| GUITAR STRUMMING 2P | **PASS** | Host + Switch OLED `Sesión 2` (`subtype 0x07` dual, 2 guitarras en *Select Controller*, 0 underruns) |
| GUITAR TAP 2P | **PASS** | Host + Switch OLED `Sesión 3B` (canción completa: P1 99% / 62,509 pts, P2 86% / 12,934 pts) |
| DUAL INPUT INDEPENDENCE | **PASS** | Host + Switch OLED (`Sesión 2`, `3`, `3B`, `4`): 0 entradas cruzadas, puntuaciones y trazas separadas |
| WHAMMY INDEPENDENCE | **PASS** | Nivel 1 confirmado en host + Switch OLED (`Sesión 2` `0.50`, `Sesión 4` `1.00`, `Sesión 3B` `2.00`); físico dual en `DUAL PHYSICAL MOTION` |
| STAR POWER INDEPENDENCE | **PASS** | Nivel 1 confirmado en host + Switch OLED (`ry=32767` / `BACK=0x0020` aislados y simultáneos + visual exclusivo P1 en `03_gameplay_mid_sp.jpg`) |
| SENSOR CALIBRATION | **PASS** | Per-slot `PhysicalGuitarTilt`, neutralización en desconexión y extremos `0.50/1.00/2.00` validados en host y Switch dual-synthetic |
| CONTROLLER RECONNECTION | **PASS** | Host + Switch OLED `Sesión 2 T06`: desconexión P2 sin afectar P1, reconexión neutra sin fantasma y recalibración |
| NATIVE CONTROLLER APPLET | **PASS** | Switch OLED `Sesión 1B`: apertura automática en `MULTIPLAYER` (`T11`), cancelación segura (`T13`), omisión con 2P (`T14`) |
| CONTROLLER ORDER ASSIGNMENT | **PENDING** | Implementado y verificado por código/host; reordenamiento físico `L+R` con 2 mandos reales (`T12`) pendiente de prueba humana |
| APPLET RESUME | **PASS** | Switch OLED `Sesión 1B T17`: foco en 4 ms, 30.6 FPS, 0 audio underruns, P1 preservado |
| T16C COMPATIBILITY | **PASS** | `T16C 2.5` + `study_runner.py` + `101/101` tests + sesiones 1B–4 sin regresiones |
| HYBRID PHYSICAL VALIDATION | **PENDING** | `T15` (T16C + 1 par Joy-Con físico) pendiente de intervención humana |
| DUAL PHYSICAL MOTION | **PENDING** | `T16` (2 pares de Joy-Con físicos con IMU simultáneo) pendiente de hardware/intervención humana |
| GLOBAL TOML COMPATIBILITY | **PASS** | 0 claves nuevas; 7 claves históricas reutilizadas con precedencia intacta |
| SINGLE PLAYER REGRESSION | **PASS** | Host (`17/17`) + Switch OLED `Sesión 4 T08/T09/T10` (`udp=0`, 0 underruns, sin applet) |
| HANDHELD STOCK PERFORMANCE | **PASS** | `Sesión 3B` (`1020/460.8/1331.2 MHz`): 29.966 FPS, `p95=33.502 ms`, `p99=33.631 ms`, `0` ≥100 ms, CPU 213.68%, 0 underruns |
| LAUNCHER COMPATIBILITY | **BLOCKED** | Launcher `v1.0.0` bloquea NextLoad en NROs fuera de `kKnownBuilds[]`; requiere actualización de manifiesto para `0.7.0` |
| DATA INTEGRITY | **PASS** | `inventory.nro` `79/79` SHA-256 exacto, `sys-clk` stock verificado, temporales SD eliminados |
| **PHASE 10.1** | **CONDITIONAL GO** | Implementación, applet, 3 modalidades, rendimiento stock e integridad PASS; condicionado a validación física humana (`T12/T15/T16`) y plan de actualización de manifiesto del Launcher antes de un futuro release `0.7.0` |

### Recomendación

1. **Validación física humana breve (5–10 min) opcional antes de iniciar Phase 10.2:** conectar dos pares de Joy-Con físicos (o 1 par + 1 Pro Controller) en la build `0f9d640b...` para cerrar **T12**, **T15** y **T16** (reordenamiento `L+R` en Change Grip/Order e independencia física real de Whammy/Star Power).
2. **Con autorización expresa, avanzar a Phase 10.2:** validación completa de `Face-Off`, `Pro Face-Off`, `Co-op Career`, `Battle`, escenarios exigentes, rendimiento en modo **Dock** stock y campaña de estabilidad multijugador, además de planificar la actualización coordinada del manifiesto de **Launcher** para el futuro ciclo `0.7.0`.
