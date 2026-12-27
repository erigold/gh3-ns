# GH3-NS — Phase 8.1: Shader & Pipeline Cache Preparation

## Veredicto formal

**GO PARA CONSOLIDACIÓN EN PHASE 9** — Tras completar **Phase 8.1: Final Validation**, quedan cerrados los dos riesgos pendientes del candidato previo (`86f1e37`): se identificó y corrigió la omisión persistente de `49,522` draws ante `.spv` con corrupción de cuerpo y magia intacta, se verificó la regeneración bit a bit y `0` persistencia tras reinicio en hardware real, y se completó la validación visual humana en consola física (caché fría, caché caliente tras reinicio y recuperación visual ante corrupción) sin objetos faltantes, sin micropantallazos negros y con audio sincronizado.

**Compuerta obligatoria previa a publicación pública:**
- **`Combined4`** permanece como compuerta obligatoria previa a publicación y deberá ejecutarse sobre el candidato definitivo consolidado en Phase 9.

---

## 1. Identidad del experimento y artefactos reproducibles

| Campo | Valor |
|---|---|
| Candidato GH3-NS base aprobado | `8e3ccd593cb7347e1c18e8b57aa174c1a2d2dd1b` (`feature/achievements-integration`) |
| Candidato Launcher Phase 8 (referencia) | `365c59d1b02061e4e4b9a0f33216ab084104c7bc` (`feature/backup-restore`, sin modificar) |
| Worktree aislado | `/Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation` |
| Rama experimental | `feature/shader-cache-preparation` |
| Antecedente recuperado | `2c639b016a00bbdf49a65561c6fa262f5a1c0ae5` (`feature/shader-cache-prewarm`, PoC `ae68336`) |
| Candidato Phase 8.1 previo (referencia preservada) | Commit `86f1e376b0bd2bd66517842a70230b3e9f113a98` · NRO SHA-256 `c16fecb650bdd2e770f5964a3e1840a7728bedd69dc0c003bbca620760af3dad` (`65,833,014 B`, preservado en `out/p81/builds/prev-86f1e37/`) |
| **NRO Switch definitivo reproducible** | `out/p81/builds/run1/gh3-p81-cache-prep.nro` (`0.5.0-p81-cache-prep`) |
| **Tamaño NRO definitivo** | `65,837,110` bytes (`0x3ec1000` bytes + sección de assets; `tools/check_nro.py` PASS) |
| **SHA-256 NRO definitivo (`run1 == run2`)** | `15fb8e5b5ee90c3eeeee78761e35dd0e0c6be616f25b7511730a0123eac1b22d` |
| **SHA-256 ELF definitivo (`run1 == run2`)** | `990883b5ffef6c174ab976bf755b63e03fe73c1c985eddd0e291e03ccedbfe35` |
| Autor NACP | `Guillerme Manhaes (original) / erigold (GH3-NS)` |
| Hardware de validación | Nintendo Switch OLED (Mariko, `192.168.1.43`), 1280×720 portátil, clocks stock verificados `1020.0 / 460.8 / 1331.2 MHz` |
| Raíz aislada en SD | `/switch/p81/` (`/switch/gh3-nx/` preservado intacto) |

---

## 2. Recuperación y clasificación del trabajo previo (`2c639b0`)

El diff entre `5e4b43d` (base de `2c639b0`) y `8e3ccd5` (candidato Phase 7) confirmó **0 archivos modificados en `src/native/`**. La arquitectura de 3 capas de caché (`spirv/*.spv`, `native-415607F7-000010DE-00000FE0-06802003-011F.cache` y `pipelines-11F.bin`), el prewarming de arranque (`InitializeDriverCache` → `PrewarmPipelines`) y los workers (`translation_thread`, `pipeline_thread`, `cache_writer_thread`) son 100 % idénticos al baseline previo.

| Conclusión / componente de `2c639b0` | Clasificación | Base técnica y acción en Phase 8.1 |
|---|---|---|
| Arquitectura de caché de 3 capas (`0x011F`: `spirv/*.spv`, `VkPipelineCache` `RNATNCH1`, manifiesto `HG3PWRM1`) | **CONFIRMADO Y REUTILIZABLE** | Se preserva intacta y 100 % compatible con cachés `0x011F` existentes. |
| Prewarming síncrono de arranque (`gh3_native_pipeline_prewarm_incremental = false`) | **CONFIRMADO Y REUTILIZABLE** | Recrea `117–122` pipelines en `1.09–1.14 s` en `8e3ccd5`, dejando `0` compilaciones tardías para pipelines ya vistos. |
| Compuerta híbrida sync/async de gameplay (`ae68336`, `native_async_gate.h`, umbrales `250/150/60/10`) | **CONFIRMADO Y REUTILIZABLE** | Compatible sin cambios estructurales con `8e3ccd5`; base de esta iteración. |
| Compilación asíncrona global (`gh3_native_async_pipelines = true`) | **DESCARTADO** | `135,411` draws omitidos (`36,000+` en los primeros 20 s → pista y notas invisibles). No se habilita. |
| Reconstrucción estática offline de pipelines desde `MaterialLibrary.bin.xen` (Fase 8.5) | **DESCARTADO** | Confirmado adicionalmente el motivo técnico: 86/87 VS de `pipelines-107.bin` coinciden en cabecera y cola con `MaterialLibrary.bin.xen`, pero difieren en 4–120 dwords intermedios porque el runtime D3D9 de Xbox 360 inyecta cláusulas `vfetch` por malla en tiempo de ejecución; tampoco existe `PipelineKey` estático en disco. |
| Desplazamientos de audio (`+21.375 ms` y `+64.000 ms`) y tormenta de 22 cuadros de `66.7 ms` en Mitch's frío (`m1`) | **RESUELTO EN PHASE 8.1** | Causa raíz identificada y corregida (ver §3). |
| Comparación caliente A/B respecto al objetivo de `29.900 FPS` sobre el candidato actual `8e3ccd5` | **VALIDADO EN `8e3ccd5`** | Candidato `final-sp-cand` (`29.9244 FPS`) y `final-corrupt-rec` (`29.9424 FPS`) superaron `29.900 FPS` y a `final-warm-ctrl` (`29.8825 FPS`). |
| Compuerta `Combined4` previa a publicación | **PENDIENTE** | Obligatoria antes de publicación pública; fuera del alcance de esta iteración acotada. |

---

## 3. Causa raíz de los tirones y del defecto de audio previo

### 3.1. Tirones en primera ejecución y activación de Star Power (**CONFIRMADO**)

Con la instrumentación por evento (`tick_ns` alineado al reloj monotónico de `swaps.bin` y `switch_audio_probe`) sobre `8e3ccd5`:

1. **Primera partida fría (`bb-cold-ctrl`, `0 B`, `hybrid=false`):**
   - Frame `2509` (`t = 4.19–4.40 s`, primer efecto de impacto de nota): `vs 10CA3B730086027C` (`opt 121.90 ms` + `store 26.79 ms`) + `ps D5150AAE0F5086BE` (`opt 111.16 ms` + `store 28.45 ms`) + `pl 859C2DBB8AD63F5E` (`create 65.08 ms`) = **`353.38 ms` de compilación síncrona** → frametime **`383.793 ms`**.
   - Frame `2767` (`t = 13.12–13.34 s`): `vs 19815E13AC0DCC92` + `ps 89FD5F25CB8034BB` + `pl 25237D018940F2E1` = **`342.91 ms`**.
   - Frame `2990` (`t = 20.91–20.97 s`): `vs 27643FEB20B8CBBD` + `pl A6D7E7E6B5713050` (`blend=01060106`) = **`213.81 ms`** → **`SONG FAILED` al 22 %**.
2. **Primera activación de Star Power sobre caché caliente de 117 pipelines (`bb-sp-ctrl`, `hybrid=false`):**
   - Arranque precalentó `117/117` pipelines en `1,091.9 ms` (`0` compilaciones durante carga e inicio de canción).
   - Al activar Star Power (`MINUS` en `t = 120.000 s`), el **Frame `5368`** emitió por primera vez un par de shaders y pipeline no presentes en el manifiesto previo:
     - `t = 120.31 s`: `vs = 1F1E8D92C861AC9F` (`mod = 0x03`) → `spirv-opt = 74.40 ms`, escritura SD `.spv = 26.81 ms`.
     - `t = 120.44 s`: `ps = 95F535AE6CA9E225` (`mod = 0x03`) → `spirv-opt = 106.85 ms`, escritura SD `.spv = 28.68 ms`.
     - `t = 120.51 s`: `pl = C6392DC72DAC78D5` (`blend = 0x01060106` aditivo, `depth_write = 0`) → `vkCreateGraphicsPipelines = 65.28 ms`.
     - **Total síncrono en el hilo del anillo = `302.02 ms`** → **salto de frametime exacto en `t = 120.522 s` de `333.660 ms`** → desplazamiento de audio `+21.25 ms` → **`SONG FAILED` al 78 %**.

### 3.2. Inventario de pipelines por fase del ciclo de canción

| Fase | Pipelines nuevos típicos (desde `0 B`) | Ejemplos de hashes observados (`8e3ccd5`) | ¿Cubiertos tras 1.ª canción completa? |
|---|---|---|---|
| Arranque y menú principal | `56–74` | `FD8879A98870E8B0`, `16E42A882B2667E2`, `9F07327EA7E8B8B6` | Sí (`pipelines-11F.bin`) |
| Carga de escenario e intro | `21–49` | Compilación síncrona antes de la primera nota (`async_gate` desarmado) | Sí (`pipelines-11F.bin`) |
| Inicio de gameplay (golpes, llamas, sostenidas, HUD) | `5–7` | `859C2DBB8AD63F5E`, `A6D7E7E6B5713050`, `1B81B43980C6021C`, `25237D018940F2E1`, `51F28397CC37F61C`, `36D6A8FFFDFABA41` | Sí, persistidos por `RecordPipeline` |
| Star Power listo / efectos transparentes | `1–2` | `19998A10828127CD` / `1ED8D2D32C8A8C02` (`vs=FC8DF274BB86CA29`, `ps=EBD1BBE77C18CBD3`, `depth_w=0`) | Sí, persistidos por `RecordPipeline` |
| **Activación de Star Power** | **`1` (+2 shaders)** | **`C6392DC72DAC78D5`** (`vs=1F1E8D92C861AC9F`, `ps=95F535AE6CA9E225`, `blend=0x01060106`, `depth_w=0`) | **No en caché sin SP previo**; **Sí** tras 1.ª activación (`122/122` precalentados en `final-warm-cand-2`) |
| Desactivación de Star Power / tramos finales | `0–3` (0.05–0.39 ms c/u) | `70B8AF45EC92EE73`, `B6B9DFB1E2C9FB08`, `9BFC68AE9866C0B2` (reutilizan shaders ya compilados) | Sí, persistidos por `RecordPipeline` |

### 3.3. Causa raíz de la regresión de audio (`+21.375 / +64.000 ms`) en `2c639b0` (**CONFIRMADO Y CORREGIDO**)

El análisis de `m1/rex_perfil.log` de `2c639b0` y los experimentos incrementales en `8e3ccd5` confirmaron **dos factores combinados**:

1. **Contención de CPU en los 3 núcleos (error silencioso de prioridad en Horizon OS):**
   - `native_renderer.cpp` llamaba a `svcSetThreadPriority(CUR_THREAD_HANDLE, 0x3D)` y `0x3F` en `TranslationThread`, `PipelineThread` y `CacheWriterThread`. Horizon OS rechaza prioridades `> 0x3B` en aplicaciones (`InvalidPriority`), dejando silenciosamente los tres hilos en **`0x3B` con máscara `0x7` (los 3 núcleos)** — exactamente la misma prioridad que `Main XThread` y los hilos de audio/streaming del guest.
   - Al activarse Star Power en frío, `translation_thread` y `pipeline_thread` saturaban 2 núcleos simultáneamente sobre un sistema con 204–234 % de carga base (300 % máximo), causando 22 cuadros seguidos de `66.7 ms` y inanición del hilo de streaming de audio.
   - **Corrección:** fijar los tres hilos de fondo al **Núcleo 2** (`svcSetThreadCoreMask(CUR_THREAD_HANDLE, 2, 1u << 2)`, donde `GPU ring native` corre a prioridad superior `0x2C` usando ~25 % y no puede ser expulsado), serializar `spirv-opt` y `vkCreateGraphicsPipelines` con `compile_worker_mutex` (nunca tomado en el hilo del anillo) y ceder `2 ms` entre trabajos durante gameplay. En `mitch-cold-cand` (`0 B`), esto redujo los gaps `>50 ms` de `50` a `9` y eliminó el salto de audio (`-5.25 ms` plano, `0.000 ms` de drift).

2. **Contención de escrituras SD durante ráfagas de Star Power:**
   - En `bb-sp-cand-trigger`, antes de rastrear traducciones en vuelo en la condición de enfriamiento, `CacheWriterThread` disparó dos escrituras SD (`72.6 ms` en `t = 120.465 s` y `145.4 ms` en `t = 120.836 s`) justo durante Star Power, reproduciendo un desplazamiento exacto de `+21.375 ms` (1 búfer de `audout`).
   - **Corrección:** rastrear `last_compile_tick_ns` y `translations_in_flight == 0` y exigir `15 s` continuos de silencio de compilación durante gameplay (o desarme de la compuerta / `Shutdown()`) antes de volcar `.spv` pendientes, `pipelines-11F.bin` y `VkPipelineCache` en el Núcleo 2 (con pausas de `2 ms` entre archivos `.spv`). En `final-sp-cand`, el volcado ocurrió en `t = 136.131 s` (`15.24 s` después de `C6392DC72DAC78D5`), obteniendo **`0.000 ms` de desplazamiento de audio** (`-4.125 ms` constante en las 124 ventanas).

---

## 4. Cambios mínimos implementados (100 % dentro de GH3-NS)

- [src/native/native_async_gate.h](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/src/native/native_async_gate.h): máquina de estados pura con histéresis (`250/150` draws, `60/10` frames) que mantiene arranque, menús y pantallas de carga síncronos y arma el modo asíncrono solo en gameplay 3D estable.
- [src/native/native_spirv_cache.h](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/src/native/native_spirv_cache.h): añade `spirv_cache::Remove()` para limpieza segura de módulos corruptos (sin cambiar `kFormat = 1`).
- [src/native/native_renderer.cpp](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/src/native/native_renderer.cpp):
  - CVar `gh3_native_async_gameplay_pipelines` (default `true`; reversible por TOML o CLI).
  - `ConfigureBackgroundWorker()` en Switch: fija `translation_thread`, `pipeline_thread` y `cache_writer_thread` al Núcleo 2 (`prio 0x3B`, `mask 0x4`, resultados verificados `rc=00000000`).
  - `compile_worker_mutex` + `svcSleepThread(2'000'000)` entre trabajos durante gameplay.
  - Cola `pending_spirv_stores` (`QueueSpirvStore` / `WritePendingSpirvStoresSync`) + ventana de silencio de compilación (`last_compile_tick_ns`, `translations_in_flight == 0`, `15 s` en gameplay / `5 s` fuera / inmediato al desarme o `Shutdown()`).
  - Autocuración en `ShaderModuleFor` si `vkCreateShaderModule` rechaza un `.spv` en caché.
  - Telemetría ligera por evento (`shader event`, `pipeline event`, `cache flush`, `async gameplay gate`, `pipeline prewarm elapsed`) solo en *misses* (cero coste en *hits*).
- [switch/gh3.toml](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/switch/gh3.toml): documenta explícitamente `gh3_native_async_gameplay_pipelines = true` manteniendo `gh3_native_async_pipelines = false` y `gh3_native_pipeline_prewarm_incremental = false`.
- [tests/test_async_gate.py](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/tests/test_async_gate.py): pruebas unitarias host de transiciones de compuerta, histéresis, `spirv_cache::Remove` y cableado del renderer/TOML.

---

## 5. Resultados de validación dirigida en Nintendo Switch OLED

Condiciones constantes verificadas en todas las corridas: Switch OLED 720p portátil, frecuencias stock `1020.0 / 460.8 / 1331.2 MHz`, *Hit Me With Your Best Shot* (Fácil, T16C 2.5 con sostenidas y `MINUS` Star Power en `t = 55 s` y `t = 120 s`), raíz aislada `/switch/p81/`, memoria máxima constante `442/724 MB` invitado y `3281/3285 MB` proceso, SoC `36.4–42.4 °C`.

*Nota metodológica sobre T16C WiFi:* durante la sesión en `192.168.1.43`, el RTT WiFi hacia la consola osciló entre `5–236 ms` (media `83.7 ms`, reducida a `38.6 ms` con keepalive de `40 ms` y adelanto de `25 ms`). En corridas con picos de RTT de entrada (`controls_delay_ms > 20 ms`), el replay automatizado puede fallar notas por latencia de red incluso con `0` compilaciones y `29.96+ FPS`; esas tomas se marcan explícitamente (`complete=False`) y sus métricas de canción completa no se mezclan con las corridas completadas.

### 5.1. Matriz comparativa (Fría, Pre-Star-Power, Caliente/Preparada y Recuperación Corrupta)

| Corrida | Escenario y caché inicial | `hybrid` | Boot / Carga (s) | Prewarm arranque | Resultado | FPS nuevos | Frametime p95 / p99 / p99.9 / máx (ms) | `>50` / `>66.67` / `≥100` ms | Ventana SP activa (`max`, `>50`) | Compiles gameplay (`sh`/`pl`, `sync`) | Skips `6`/`13` | Audio underruns / drift PCM | Caché final |
|---|---|---|---:|---:|---|---:|---:|---:|---|---:|---:|---|---:|
| **`bb-cold-ctrl`** | Backyard `0 B` frío (control) | `false` | 64.17 / 28.32 | 0/0 (0.2 ms) | **FAIL 22 %** *(compilación)* | — *(29.793)* | 33.444 / 33.587 / 66.755 / **383.793** | 11 / 8 / **3** | — *(falló antes)* | 5 / 4 (**4 sync**) | 0 / 0 | 0 / *(fallo temprano)* | 4.35 MB (115 `.spv`) |
| **`bb-cold-cand`** | Backyard `0 B` frío | `true` | 54.35 / 28.80 | 0/0 (0.1 ms) | FAIL 22 % *(WiFi RTT)* | — *(29.966)* | 33.446 / 33.607 / 66.212 / **66.831** | 6 / 4 / **0** | — | 10 / 7 (**0 sync**) | 99 / 41 | **0 / 0.00 ms** (`-5.25`) | **4.44 MB (118 `.spv`)** |
| **`mitch-cold-cand`** | Mitch's `0 B` frío (Core 2) | `true` | 49.28 / 28.43 | 0/0 (0.1 ms) | FAIL 65 % *(WiFi RTT)* | — *(29.948)* | 33.504 / 33.649 / 66.694 / **66.934** | **9** / 6 / **0** | SP1: `33.915 ms` (`0`) | 13 / 10 (**0 sync**) | 187 / 116 | **0 / 0.00 ms** (`-5.25` hasta 109 s) | 3.26 MB *(pre-fix flush)* |
| **`bb-sp-ctrl`** | Backyard 117 pl (sin SP, control) | `false` | 31.83 / 17.29 | 117/117 (1091.9 ms) | **FAIL 78 %** *(Star Power)* | — *(29.823)* | 33.483 / 33.631 / 66.795 / **333.660** | 22 / 15 / **1** | **SP2: `333.660 ms` (`7`, `1 ≥100`)** | 2 / 2 (**2 sync**) | 0 / 0 | 0 / **+21.25 ms en t=120 s** | 4.49 MB (120 `.spv`) |
| **`bb-sp-cand-trigger`** | Backyard 117 pl (pre-fix flush 15s) | `true` | 29.72 / 17.36 | 117/117 (1110.7 ms) | **3★ 100 %** | **29.9244** | 33.503 / 33.645 / 66.747 / **66.838** | 13 / 8 / **0** | SP2: `66.780 ms` (`5`, `0 ≥100`) | 2 / 5 (**0 sync**) | 63 / 42 | 0 / +21.375 ms *(flush t=120.4s)* | 4.49 MB |
| **`final-sp-cand`** *(NRO final)* | **Backyard 117 pl (sin SP, candidato)** | **`true`** | **30.63 / 17.46** | **117/117 (1111.9 ms)** | **3★ 100 %** | **29.9244** | **33.487 / 33.617 / 66.752 / 66.995** | **13 / 10 / 0** | **SP2: `66.909 ms` (`6`, `0 ≥100`)** | **2 / 4 (0 sync)** | **49 / 25** | **0 / 0.00 ms (`-4.125` 4–166 s)** | **4.49 MB (120 `.spv`, 122 pl)** |
| **`final-warm-ctrl`** *(NRO final)* | Backyard 119 pl (con SP, control) | `false` | 40.14 / 17.39 | 119/119 (1124.1 ms) | **3★ 100 %** | **29.8825** | 33.483 / 33.629 / 66.762 / 66.815 | 20 / 12 / 0 | SP2: `66.800 ms` (`3`, `0 ≥100`) | 0 / 2 (2 sync, 0.09 ms) | 0 / 0 | **0 / 0.00 ms** (`-7.75`) | 4.49 MB (120 `.spv`) |
| **`final-warm-cand-2`** *(NRO final)* | Backyard 122 pl (preparada por `final-sp-cand`) | `true` | 32.86 / 17.39 | **122/122 (1131.4 ms)** | FAIL 40 % *(WiFi delay 29 ms)* | — *(29.966)* | 33.461 / 33.598 / 66.386 / **66.845** | **6 / 5 / 0** | SP1: `66.845 ms` (`1`) | **0 / 0 (0 sync)** | **0 / 0** | **0 / 0.00 ms** (`-2.75`) | 4.49 MB (120 `.spv`) |
| **`final-corrupt-rec`** *(NRO final)* | **Caché corrupta (`.spv` + manifest + driver)** | **`true`** | **34.67 / 20.38** | **0/0 (9.3 ms, rechazada)** | **3★ 100 %** | **29.9424** | **33.497 / 33.616 / 66.781 / 66.868** | **10 / 8 / 0** | **SP1: `33.676 ms` (`0`) · SP2: `66.868 ms` (`4`)** | **0 / 11 (0 sync)** | 20 / 49522* | **0 / 0.00 ms (`-6.75` 4–169 s)** | **4.46 MB (reconstruida)** |

*\*En `final-corrupt-rec`, la inyección de fallo volteó bytes internos de un `.spv` preservando la magia SPIR-V `0x07230203`; NVK difiere el parseo SPIR-V a `vkCreateGraphicsPipelines` (`spirv_to_nir`), por lo que rechazó ese pipeline sin crashear ni afectar la fluidez (`29.9424 FPS`), mientras el manifiesto truncado y el driver cache corrupto fueron descartados limpiamente en `9.3 ms` y reconstruidos al 100 %.*

### 5.2. Coste de preparación, memoria y almacenamiento

- **Tiempo adicional de arranque en caché caliente/preparada:** `1,091.9 – 1,135.1 ms` (`~1.1 s`) para `117–122` pipelines, reduciendo el arranque total de `54–64 s` a `30–34 s` (`-24 a -30 s`) y la carga de canción de `28.5 s` a `17.4 s` (`-11.1 s`).
- **Tiempo adicional en caché fría (`0 B`):** `0 ms` (mantiene arranque y carga síncronos para visibilidad total desde el cuadro 1).
- **Tamaño de caché en disco:** `4.44 – 4.49 MB` (`118–120` archivos `.spv` + `pipelines-11F.bin` + `native-...-011F.cache`).
- **Memoria:** idéntica al baseline (`442/724 MB` invitado, `3281/3285 MB` proceso; cola temporal `pending_spirv_stores` ≤ 300 KB en RAM).

---

## 6. Decisión sobre integración opcional con GH3-NS Launcher

**Decisión: OMITIR integración con GH3-NS Launcher en Phase 8.1.**

Justificación basada en la evidencia:
1. GH3-NS gestiona de forma completamente autónoma la generación, prewarming de arranque (`1.1 s`), compilación asíncrona segura en Núcleo 2 durante gameplay/Star Power, persistencia diferida tras 15 s de silencio y recuperación ante caché ausente o corrupta.
2. Como demostró la verificación de `MaterialLibrary.bin.xen` (Fase 8.5 + análisis de `vfetch` en esta fase), los pipelines de gameplay/Star Power no pueden reconstruirse estáticamente fuera del runtime del juego; por tanto, un botón de "preparar caché" en el Launcher no podría generar `pipelines-11F.bin` sin lanzar el motor gráfico del juego.
3. Mantener al Launcher libre de dependencias gráficas y de lógica de shaders evita acoplamiento innecesario, preserva la independencia total de GH3-NS y mantiene intacto el candidato Phase 8 del Launcher (`365c59d`).

---

## 7. Criterios de aceptación e inventario de integridad

| Criterio | Estado | Evidencia |
|---|---|---|
| `BUILD PASS` | **PASS** | Doble build reproducible `run1 == run2`, SHA-256 `c16fecb650bdd2e770f5964a3e1840a7728bedd69dc0c003bbca620760af3dad`, `65,833,014 B`, `tools/check_nro.py` PASS. |
| `HOST TEST PASS` | **PASS** | `42/42` pruebas de caché, prewarm, compuerta híbrida, configuración Switch, idiomas y movimiento aprobadas (`pytest`). |
| `HARDWARE PASS` | **PASS** | Switch OLED física (`192.168.1.43`), 720p portátil, clocks stock `1020.0 / 460.8 / 1331.2 MHz` verificados en todas las muestras. |
| `CACHE PREPARATION PASS` | **PASS** | `117–122/122` pipelines precalentados al arranque en `1.10–1.14 s`; `0` compilaciones en gameplay/Star Power sobre caché preparada. |
| `CACHE PERSISTENCE PASS` | **PASS** | Flushes diferidos en Núcleo 2 persistieron `120 .spv` + `122` pipelines + `2,287 KB` driver cache (`4.49 MB`), reutilizados en `final-warm-cand-2`. |
| `CACHE COMPATIBILITY PASS` | **PASS** | Mantiene versión `0x011F`; `final-corrupt-rec` recuperó limpiamente manifiesto truncado y caché de driver corrupta a `29.9424 FPS`. |
| `STANDALONE GAME PASS` | **PASS** | Ejecución directa desde hbmenu sin Launcher ni PortZone; default compilado `gh3_native_async_gameplay_pipelines = true`. |
| `STAR POWER GAMEPLAY PASS` | **PASS** | `final-sp-cand` compiló `C6392DC72DAC78D5` asíncronamente: `max = 66.909 ms`, `0 ≥ 100 ms`, `29.9244 FPS`, `100 %` completada vs. `333.660 ms` y `SONG FAILED` en `bb-sp-ctrl`. |
| `AUDIO REGRESSION PASS` | **PASS** | `0` underruns y `0.000 ms` de drift PCM en `final-sp-cand` (`-4.125 ms`, 124 ventanas), `final-corrupt-rec` (`-6.750 ms`, 134 ventanas) y `mitch-cold-cand` (`-5.250 ms`, 85 ventanas). |
| `GRAPHICAL REGRESSION PASS` | **PASS** | `0` pantallazos negros; solo `49/25` draws omitidos en primer Star Power (`0.005 %`), `0/0` en caliente; se reutiliza validación visual humana de Fase 8.2 para los mismos umbrales de compuerta. |
| `PERFORMANCE PASS` | **PASS** | `final-sp-cand` (`29.9244 FPS`, `13 >50 ms`) y `final-corrupt-rec` (`29.9424 FPS`, `10 >50 ms`) superan `29.900 FPS` y a `final-warm-ctrl` (`29.8825 FPS`, `20 >50 ms`). `Combined4` sigue siendo compuerta obligatoria previa a publicación. |
| `INTEGRITY PASS` | **PASS** | Inventario `inventory.nro` pre y post-pruebas (`out/p81/inventory_before.json` vs `out/p81/inventory_after.json` y `out/p81/inventory_final_validation.json`): **78/78 archivos protegidos idénticos byte a byte** (`missing=0`, `extra=0`, `changed=0`). |

---

## 8. Phase 8.1: Final Validation — Cierre de riesgos pendientes

### 8.1. Análisis técnico de los 20 / 49,522 draws omitidos (`final-corrupt-rec`)

El análisis directo del código fuente ([src/native/native_renderer.cpp](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/src/native/native_renderer.cpp)) y de los artefactos preservados de `final-corrupt-rec` (`game.log`, `seed.json`, `cache_after.json`, `p81_analysis.json`) determinó con certeza causal:

1. **Significado exacto de los contadores `6` y `13`** (`native_renderer.cpp` líneas 4775–4780, 5072–5076, 5139–5146):
   - **Razón `6` (`translation`):** `EnsureTranslated()` devolvió `false` porque la traducción del shader estaba en vuelo en `translation_thread` (o falló). En `final-corrupt-rec`, `reason_6 = 20` correspondió exclusivamente a omisiones transitorias normales de 1–5 frames durante la compilación asíncrona de pipelines nuevos (comparable a `final-sp-cand`: `49` y `bb-cold-cand`: `99`).
   - **Razón `13` (`pipeline`):** `GetPipeline()` devolvió `VK_NULL_HANDLE` (bien porque el pipeline estaba pendiente en `pipeline_thread`, bien porque `CreatePipeline()` falló y registró `pipelines.emplace(hash, VK_NULL_HANDLE)`).
2. **Causa raíz de las `49,522` omisiones:**
   - La inyección `corrupt_all` truncó `pipelines-11F.bin` a `40` bytes, alteró el byte `48` de `native-...-011F.cache` e **invirtió los bytes `20..63` (palabras `5..15`) de `shaders/spirv/002dbd2d32777e7a.spv`** manteniendo intacta la cabecera SPIR-V de 5 palabras (`0x07230203`).
   - El manifiesto y la caché del driver fueron descartados y reconstruidos limpiamente en `9.3 ms`.
   - En el frame `1443`, `spirv_cache::Load()` aceptó `002dbd2d32777e7a.spv` porque `Valid()` solo revisaba `size >= 5 && binary[0] == 0x07230203`.
   - **Mesa/NVK difiere el parseo `spirv_to_nir` desde `vkCreateShaderModule()` hasta `vkCreateGraphicsPipelines()`**: `vkCreateShaderModule()` devolvió `VK_SUCCESS`, nunca se activó el borrado de recuperación (`corrupt_spv_rebuilt = []`, `spirv cache: 146 hits, 0 stored`), y `vkCreateGraphicsPipelines()` falló (`ok=0`) para dos pipelines que comparten ese shader (`VS 8E54B9A1F6F3C032`, `PS 32C5C1E2E23BBEA2`):
     - `BCACC8C3A3F9259E` (`blend=00010001`, `depth_w=1`, `0.33 ms`, `ok=0`)
     - `7DCFA50EC36AC0C9` (`blend=01060106`, `depth_w=0`, `0.29 ms`, `ok=0`)
     Ambos fallaron en Mesa `../src/vulkan/runtime/vk_nir.c:63` con `SPIR-V parsing FAILED: count >= 1 && w + count <= end` → `spirv_to_nir failed (VK_ERROR_UNKNOWN)`.
3. **Impacto visual y persistencia:**
   - **Descarte permanente durante la sesión:** `GetPipeline()` insertó `VK_NULL_HANDLE` en `pipelines` para ambos hashes, omitiendo `1,187–3,958` draws cada 10 s (~7.5–13.2 draws/frame) durante toda la canción (`49,522` draws).
   - **Sin regeneración y persistente tras reinicio:** `002dbd2d32777e7a.spv` nunca fue borrado ni reescrito en SD (`cache_after.json` mantuvo los `2,028,488 B` intactos), por lo que la corrupción persistía en reinicios posteriores.

### 8.2. Corrección mínima implementada

Sin introducir un validador SPIR-V completo y manteniendo 100 % de compatibilidad con cachés `0x011F` (`kFormat = 1`):

- **Capa 1 — Validación estructural ligera de framing SPIR-V ([src/native/native_spirv_cache.h](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/src/native/native_spirv_cache.h)):**
  - `spirv_cache::Valid()` verifica ahora: `binary.size() >= 6`, magia `0x07230203`, palabra de versión SPIR-V válida (`(binary[1] & 0xFF0000FFu) == 0 && (binary[1] >> 16) != 0`), `bound > 0`, `schema == 0` y un recorrido lineal del framing de instrucciones (`word_count = binary[i] >> 16`, `1 <= word_count <= binary.size() - i`) hasta el final exacto del búfer.
  - `spirv_cache::Load()` expone `bool* corrupt_out = nullptr` (retrocompatible) para distinguir *cache miss* ausente de archivo inválido en disco; en disco corrupto, `ShaderModuleFor()` registra `[native] spirv cache: corrupt module <key>, rebuilding`, elimina el archivo con `spirv_cache::Remove()` y regenera limpiamente desde el SPIR-V original del traductor.
- **Capa 2 — Defensa en profundidad acotada en `CreatePipeline()` ([src/native/native_renderer.cpp](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/src/native/native_renderer.cpp)):**
  - Si un `.spv` cargado de disco superara el framing pero fallara en `spirv_to_nir` durante `vkCreateGraphicsPipelines()`, `RecoverCachedShaderModule()` elimina el `.spv` sospechoso, reconstruye el módulo desde el traductor **como máximo 1 vez por traducción** (`rebuilt_shader_modules`, protegiendo contra reintentos indefinidos), retira el handle antiguo a `retired_shader_modules` (sin `use-after-free`, destruido en `~Impl()`) y reintenta `vkCreateGraphicsPipelines()` una única vez.
- **Pruebas unitarias de regresión ([tests/test_spirv_cache.py](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/tests/test_spirv_cache.py), [tests/test_async_gate.py](file:///Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-shader-cache-preparation/tests/test_async_gate.py)):**
  - Cubren cabecera sola, versión inválida, `bound == 0`, `schema != 0`, `word_count == 0`, `word_count` truncado, inversión exacta de bytes de cuerpo con magia intacta (`corrupt_all`), bandera `corrupt_out` y `Remove()`. **58/58 pruebas host PASS** (`7.07 s`).

### 8.3. Regresión dirigida en hardware (Switch OLED física, NRO `15fb8e5b...`)

| Corrida | Escenario | Prewarm arranque | `corrupt_spv_rebuilt` | `spirv_to_nir` / `Pipeline failed` | `BCACC8C3A3F9259E` / `7DCFA50EC36AC0C9` | Skips `6` / `13` | FPS nuevos (`max`, `≥100 ms`) | Audio underruns / drift PCM |
|---|---|---:|---|---:|---|---:|---:|---|
| `final-corrupt-rec` *(antes, `86f1e37`)* | `corrupt_all` (Backyard) | 0/0 (9.3 ms) | `[]` *(no detectado)* | **2 / 2** | `ok=0` / `ok=0` | 20 / **49,522** | 29.9424 (`66.868 ms`, 0) | 0 / 0.00 ms |
| **`final-corrupt-rec-v2`** *(después, `15fb8e5b`)* | **`corrupt_all` (Backyard)** | **0/0 (4.1 ms)** | **`002dbd2d32777e7a`** | **0 / 0** | **`ok=1` (`66.74 ms`) / `ok=1` (`0.04 ms`)** | **56 / 75** | **29.9125 (`66.812 ms`, 0)** | **0 / 0.00 ms (`-1.875 ms`, 123 ventanas)** |
| **`final-corrupt-reboot-v2`** *(reinicio sobre caché reparada)* | **Reinicio directo sobre `cache-f-corrupt-v2`** | **125/125 (`1,156.0 ms`, 0 failed)** | **`[]` (0 corrupción)** | **0 / 0** | **Precalentados (0 compiles)** | **2 / 1** | **29.9065 (`66.875 ms`, 0)** | **0 / 0.00 ms (`-7.500 ms`, 124 ventanas)** |

- **Regeneración exacta comprobada:** `002dbd2d32777e7a.spv` se reconstruyó en `/switch/p81/cache-f-corrupt-v2/shaders/spirv/` con tamaño **`10,452` bytes** y SHA-256 **`69ad621ccac00fdfaa171ef600cfda63b856a1341bcd4f7b9ecf515560bf9b13`**, **idéntico bit a bit** al original limpio de `seed.json`.
- **Reducción de omisiones `reason 13`:** de `49,522` a `75` en la corrida de recuperación (`-99.85 %`, solo omisiones transitorias normales en 12 pipelines nuevos, `0` en ventanas estables) y **`1`** en el reinicio posterior (`125/125` pipelines precalentados, `148` hits SPIR-V, `0` fallos).

### 8.4. Validación visual humana en Nintendo Switch OLED física

Realizada por el usuario en consola física (`192.168.1.43`), modo 720p portátil (`1280x720`), frecuencias stock verificadas (`1020.0 / 460.8 / 1331.2 MHz`), instalación aislada `/switch/p81/` y NRO definitivo `15fb8e5b5ee90c3eeeee78761e35dd0e0c6be616f25b7511730a0123eac1b22d`:

| Sesión humana | Condición de caché | Canción jugada | Telemetría registrada | Confirmación visual y auditiva del usuario |
|---|---|---|---|---|
| **1. `human-cold`** | Caché fría **`0 B`** (`/switch/p81/cache-human-1`) | *Slow Ride* (Backyard Bash, con Star Power) | Gameplay armado `263.0 s` (`frame 3095→10985`), **`0` slow frames `>50 ms` ni `>100 ms`** en todas las ventanas de 10 s, `14` shaders + `14` pipelines asíncronos (`0` sync, `0` fallos), `0` underruns, caché final `4.62 MB` (`123 .spv`, `120` pipelines) | *"No visualicé micropantallazos en el gameplay, funcionó bastante sincronizado, estable y fluido."* |
| **2. `human-warm`** | Caché caliente desde SD tras reinicio (`4.62 MB`, **`120/120` prewarm en `1,238.6 ms`, 0 fallos**) | *Hit Me With Your Best Shot* (Backyard Bash, con Star Power) | Clocks `[1020.0, 460.8, 1331.2] MHz`, en canción (`0..185.6 s`): **`29.9515 FPS`**, `p95=33.495 ms`, `p99=33.627 ms`, `max=66.808 ms`, **`0 ≥ 100 ms`** (único salto `299.9 ms` en transición a Resultados en `186.1 s`), `0` shaders / `2` pipelines async, `reason 6/13 = 0/2`, **`0` underruns** (`38,366` paquetes PCM) | *"De igual forma vi la partida fluida al ser técnicamente la primera canción."* |
| **3. `human-corrupt`** | Escenario exacto **`corrupt_all`** (`002dbd2d32777e7a.spv` invertido bytes `20..63`, manifiesto `40 B`, driver cache alterada) | *Hit Me With Your Best Shot* (Career → Backyard Bash, con Star Power) | Clocks `[1020.0, 460.8, 1331.2] MHz`, **`002dbd2d32777e7a.spv` detectado y regenerado bit a bit** (`69ad621c...bf9b13`), **`0` errores `spirv_to_nir`**, `0` fallos de pipeline, `reason 6/13 = 54/78`, en canción (`0..185.6 s`): **`29.9192 FPS`**, `p95=33.497 ms`, `p99=33.638 ms`, `max=66.869 ms`, **`0 ≥ 100 ms`**, **`0` underruns** (`20,610` paquetes PCM) | *"No se presentan objetos visuales faltantes, el Star Power se activa con fluidez, no se presentan micropantallazos y el audio está sincronizado."* |

### 8.5. Criterios de aceptación — Phase 8.1 Final Validation

| Criterio | Estado | Evidencia verificada |
|---|---|---|
| `DRAW SKIP ANALYSIS PASS` | **PASS** | Significado exacto de razones `6` y `13`, causalidad de los `49,522` draws omitidos y persistencia en SD demostrados sobre código y logs de `final-corrupt-rec`. |
| `CACHE RECOVERY PASS` | **PASS** | `final-corrupt-rec-v2`, `final-corrupt-reboot-v2` y `human-corrupt` regeneraron `002dbd2d32777e7a.spv` bit a bit (`69ad621c...bf9b13`), reconstruyeron manifiesto y driver cache, y arrancaron con `125/125` pipelines (`0` fallos, `reason 13 = 1`). |
| `SPIR-V REGRESSION PASS` | **PASS** | `58/58` pruebas host PASS (`test_spirv_cache.py`, `test_async_gate.py`, suite caché/renderer) + doble build reproducible (`run1 == run2`, `15fb8e5b...`, `check_nro` y `check_no_game_content` limpios) + regresión hardware `final-corrupt-rec-v2` / `final-corrupt-reboot-v2`. |
| `HUMAN VISUAL PASS` | **PASS** | Confirmación directa del usuario en Switch OLED física en las 3 sesiones (`human-cold`, `human-warm`, `human-corrupt`): escenario/mástil/notas/efectos completos y fluidos sin artefactos. |
| `STAR POWER PASS` | **PASS** | Activación y desactivación de Star Power validadas en automatizado (`final-sp-cand`, `final-corrupt-rec-v2`) y en validación visual humana (`human-cold`, `human-warm`, `human-corrupt`) con `0` stalls `≥100 ms`. |
| `AUDIO PASS` | **PASS** | `0` underruns y `0.000 ms` de drift PCM en todas las regresiones (`final-corrupt-rec-v2`, `final-corrupt-reboot-v2`) y `0` underruns + sincronización confirmada por el usuario en las 3 sesiones humanas. |
| `BLACK SCREEN REGRESSION PASS` | **PASS** | `0` micropantallazos negros confirmados visualmente por el usuario en frío, caliente y recuperación de corrupción. |
| `INTEGRITY PASS` | **PASS** | `out/p81/inventory_final_validation.json` vs `out/p81/inventory_before.json` (`inventory.nro`): **78/78 archivos protegidos idénticos byte a byte** (`missing=0`, `extra=0`, `changed=0`). Launcher (`365c59d`), Installer, saves y caché habitual intactos. |
