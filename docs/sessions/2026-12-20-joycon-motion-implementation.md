# GH3 Switch — Fase 7.2 de Joy-Con Motion Controls

- Rama `feature/joycon-motion`, implementación `6b413bb` y retorno a neutral al perder el estilo emparejado en `5feca2c`, sobre la investigación `d068e22` y la PoC `2d95ba4`. Baseline de consola `a2d52a3`.
- NRO privado en `out/phase72/build/joycon-motion-final/gh3-joycon-motion-final.nro`. SHA-256 `0ed925fd82be87cc99c9ec8cae003986e4e396ed16cad1a14445cd20171fe9e4`, 65 726 518 bytes.
- Baseline archivado SHA-256 `2eefc6099493c88182e77ff4fb2f1a5a4a2582f592d14b6420600233da521c4a`. Configuración estable leída por FTP y respaldada en `out/phase72/t16c/preflight/original-gh3.toml`, SHA-256 `9f0a10e6101b339eff32499c2eeb213b61dfdbe94da25999a4edf074eae422e8`.

## Controles y opciones

El perfil guitarra se activa con `--input_guitar_alt=true`. Seleccionar un proveedor de movimiento por lanzamiento. Los proveedores están desactivados por defecto.

| Proveedor | Argumento |
| --- | --- |
| T16C o entrada guionizada | `--input_guitar_motion_dual_synthetic=true` |
| Sensores físicos | `--input_guitar_motion_physical=true` |
| Simulación histórica en stick derecho Y | `--input_guitar_motion_synthetic=true` |

- El sintético reutiliza `SyntheticDualJoyConSource`. `setStick LEFT <giro derecho> <inclinación izquierda>` alimenta los mismos procesadores calibrados del worker físico.
- Star Power entra desde `input_guitar_motion_star_power_deg=45` en dirección positiva. La salida queda alta durante la excursión positiva hasta volver a la zona neutral de ±5°. El guest mantiene su confirmación de tres lecturas consecutivas y su rearme tras 30 lecturas inactivas.
- El Whammy por muñeca es proporcional desde `input_guitar_motion_whammy_dead_deg=10` hasta `input_guitar_motion_whammy_full_deg=50`. Se combina por máximo con el stick derecho antes de la conversión del eje. Minus conserva el mapeo a Back.
- En `NpadJoyDual` cada sensor tiene su propio handle, referencia de reposo y control de frescura. Una desconexión libera su contribución y conserva la referencia para recalibrar al regresar a neutral. Si Horizon cambia el par a un estilo de Joy-Con individual, ambos canales de movimiento vuelven a neutral. La salida caduca a los 100 ms y el worker intenta reabrir un flujo detenido tras 500 ms. El juego lee una publicación atómica con una sola tentativa.
- `Handheld` y `FullKey` conservan la inclinación histórica de un sensor cuando se activa explícitamente el proveedor físico. El Whammy sigue en el stick derecho. Al pasar a JoyDual el izquierdo asume Star Power y el derecho Whammy. La opción anterior `input_guitar_motion_physical_left` desaparece al usar ambos handles.
- Los planos físicos provisionales son X para la izquierda y Y para la derecha, ambos con polaridad positiva. Se pueden ajustar por consola con `input_guitar_motion_physical_axis`, `input_guitar_motion_physical_invert`, `input_guitar_motion_physical_right_axis` e `input_guitar_motion_physical_right_invert`. Los planos admiten `x`, `y` y `z`.

## Verificación local

| Criterio | Resultado | Evidencia |
| --- | --- | --- |
| BUILD | **PASS** | GCC ARM64 15.2.0. Recompilación de `input_system.cpp` y `switch_input_driver.cpp` y enlace completo del NRO con los objetos y bibliotecas de la línea base. `tools/check_nro.py` confirmó NRO0 y sección de assets. |
| Serie SDK | **PASS** | `tools/setup_sdk.sh --check` verificó los 16 parches de project8-sw `3393f26` y 15 parches locales sobre ReXGlue `f5337cd`. |
| HOST TEST | **PASS** | Suite completa con dependencias locales reutilizadas, 364 pruebas. Se ejecutaron también 15 pruebas focalizadas, incluidas las históricas de guitarra del checkout hermano. |
| Regresión de código ajeno a entrada | **PASS** | Comparación con `a2d52a3` de renderer, audio, D1–D6, CMake y configuración Switch sin diferencias. |

La prueba host comprueba salida direccional a los 45°, tres lecturas altas del carrier, bloqueo hasta neutral, Whammy nulo/medio/máximo en ida y vuelta, composición con el stick, Minus, movimientos simultáneos, ruido en reposo y recuperación del procesador al quedarse obsoleto o perder un sensor. Los handles y la asignación `NpadJoyDual` se prueban con los Joy-Con reales.

## Switch física con T16C

Secuencia de control con el stick izquierdo de T16C. Usar `setStick LEFT 0 0` durante al menos un segundo al iniciar y entre gestos que deben rearmar Star Power.

| Comando T16C | Resultado esperado |
| --- | --- |
| `setStick LEFT 0 -24000` | Inclinar el Joy-Con izquierdo en sentido negativo y conservar la carga. |
| `setStick LEFT 0 24000` | Activar por la izquierda cuando el medidor esté listo. |
| `setStick LEFT 10922 0` → `setStick LEFT 26000 0` → `setStick LEFT 0 0` | Whammy sintético a media carrera, al máximo y de regreso a reposo. |
| `setStick LEFT 24000 24000` | Star Power y Whammy a la vez. |
| `setStick RIGHT 22000 0` / `click MINUS` | Whammy del stick derecho / activación por Back. |

- La primera prueba arrancó por NetLoader en Application Mode, mostró el subtipo `0x07` y abrió *Hit Me With Your Best Shot* en Backyard Bash a 1280×720. La traza de entrada registró `RY=32767` y `Whammy=32767` en simultáneo, luego `Whammy=0` con la izquierda aún levantada y finalmente `RY=-13057` al centrar ambos. También registró Back `0x0020` y `RX=20993` por stick derecho. La secuencia inicial, derivada de un replay de gamepad, falló la canción y no aportó evidencia de Star Power con la barra cargada.
- Evidencia privada en `out/phase72/t16c/synthetic-gameplay/`. El primer lanzamiento reutilizó el directorio de pruebas stock para el NRO transitorio. El reporte de perfil de esa primera corrida se escribió en el directorio de estudio. Las copias archivadas del baseline se conservaron. La configuración y los datos del juego instalado se consultaron en lectura. Los siguientes lanzamientos usaron el directorio de prueba `/switch/gh3-nx-joycon-phase72/`.
- En `synthetic-timed/`, el eje derecho produjo los carriers 0, 16 383 y 32 767, con retorno a 0. La segunda inclinación positiva, después de publicar reposo, volvió a dar `RY=32767`. Estas trazas comprueban la entrada XInput durante la prueba en consola. Las capturas de esa corrida muestran el medidor sin carga suficiente para certificar la activación dentro del juego.

- En `synthetic-aligned/` se usó el NRO de `5feca2c` y Strum con un adelanto de 35 ms. Las capturas 031–033 muestran sostenidos acertados. En el PCM alineado con el baseline, un pico de 741,0 Hz bajó a 719,0 Hz con medio giro; uno de 656,2 Hz a 617,4 Hz con giro máximo; y uno de 829,3 Hz a 797,1 Hz con el stick derecho. Después de centrar, el pico de 657,5 Hz del baseline correspondió a 657,7 Hz.
- Las capturas 034–036 muestran Star Power cargado, todavía listo con la inclinación negativa, y activo con la inclinación positiva. En la activación coincidieron ambos carriers al máximo. El juego registró un frame de 317 ms con dos shaders y un pipeline nuevos, tras el cual ambas salidas cedieron a neutral al vencer su frescura. El replay abandonó la canción antes de la segunda activación. La traza posterior muestra que el carrier volvió a armarse; falta observar el segundo disparo en el HUD dentro de la misma partida.

- `minus-control/` confirmó el botón alternativo en otra toma con carga lista. La captura 033 muestra Star Power activo y el log registra Back `0x0020` junto al traste rojo, con `RX=-27903` de reposo. El recorte de 3,847–41 s produjo 29,903 FPS nuevos, p95 de 33,508 ms y p99 de 33,663 ms. El mismo recorte del baseline archivado produjo 29,957 FPS, p95 de 33,501 ms y p99 de 33,631 ms. Ambas tomas tuvieron cero huecos de 100 ms o más. Es un recorte funcional con trazas y capturas.
- Las 13 capturas programadas en las tomas `synthetic-aligned/` y `minus-control/` conservaron imagen visible. La observación continua de micropantallazos queda en la prueba física.

Una última toma, `rearm/`, mantuvo la inclinación positiva 35,4 s. La traza conservó `RY=32767` al centrar solo el eje de Whammy, volvió a `RY=-13057` al centrar la izquierda y volvió a `RY=32767` tras un nuevo gesto. El medidor permaneció por debajo de la carga necesaria al final de la toma. Entre 3,847 y 80 s se midieron 29,927 FPS nuevos, p95/p99 de 33,467/33,577 ms y cero huecos ≥100 ms. El mismo recorte del baseline dio 29,953 FPS y 33,495/33,640 ms.

## Regresión y rendimiento en Switch

Se probó *Hit Me With Your Best Shot*, Easy, Backyard Bash en portátil a 1280×720, con movimiento y perfil guitarra desactivados. El perfilador confirmó 1020,0 / 460,8 / 1331,2 MHz y el límite de 30 FPS. Se usó el replay de gamepad del estudio anterior y se midieron cuadros nuevos, no solicitudes de swap.

| Corrida | Resultado | FPS nuevos | p95 / p99 | Huecos ≥100 ms |
| --- | --- | ---: | --- | ---: |
| Baseline `a2d52a3` archivado | 99 % de notas | 29,912 | 33,502 / 33,648 ms | 0 |
| Baseline `a2d52a3` repetido en el entorno de prueba | 92 % | 29,948 | 33,481 / 33,607 ms | 0 |
| Fase 7.2 apagada, vuelta 1 | 83 % | 29,948 | 33,480 / 33,594 ms | 0 |
| Fase 7.2 apagada, vuelta 2 | Falló al 41 % de la canción | — | — | 1 durante gameplay |
| Fase 7.2 apagada, vuelta 3 | 86 % | 29,954 | 33,479 / 33,612 ms | 0 |

La vuelta 2 registró un hueco de 267 ms a los 60,12 s durante la creación de dos shaders y un pipeline. El replay siguió tras el fallo; los cuadros del menú quedan fuera de la comparación de partidas completas. Las vueltas completas registraron cero underruns y cero huecos PCM dentro de gameplay. La cadencia con el modo apagado coincide con el baseline en las dos partidas completas. El porcentaje de aciertos fue menor y la demora mediana de envío de trastes desde el host también cambió, de 4,0 ms con el baseline repetido a 7,7–8,0 ms con el candidato. La regresión de entrada queda abierta. Evidencia en `out/phase72/t16c/motion-off/` y `out/phase72/t16c/baseline-same-setup/`.

## Prueba breve de planos físicos

1. Desacoplar ambos Joy-Con. En HOME, abrir **Mandos → Cambiar el orden o el modo de sujeción** y emparejarlos como jugador 1 pulsando simultáneamente L del izquierdo y R del derecho. Volver a GH3 con los Joy-Con. Mantener la consola portátil.
2. Usar `--input_guitar_alt=true --input_guitar_motion_physical=true --input_guitar_motion_physical_source=player --input_guitar_motion_physical_trace=true`. Mantener ambos mandos inmóviles un segundo en el agarre de juego.
3. Con el derecho inmóvil, levantar el izquierdo hasta unos 60°, mantenerlo dos segundos, volver a neutral dos segundos y luego bajarlo en sentido opuesto dos segundos. Volver al reposo.
4. Con el izquierdo inmóvil, girar la muñeca derecha hasta unos 30°, mantener dos segundos, continuar hasta unos 55° otros dos segundos, volver a neutral dos segundos y repetir en sentido opuesto.
5. Recuperar el log por FTP. Confirmar `style=0x04` y líneas de ambos lados. Para cada lado, comparar `angles_deg` con su valor de reposo, buscar el plano con excursión consistente y `plane_g2` superior a 0,09, y ajustar polaridad para que el gesto deseado dé un ángulo positivo. Repetir brevemente con los ajustes elegidos antes de fijar los valores por defecto.
6. En una canción Easy con Star Power cargado, repetir los casos positivos y negativos, mantener el gesto y comprobar el rearme tras regresar a neutral. En un sostenido, probar tres niveles de Whammy, regreso a reposo, movimiento simultáneo, Minus y stick derecho. Probar desconexión y reconexión de cada lado por separado y volver a iniciar con el modo de movimiento apagado.
7. Para comparar rendimiento usar las mismas opciones del baseline stock, 1280×720 portátil, 30 FPS, misma canción/dificultad/escenario e input equivalente. Apagar las trazas de entrada, comparar FPS y frametimes p95/p99 en tres corridas, y observar la consola durante gameplay para detectar micropantallazos negros.

## Estado al entregar la prueba física

| Criterio | Estado |
| --- | --- |
| BUILD PASS | Confirmado para el NRO de `5feca2c`. |
| HOST TEST PASS | Confirmado, 364 pruebas de suite y 15 pruebas focalizadas. |
| SYNTHETIC GAMEPLAY PASS | Validación dirigida de Star Power positivo, negativo con carga, Minus, Whammy sintético y tradicional, y simultaneidad en Switch. Rearme del carrier comprobado. Segundo disparo con carga en la misma partida pendiente. |
| PHYSICAL GAMEPLAY PASS | Pendiente de trazar poses, fijar planos/polaridades y probar cada Joy-Con. |
| REGRESSION PASS | Cadencia comparable con movimiento apagado en las partidas completas. La diferencia de aciertos del replay y la vuelta fallida siguen abiertas. |
| Rendimiento y micropantallazos con Joy-Con reales | Pendiente de observación directa con las trazas apagadas. |

La Switch quedó en el menú principal de la variante física con trazas. El lanzamiento transitorio está en `out/phase72/t16c/physical-probe/`, captura 022. El log de la próxima toma va a `sdmc:/switch/gh3-nx-joycon-phase72/runs/physical-probe/game.log`. Antes del lanzamiento, la lectura FTP volvió a cotejar la configuración estable y el perfil stock de sys-clk. La rama queda preparada para continuar tras la prueba de los dos mandos desacoplados.
