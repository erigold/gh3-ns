# GH3 Switch — Fase 7.1: Investigación y PoC de Joy-Con Motion Controls

- **Fecha:** 2026-12-20
- **Rama:** `feature/joycon-motion` (worktree limpio en `/Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-joycon-motion`)
- **Baseline:** `a2d52a3a9486f1fcab4c9e44d60bd83eb385d931` (`2026.12.20.1`, 30 FPS stock 720p portátil + D1–D6 + fix de micropantallazos negros)
- **Estado de `main`, renderer y D1–D6:** sin modificaciones.

---

## 1. Resumen ejecutivo

- **Reutilización máxima [CONFIRMADO]:** Los cinco parches previos de guitarra y movimiento (`patches/rexglue-local/0005`–`0009`) ya están integrados y activos en `patches/rexglue-local/series` sobre el baseline `a2d52a3`. Proveen el perfil XInput guitarra `0x07`, mapeo de Whammy en `sThumbRX`, proyección de Star Power en `sThumbRY`, proveedor sintético 1-eje y proveedor físico `libnx` con hilo auxiliar wait-free (`GuitarMotionWorker` + `PhysicalGuitarTilt`).
- **Joy-Con independientes vía `libnx` [CONFIRMADO]:** Desensamblando `libnx.a` y revisando `hid.h` se confirma que únicamente `HidNpadStyleTag_NpadJoyDual` admite `hidGetSixAxisSensorHandles(handles, 2, npad_id, style)`, entregando `handles[0]` (`device_idx=0`, LIFO `joy_dual_left_six_axis_sensor_lifo`, offset `+0x2568`) y `handles[1]` (`device_idx=1`, LIFO `joy_dual_right_six_axis_sensor_lifo`, offset `+0x2c70`). Hoy `GuitarMotionWorker` descarta uno de los dos handles al abrir; extenderlo para abrir y leer ambos simultáneamente es un cambio pequeño.
- **Estrategia mínima de simulación [CONFIRMADO]:** En modo guitarra `0x07`, `GuitarAltState` ignora y pone a cero `thumb_lx` y `thumb_ly` (stick izquierdo), mientras conserva botones (`A/B/Y/X/L`, D-Pad, `Start`, `Minus/Back`) y `thumb_rx` (Whammy tradicional). Reutilizando `thumb_ly` (Joy-Con izquierdo) y `thumb_lx` (Joy-Con derecho) para sintetizar dos `HidSixAxisSensorState` físicamente consistentes (gravedad 1G rotada, velocidad angular en vueltas/s, `sampling_number` monotónico, `IsConnected`), la simulación alimenta **exactamente el mismo procesador IMU** (`PhysicalGuitarTilt`) que los sensores físicos, es 100 % ortogonal a `thumb_rx` y botones, y funciona tanto con T16C (`setStick LEFT x y`) como con `--input_json_file` (`rexglue_script_input.h`) sin tocar firmware de T16 ni añadir infraestructura externa.
- **PoC mínima verificada [CONFIRMADO]:** El parche reversible `0016-xinput-guitar-dual-synthetic-poc.patch` (opt-in tras `--input_guitar_motion_dual_synthetic_poc=true`, default `false`) y `tests/test_joycon_dual_motion_poc.py` demuestran recepción independiente izquierda/derecha, progresión, retorno a neutro, simultaneidad, ausencia de movimiento y preservación de controles tradicionales; aplica limpio sobre `f5337cd` + serie `project8-sw` + `0001`–`0016`, pasa pruebas host con `hid.h` real y compila `input_system.o` para Switch ARM64 con `devkitA64 16.1.0`.

---

## 2. Componentes existentes y archivos relevantes

| Componente | Ubicación en `a2d52a3` | Estado sobre baseline |
|---|---|---|
| Perfil guitarra XInput `0x07` + Whammy `sThumbRX` + `input_guitar_alt` | `patches/rexglue-local/0005-xinput-guitar-alt.patch` (`include/rex/input/guitar_alt.h`, `src/input/input_system.cpp`) | **CONFIRMADO** activo en `series` |
| Proveedor sintético 1-eje (`sThumbRY` vía `thumb_ry`, `angle.x`) | `patches/rexglue-local/0006-xinput-guitar-motion.patch` (`include/rex/input/guitar_motion.h`, `src/input/input_system.cpp`) | **CONFIRMADO** activo en `series` |
| Proveedor físico `libnx` + `PhysicalGuitarTilt` + `GuitarMotionWorker` + `input_guitar_motion_physical*` | `patches/rexglue-local/0007-xinput-guitar-physical-motion.patch` (`include/rex/input/switch/guitar_motion_sensor.h`, `switch_input_driver.{h,cpp}`) | **CONFIRMADO** activo en `series` |
| Gesto breve bidireccional + latch de excursión (`full_excursion_`) | `patches/rexglue-local/0008-xinput-guitar-quick-motion.patch` | **CONFIRMADO** activo en `series` |
| Recuperación tras rechazo geométrico (`awaiting_neutral_`) y métricas de pico | `patches/rexglue-local/0009-xinput-guitar-motion-recovery.patch` | **CONFIRMADO** activo en `series` |
| Driver HID Npad Switch, estilos, botones y sticks | `sdk/src/input/switch/switch_input_driver.cpp` (parcheado vía `tools/setup_sdk.sh`) | **CONFIRMADO** (`HidNpadStyleSet_NpadStandard`, `padInitialize(No1, Handheld)`) |
| Entrada guionizada JSON/JSONL mezclable con T16C | `src/rexglue_script_input.h` (instalado en `src/gh3_app.h` `OnPreSetup`) | **CONFIRMADO** activo en Switch; fusiona ejes en `InputSystem::GetState` vía `MergeInto` |
| Suite de pruebas unitarias de guitarra/movimiento (referencia histórica) | No commiteadas en `a2d52a3` (presentes sin trackear en checkout hermano `gh3-ns/tests/test_xinput_guitar*.py`) | **CONFIRMADO** (4/4 pasan al ejecutarse contra `0005`–`0009`) |
| Automatización T16C (`switch_client.py` + `setStick` + OCR) | No commiteada en `a2d52a3` (presente en `gh3-ns/tools/switch_hardware.py` + carpeta externa `--automation`) | **CONFIRMADO**; T16C 2.5 expone botones, `setStick LEFT/RIGHT x y` y captura JPEG; sin comandos IMU |
| PoC dual sintética (esta investigación) | `patches/rexglue-local/0016-xinput-guitar-dual-synthetic-poc.patch`, `patches/rexglue-local/series`, `tests/test_joycon_dual_motion_poc.py` | **CONFIRMADO** en `feature/joycon-motion` |

---

## 3. Hallazgos confirmados

### 3.1. Rutas originales del guest Xbox 360 (`0x07`, clase 8) — **CONFIRMADO**

- **Identidad y controles tradicionales (`0005`):** Con `--input_guitar_alt=true` en `user_index == 0`, `GetCapabilities` anuncia `type = 1`, `sub_type = 0x07`, máscara `kGuitarAltButtons = 0xF13F` (`A/B/Y/X/LB`, `DPad`, `Start`, `Back`). `SwitchInputDriver` mapea `HidNpadButton_Minus` → `X_INPUT_GAMEPAD_BACK` (`0x0020`).
- **Whammy Bar (`sThumbRX`, `+0x0C` en `X_INPUT_STATE`):**
  - El guest lee `sThumbRX` en `0x82243918`, cuantiza `trunc((RX + 32767) / 256)` (`0x82243974`), centra en 128 y aplica zona muerta de ±50 unidades (`0x822285B0`, `0x822A4D70`), escalando por `1/77` a `rightx ∈ [-1, 1]`.
  - El reposo de fábrica en `guitar_globaltags.qb.xen` es `-0.76`. En `0005`, `GuitarAltWhammy(int16_t right_x)` proyecta `right_x ∈ [0, 32767]` a `sThumbRX ∈ [-27903, 32513]` (`rightx ∈ [-59/77, +1]`), produciendo control efectivo `[0, 1]` en `CheckNoteHoldPerFrame` (`0x8211C890`) → `control_whammy_pitchshift` (`1 - 0.057 * control`) y carga extra en sostenidos estrella vía `0x8211EAC0` / `star_power_whammy` (`|Δcontrol| > 0.03`).
- **Star Power (`sThumbRY`, `+0x0E` en `X_INPUT_STATE`, y `Back`/`Minus`):**
  - `0x82243830` invierte y cuantiza `floor((32767 - RY) / 256)`, aplica zona muerta ±50 y escala `1/77` a `righty ∈ [-1, 1]` (`RY` positivo reduce `righty`).
  - Reposo seguro: `kGuitarAltRestRy = 32767 - 179 * 256 = -13057` (`righty = +1/77`, por encima de cualquier umbral calibrable `[-1, 0]`).
  - Umbral de fábrica: `star_tilt_threshold = -1`, satisfecho a partir de `sThumbRY >= +32256` (bytes `1` o `0`).
  - Activación en `check_for_star_power_CFunc` (`0x82112898`): exige `star_power_usable` y `star_power_amount >= 50`.
    - **Ruta botón (`Minus`/`Back`):** flanco en `0x82112E60` → `0x82278050` (`snapshot+0x34 & 0x0100`). Independiente de `sThumbRY`; omite espera de rearme de inclinación.
    - **Ruta inclinación (`sThumbRY`):** `0x82112DF8` exige **3 lecturas consecutivas** con `righty <= star_tilt_threshold`. Tras disparar, `wait_for_inactive` requiere **30 observaciones** con `righty > star_tilt_threshold` para rearmar `star_power_usable = 1`.
  - Validado históricamente en Switch (`gh3_380`, `gh3_386`, `gh3_390`) para Whammy, Minus e inclinación sintética 1-eje.

### 3.2. Lectura independiente de Joy-Con en `libnx` — **CONFIRMADO**

Verificado directamente en `/opt/devkitpro/libnx/include/switch/services/hid.h` y desensamblado de `hidGetSixAxisSensorHandles` / `hidGetSixAxisSensorStates` en `/opt/devkitpro/libnx/lib/libnx.a`:

| Estilo `HidNpadStyleTag` | `total_handles` admitido | `handles[]` y LIFO en memoria compartida (`HidNpadInternalState`) | Capacidad física |
|---|---:|---|---|
| `NpadJoyDual` (Joy-Con separados en pareja) | `1` o **`2`** | `handles[0]` (`device_idx=0`) → `joy_dual_left_six_axis_sensor_lifo` (`+0x2568`); `handles[1]` (`device_idx=1`) → `joy_dual_right_six_axis_sensor_lifo` (`+0x2c70`) | **Dos sensores IMU independientes (L y R)** |
| `NpadHandheld` (portátil acoplado) | Solo `1` (`2` devuelve error `0x1759`) | `handles[0]` (`device_idx=2`) → `handheld_six_axis_sensor_lifo` (`+0x1e60`) | 1 sensor de cuerpo; sin rotación independiente de muñeca |
| `NpadFullKey` (Pro Controller / T16C) | Solo `1` (`2` devuelve `0x1759`) | `handles[0]` (`device_idx=2`) → `full_key_six_axis_sensor_lifo` (`+0x1758`) | 1 sensor (si el mando tiene IMU); T16C no emite IMU útil |
| `NpadJoyLeft` / `NpadJoyRight` (individual) | Solo `1` | `joy_left_six_axis_sensor_lifo` (`+0x3378`) / `joy_right_six_axis_sensor_lifo` (`+0x3a80`) | 1 sensor; controles insuficientes para guitarra completa |

- **Inicialización y ciclo de vida:** Cada handle requiere `hidStartSixAxisSensor(handle)` al abrir y `hidStopSixAxisSensor(handle)` al cerrar/cambiar estilo. `hidGetSixAxisSensorStates(handle, states, count)` lee sin IPC el anillo lock-free de 17 entradas (`HidNpadSixAxisSensorLifo`).
- **Frecuencia y coste:** El servicio HID actualiza a ~200 Hz (~5 ms/muestra). `GuitarMotionWorker` consulta cada 16 ms (~62,5 Hz) leyendo la última muestra (`count=1`). En Switch (`gh3_392`/`gh3_397`), 1 sensor costó ~3,6–6,6 µs lectura + ~7,4–11,4 µs conversión (~1,1 ms/s en hilo auxiliar); 2 sensores en el mismo bucle costarán ~2,2 ms/s (~0,22 % de un núcleo), con impacto despreciable sobre 30 FPS.
- **Desconexión y reconexión independiente:** En `NpadJoyDual`, cada LIFO expone su propio `sampling_number` y `HidSixAxisSensorAttribute_IsConnected` (además de `HidNpadAttribute_IsLeftConnected` / `IsRightConnected` en `PadState`). Si un Joy-Con cae o deja de avanzar >500 ms, su canal puede detenerse/reabrirse con backoff y publicar neutro (`kGuitarAltRestRy` para L, `0` contribución Whammy para R) sin bloquear al otro Joy-Con ni al hilo del juego (lectura wait-free por secuencia + `try_lock`).
- **Unidades de `HidSixAxisSensorState`:** `acceleration` en G (`|a| ≈ 1.0` en reposo), `angular_velocity` en vueltas/s (`0.05` vueltas/s = 18°/s), `angle` en vueltas integradas (`1.0 = 360°`, sujeto a deriva), `direction` matriz 3×3 de fusión de Horizon (`hidEnableSixAxisSensorFusion`).

### 3.3. Brechas del código actual frente al objetivo 7.x — **CONFIRMADO**

1. `GuitarMotionWorker` (`0007`) solo abre y gestiona **1** `HidSixAxisSensorHandle` (en `NpadJoyDual` elige `handles[0]` o `handles[1]` según `input_guitar_motion_physical_left`, nunca ambos).
2. El proveedor sintético previo (`0006`) solo escribía `sample.angle.x` y llamaba a `GuitarRyFromSyntheticSixAxis`, saltándose `PhysicalGuitarTilt` (calibración, gravedad, filtrado, `sampling_number`, recuperación).
3. `PhysicalGuitarTilt` (`0008`) activa `full_excursion_` (latch de `ry_ = 32767` al retorno) y usa `std::abs(filtered_deg_)` bidireccional; eso sirve para disparo de Star Power, pero **no** para Whammy proporcional (que requiere seguimiento continuo sin latch en ida y vuelta, aunque `pitch_deg()` sí sigue siendo continuo).
4. En `SwitchInputDriver::Setup()`, `padConfigureInput(kSlotCount, HidNpadStyleSet_NpadStandard)` ya soporta `JoyDual`, `Handheld`, `FullKey`, `JoyLeft` y `JoyRight`. `ReadGuitarMotion` ya detecta cambios entre `Handheld`, `FullKey` y `JoyDual` por slot y época.

---

## 4. Hipótesis pendientes

- **[HIPÓTESIS — Orientación y eje físico de agarre Joy-Con L / R]:** Falta confirmar en Switch con Joy-Con reales desacoplados (`NpadJoyDual`) qué eje/plano exacto de `acceleration` o `direction` corresponde a:
  1. Levantar/inclinar hacia arriba el **Joy-Con izquierdo** (Star Power, unidireccional hacia arriba para evitar falsos positivos al bajar la mano).
  2. Girar la muñeca con el **Joy-Con derecho** (Whammy proporcional) sin interferir con el rasgueo/botones y definiendo polaridad (giro en un sentido vs ambos sentidos) y rango angular cómodo (p. ej. 10°–45° o 10°–60°).
- **[HIPÓTESIS — Fusión `direction` vs `acceleration`]:** En `gh3_398` hubo 19 rechazos geométricos durante gestos rápidos porque `PhysicalGuitarTilt` proyecta `acceleration` crudo (`|a| ∈ [0.75, 1.25]` G, `u²+v² ≥ 0.09`). Evaluar en Switch si leer el vector gravedad desde `sample.direction` (matriz 3×3 fusionada por Horizon HID) reduce rechazos durante aceleración lineal rápida y evita singularidades de agarre.
- **[HIPÓTESIS — Composición Whammy físico (Joy-Con R) + Whammy tradicional (stick RX)]:** Componer ambos mediante `std::max(stick_whammy_axis, motion_whammy_axis)` antes de `GuitarAltWhammy(...)` permite mantener intacto el stick derecho tradicional cuando el Joy-Con derecho está en neutro (`motion_whammy_axis = 0`) y usar Whammy por muñeca cuando el stick está quieto (`stick_whammy_axis <= 0`). Falta validar ergonomía y que no haya ruido en reposo que dispare `star_power_whammy` (`|Δcontrol| > 0.03`).
- **[PENDIENTE — Validación física en Switch]:** No se ejecutó todavía NRO en consola real en esta fase; queda pendiente la validación automatizada con T16C del flujo dual sintético en consola y la validación humana con Joy-Con desacoplados.
- **[DESCARTADO]:** Modificar firmware T16C, módulos Atmosphère, emulación Bluetooth, servidores MCP o inyectar directamente Star Power / Whammy saltándose la cadena IMU → `sThumbRY`/`sThumbRX` → guest Xbox 360.

---

## 5. Arquitectura mínima seleccionada

```
Entradas tradicionales (T16C / Joy-Con / Pro):
  buttons (A,B,Y,X,L,DPad,Start,Minus/Back) ─────────────────────► GuitarAltState ──► X_INPUT_STATE.buttons
  thumb_rx (Whammy stick tradicional) ──────► max(rx, motion_rx) ─► GuitarAltWhammy ─► X_INPUT_STATE.thumb_rx

Movimiento Dual Joy-Con (mismo procesamiento para físico y sintético):
  [Físico NpadJoyDual] hidGetSixAxisSensorStates(handles[0], handles[1]) ──┐
                                                                           ├──► (HidSixAxisSensorState L, R)
  [Sintético PoC/Tests] T16C `setStick LEFT <R> <L>` / `--input_json_file` ┘         │
                        (thumb_ly -> L, thumb_lx -> R; 1G gravedad + gyro + seq)     │
                                                                                     ▼
                                                                  Procesador IMU compartido (L y R)
                                                                  - Calibración reposo (250 ms quieto)
                                                                  - Frescura (<=100 ms) y desconexión
                                                                  - Filtrado + zona muerta + retorno neutro
                                                                         │                    │
                                                                 L (tilt arriba)      R (giro muñeca)
                                                                         │                    │
                                                                         ▼                    ▼
                                                          sThumbRY ([-13057, 32767])   motion_rx ([0, 32767])
                                                          -> guest 0x82112DF8 (3x)     -> GuitarAltWhammy
```

**Por qué `(L = thumb_ly, R = thumb_lx)` es el mecanismo mínimo óptimo:**
1. En `GuitarAltState` (`0005`), `thumb_lx` y `thumb_ly` se descartan y ponen a `0`; el guest nunca los ve.
2. Es **100 % ortogonal** a `thumb_rx` (Whammy tradicional) y a todos los botones (`Minus` incluido).
3. En T16C, un único comando atómico `setStick LEFT <rot_R> <tilt_L>` gobierna ambos Joy-Con a la vez (o independientemente), mientras `setStick RIGHT <whammy> 0` y los botones siguen funcionando sin colisiones.
4. Al pasar por `merged.gamepad` en `InputSystem::GetState`, también acepta automáticamente trayectorias determinísticas desde `--input_json_file` (`src/rexglue_script_input.h`) mezcladas en paralelo con T16C vía `MergeInto`.
5. No introduce dependencias ni toca firmware del T16C, renderer ni D1–D6.

---

## 6. Cambios necesarios (para Fase 7.2 — implementación completa)

1. **Procesador dual reutilizable (`include/rex/input/switch/guitar_motion_sensor.h` + `guitar_motion.h`):**
   - Mantener `PhysicalGuitarTilt` (o parametrizarlo con modo direccional/unidireccional para Left Star Power y modo proporcional sin `full_excursion_` latch para Right Whammy).
   - Añadir proyección pura `GuitarWhammyCarrierFromDegrees(double deg, GuitarMotionRange range) -> int16_t` en `[0, 32767]` para alimentar `GuitarAltWhammy(std::max(stick_rx, motion_rx))`.
   - Mantener `SyntheticDualJoyConSource` (de `0016`) para que el modo sintético alimente exactamente ese procesador dual en lugar del atajo `angle.x` de `0006` (conservar compatibilidad de `0006` si conviene o reemplazarlo tras migrar pruebas).
2. **Proveedor físico dual en `SwitchInputDriver::GuitarMotionWorker` (`switch_input_driver.{h,cpp}`):**
   - Abrir ambos handles (`handles[0]` = L, `handles[1]` = R) cuando `style == HidNpadStyleTag_NpadJoyDual` y 1 solo handle cuando `style` es `NpadHandheld` o `NpadFullKey`.
   - Gestionar reconexión/backoff por canal independiente (`open_left`, `open_right`) y publicar atómicamente `(ry_left, whammy_carrier_right)` (dos `int16_t` empaquetados en el mismo `uint64_t` wait-free junto con `source` o en un struct protegido por secuencia seqlock ya existente!).
   - En `NpadHandheld` / `NpadFullKey`: publicar solo canal de inclinación (`ry_left`) y mantener `whammy_carrier_right = 0` (conservando Whammy en stick RX).
3. **Integración en `src/input/input_system.cpp`:**
   - Reemplazar el hook trace-only de `0016` por salida efectiva cuando el modo dual (sintético o físico) esté habilitado:
     - `merged.gamepad.thumb_ry = dual_out.ry` (solo cuando el canal L está calibrado y válido; si no, `kGuitarAltRestRy`).
     - `merged.gamepad.thumb_rx = GuitarAltWhammy(std::max<int16_t>(raw_rx, dual_out.whammy_carrier))`.
   - Conservar `input_guitar_alt=false` por defecto (o controlar activación mediante cvars claros) y preservar `Minus`/`Back` y todos los botones tradicionales.
4. **Cobertura de pruebas y validación en Switch:**
   - Pruebas host C++ cubriendo: Star Power por inclinación L (umbral `>= 32256`, 3 lecturas, rearme), Whammy proporcional por rotación R (reposo `0`, media carrera, máximo, retorno a `0`, sin falsos `|Δ| > 0.03` en reposo), simultaneidad L+R+botones+RX tradicional, desconexión de 1 Joy-Con en `NpadJoyDual`, y degradación limpia en `Handheld`/`FullKey`.
   - Validación automatizada en Switch con T16C (`setStick LEFT` + trastes/strum/Minus) y posterior validación humana con Joy-Con desacoplados para calibrar polaridad y ángulos cómodos.

---

## 7. Resultados de las pruebas realizadas

| Prueba | Resultado | Evidencia |
|---|---|---|
| Aplicación de serie completa sobre SDK base `f5337cd` (`project8-sw` + `0001`–`0016`) | **PASS [CONFIRMADO]** | `git apply --cached` sobre índice temporal contra `gh3-ns/sdk` en `f5337cd`: 0 errores. |
| PoC dual sintética en host C++23 con headers reales ReXGlue + `libnx/switch/services/hid.h` (`tests/test_joycon_dual_motion_poc.py`) | **PASS [CONFIRMADO]** | 1/1 (`0.47s`): calibración en ausencia de movimiento, deadzone con ruido, inclinación progresiva L + retorno neutro, rotación progresiva R + retorno neutro, movimientos simultáneos independientes L+R + preservación de `buttons` (incl. `BACK`/Minus) y `thumb_rx` (Whammy tradicional), y compatibilidad de API `0006`. |
| Compilación cruzada Switch ARM64 de headers parcheados (`-Wall -Wextra -Werror`) | **PASS [CONFIRMADO]** | `aarch64-none-elf-g++ (devkitA64) 16.1.0` (`-march=armv8-a+crc+crypto -mtune=cortex-a57 -D__SWITCH__ -DREX_PLATFORM_SWITCH=1`). |
| Compilación cruzada Switch ARM64 de `src/input/input_system.cpp` completo con parche `0016` | **PASS [CONFIRMADO]** | `aarch64-none-elf-g++ 16.1.0` generó `input_system.o` (613.968 bytes, código de salida `0`). |
| Regresión de parches existentes `0005`–`0009` (`gh3-ns/tests/test_xinput_guitar*.py`) | **PASS [CONFIRMADO]** | 4/4 pruebas aprobadas (`1.37s`). |
| Regresión de pruebas Switch en baseline (`tests/test_switch_apm.py`, `tests/test_switch_job_waits.py`) | **PASS [CONFIRMADO]** | 11/11 pruebas aprobadas junto con `test_joycon_dual_motion_poc.py` (`0.78s`). |
| Validación en consola Switch física (sintética T16C y Joy-Con reales) | **PENDIENTE** | Fuera de alcance de la fase de investigación/PoC mínima. |

---

## 8. Riesgos técnicos

1. **Singularidad y rechazos de gravedad en movimientos bruscos (Medio — CONFIRMADO en `gh3_398`):** Usar solo `sample.acceleration` con ventana `|a| ∈ [0.75, 1.25]` G rechaza muestras durante aceleraciones lineales rápidas o cuando el eje de rotación se alinea con la gravedad (`u²+v² < 0.09`). Mitigación: evaluar `sample.direction` (fusión de Horizon) o combinar giroscopio integrado a corto plazo con referencia de gravedad.
2. **Activación involuntaria de Star Power o Whammy al jugar (Medio — HIPÓTESIS):**
   - Si el Joy-Con izquierdo usa magnitud bidireccional (`std::abs`), bajar bruscamente la mano izquierda activaría Star Power; restringir a inclinación **hacia arriba** con zona muerta y confirmar 3 lecturas consecutivas en el guest.
   - En el Joy-Con derecho, jitter en reposo podría superar `|Δcontrol| > 0.03` en `star_power_whammy` o desafinar notas sostenidas; exigir zona muerta inicial (p. ej. 8°–12°) y filtro suave con retorno estricto a `0`.
3. **Emparejamiento y orden de jugadores al desacoplar Joy-Con (Bajo/Medio — CONFIRMADO en `gh3_394`):** Al desacoplar Joy-Con en medio de una partida, Horizon puede reasignar la pareja a `No2` si T16C u otro mando ocupa `No1`. `SwitchInputDriver` ya sigue el slot activo del usuario 0 y reinicia sensores por época; documentar orden de conexión en pruebas.
4. **Límite circular en sticks físicos vs cuadrado en T16C (Bajo — CONFIRMADO):** En un stick analógico físico, `(lx, ly)` simultáneo máximo en diagonal es `±23170` (~63,6° de los 90°), todavía por encima de los rangos típicos de saturación (35°–55°). En T16C `setStick LEFT x y` admite el cuadrado completo `[-32768, 32767]`.
5. **Presupuesto de rendimiento 30 FPS stock (Bajo — CONFIRMADO):** Mantener toda lectura `libnx` en el hilo auxiliar (`16 ms`) y el intercambio con `InputSystem::GetState` estrictamente wait-free (`try_lock` + seqlock atómico). Prohibido añadir IPC bloqueante en `GetState`.

---

## 9. Commits generados

En la rama `feature/joycon-motion` (sobre baseline `a2d52a3a9486f1fcab4c9e44d60bd83eb385d931`):

- `2d95ba4` — `poc(input): add dual synthetic Joy-Con IMU source feeding shared PhysicalGuitarTilt pipeline`
  - `patches/rexglue-local/0016-xinput-guitar-dual-synthetic-poc.patch`
  - `patches/rexglue-local/series`
  - `tests/test_joycon_dual_motion_poc.py`
- Commit siguiente en esta misma rama: este informe (`docs/sessions/2026-12-20-joycon-motion-investigation.md`).

---

## 10. Instrucciones concretas para que Codex continúe la implementación

1. **Punto de partida:** Trabajar en la rama `feature/joycon-motion` (worktree `/Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-joycon-motion`, nunca sobre `main`). No tocar renderer, D1–D6 ni firmware T16C.
2. **Evolucionar `0016` hacia Fase 7.2 (no reescribir `0005`–`0009`):**
   - Mantener `GuitarSyntheticSixAxisImu` y `SyntheticDualJoyConSource` (`thumb_ly` → L, `thumb_lx` → R) como proveedor sintético dual oficial compartiendo el mismo procesador IMU que los sensores físicos.
   - En `include/rex/input/switch/guitar_motion_sensor.h`:
     - Separar/parametrizar dos comportamientos sobre la misma base calibrada y anti-stale:
       - **Canal Izquierdo (Star Power):** inclinación hacia arriba (direccional configurable) → `sThumbRY ∈ [kGuitarAltRestRy, 32767]`.
       - **Canal Derecho (Whammy Bar):** rotación de muñeca **sin latch `full_excursion_`** → `whammy_carrier ∈ [0, 32767]` proporcional continuo con zona muerta y retorno limpio a `0`.
   - En `src/input/switch/switch_input_driver.{h,cpp}` (`GuitarMotionWorker`):
     - Cuando `style == HidNpadStyleTag_NpadJoyDual`, abrir `handles[0]` (L) y `handles[1]` (R) con `hidGetSixAxisSensorHandles(handles, 2, id, style)` e iniciar/leer/recuperar cada handle de forma independiente en el mismo bucle de 16 ms.
     - En `NpadHandheld` / `NpadFullKey`, abrir solo 1 handle (canal L/inclinación) y publicar `whammy_carrier = 0`.
     - Publicar ambos resultados (`int16_t ry`, `int16_t whammy_carrier`) de forma wait-free en `ReadGuitarMotion` (ampliar struct de retorno o empaquetar en un seqlock de 64 bits).
   - En `src/input/input_system.cpp`:
     - Conectar `thumb_ry` y `thumb_rx = GuitarAltWhammy(std::max<int16_t>(raw_rx, motion_whammy_carrier))` cuando el modo dual (sintético o físico) esté activo, manteniendo `Minus`/Back y botones tradicionales intactos.
     - Eliminar la bandera temporal `input_guitar_motion_dual_synthetic_poc` al promoverlo a la interfaz definitiva (mantener apagado por defecto salvo opt-in explícito hasta cerrar validación en hardware).
3. **Pruebas obligatorias antes de compilar NRO:**
   - Ampliar `tests/test_joycon_dual_motion_poc.py` para cubrir `whammy_carrier` proporcional (ida y vuelta continua sin latch), composición `max(raw_rx, motion_whammy_carrier)`, Star Power direccional L, desconexión de 1 solo Joy-Con en `NpadJoyDual` y fallback en `Handheld`/`FullKey`.
   - Ejecutar verificación de `series` con `tools/setup_sdk.sh --check` (o índice temporal sobre `f5337cd`), tests host (`pytest`) y compilación Switch ARM64 (`devkitA64`).
4. **Validación en consola (orden recomendado):**
   - **Paso A (automatizado con T16C, sin intervención humana):** Usar modo dual sintético con `setStick LEFT <rot_R> <tilt_L>` para verificar en gameplay real: (1) Whammy proporcional (pitch PCM + carga en sostenido estrella), (2) Star Power por inclinación L (3 lecturas + multiplicador + drenaje + rearme), (3) Minus sigue activando Star Power, (4) `setStick RIGHT <whammy> 0` sigue funcionando, (5) sin regresión en `input_guitar_alt=false` ni en frametimes stock 30 FPS.
   - **Paso B (validación humana breve con Joy-Con desacoplados):** Activar traza física dual para confirmar ejes/polaridad reales de `NpadJoyDual` (`handles[0]` L y `handles[1]` R) y evaluar si conviene migrar el cálculo de gravedad de `sample.acceleration` a `sample.direction`.
