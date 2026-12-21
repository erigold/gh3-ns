# GH3 Switch — Fase 7.2 de Joy-Con Motion Controls

- Rama `feature/joycon-motion`, implementación `6b413bb`, retorno a neutral al perder el estilo emparejado en `5feca2c` calibración física en `a951e37` y sensibilidad configurable en `e5d2b69`, sobre la investigación `d068e22` y la PoC `2d95ba4`. Baseline de consola `a2d52a3`.
- NRO ajustable `e5d2b69` en `out/phase72/build/joycon-motion-25-30/gh3-joycon-motion-25-30.nro`. SHA-256 `d9bdf7eec304467033798ecb34936cc46746f50eb1008536c5277b00119f82ce`, 65 726 518 bytes.
- NRO privado de calibración física `a951e37` en `out/phase72/build/joycon-motion-physical/gh3-joycon-motion-physical.nro`. SHA-256 `fa6fd174b0ca3bc1438187c571abcfbbe6ac8df6a55f530b6e705efe810d307d`, 65 726 518 bytes.
- Las corridas sintéticas y de regresión previas usaron el NRO de `5feca2c`. SHA-256 `0ed925fd82be87cc99c9ec8cae003986e4e396ed16cad1a14445cd20171fe9e4`.
- Baseline archivado SHA-256 `2eefc6099493c88182e77ff4fb2f1a5a4a2582f592d14b6420600233da521c4a`. Configuración estable leída por FTP y respaldada en `out/phase72/t16c/preflight/original-gh3.toml`, SHA-256 `9f0a10e6101b339eff32499c2eeb213b61dfdbe94da25999a4edf074eae422e8`.

## Controles y opciones

El perfil guitarra se activa con `--input_guitar_alt=true`. Seleccionar un proveedor de movimiento por lanzamiento. Los proveedores están desactivados por defecto.

| Proveedor | Argumento |
| --- | --- |
| T16C o entrada guionizada | `--input_guitar_motion_dual_synthetic=true` |
| Sensores físicos | `--input_guitar_motion_physical=true` |
| Simulación histórica en stick derecho Y | `--input_guitar_motion_synthetic=true` |

- El sintético reutiliza `SyntheticDualJoyConSource`. `setStick LEFT <giro derecho> <inclinación izquierda>` alimenta los mismos procesadores calibrados del worker físico.
- Star Power entra desde `input_guitar_motion_star_power_deg=45` en dirección positiva. La salida queda alta durante la excursión positiva hasta volver a la zona neutral de ±5° en simulación y ±15° con el par físico al umbral inicial. El guest mantiene su confirmación de tres lecturas consecutivas y su rearme tras 30 lecturas inactivas.
- El Whammy por muñeca es proporcional desde `input_guitar_motion_whammy_dead_deg=10` hasta `input_guitar_motion_whammy_full_deg=50`. Se combina por máximo con el stick derecho antes de la conversión del eje. Minus conserva el mapeo a Back.
- En `NpadJoyDual` cada sensor tiene su propio handle, referencia de reposo y control de frescura. Una desconexión libera su contribución y conserva la referencia para recalibrar al regresar a neutral. Si Horizon cambia el par a un estilo de Joy-Con individual, ambos canales de movimiento vuelven a neutral. La salida caduca a los 100 ms y el worker intenta reabrir un flujo detenido tras 500 ms. El juego lee una publicación atómica con una sola tentativa.
- `Handheld` y `FullKey` conservan la inclinación histórica de un sensor cuando se activa explícitamente el proveedor físico. El Whammy sigue en el stick derecho. Al pasar a JoyDual el izquierdo asume Star Power y el derecho Whammy. La opción anterior `input_guitar_motion_physical_left` desaparece al usar ambos handles.
- Los planos físicos son X para la izquierda y Y para la derecha, ambos invertidos a partir de las tomas físicas. Se pueden ajustar por consola con `input_guitar_motion_physical_axis`, `input_guitar_motion_physical_invert`, `input_guitar_motion_physical_right_axis` e `input_guitar_motion_physical_right_invert`. Los planos admiten `x`, `y` y `z`.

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

- `minus-control/` confirmó el botón alternativo en otra toma con carga lista. La captura 033 muestra Star Power activo y el log registra Back `0x0020` junto al traste rojo, con `RX=-27903` de reposo. El recorte de 3,847–41 s produjo 29,903 FPS nuevos, p95 de 33,508 ms y p99 de 33,663 ms. El mismo recorte del baseline archivado produjo 29,957 FPS, p95 de 33,501 ms y p99 de 33,631 ms. Ambos recortes tuvieron cero huecos de 100 ms o más. Es un recorte funcional con trazas y capturas.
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

## Estado antes de la primera toma física

| Criterio | Estado |
| --- | --- |
| BUILD PASS | Confirmado para el NRO de `5feca2c`. |
| HOST TEST PASS | Confirmado, 364 pruebas de suite y 15 pruebas focalizadas. |
| SYNTHETIC GAMEPLAY PASS | Validación dirigida de Star Power positivo, negativo con carga, Minus, Whammy sintético y tradicional, y simultaneidad en Switch. Rearme del carrier comprobado. Segundo disparo con carga en la misma partida pendiente. |
| PHYSICAL GAMEPLAY PASS | Pendiente de trazar poses, fijar planos/polaridades y probar cada Joy-Con. |
| REGRESSION PASS | Cadencia comparable con movimiento apagado en las partidas completas. La diferencia de aciertos del replay y la vuelta fallida siguen abiertas. |
| Rendimiento y micropantallazos con Joy-Con reales | Pendiente de observación directa con las trazas apagadas. |

La Switch quedó en el menú principal de la variante física con trazas. El lanzamiento transitorio está en `out/phase72/t16c/physical-probe/`, captura 022. El log de la próxima toma va a `sdmc:/switch/gh3-nx-joycon-phase72/runs/physical-probe/game.log`. Antes del lanzamiento, la lectura FTP volvió a cotejar la configuración estable y el perfil stock de sys-clk. La rama queda preparada para continuar tras la prueba de los dos mandos desacoplados.

## Primera toma con los Joy-Con desacoplados

La consola cambió a `NpadJoyDual` (`style=0x04`). Libnx inició por separado los handles `0x00000005` y `0x00010005`. Se recogieron 1 097 muestras trazadas por lado desde el cambio de estilo. El log y el perfil están en `out/phase72/t16c/physical-imus/`.

- Izquierdo. En la primera elevación, el plano X pasó de aproximadamente −100° a −127° y conservó una proyección gravitacional cercana a 1 G². El movimiento opuesto lo llevó a unos −75°. El plano Y cambió poco durante esa secuencia. El reposo aprendido al conectar, −75,3°, se había desplazado unos 24° al adoptar el agarre de juego. El carrier permaneció en −13 057; esta primera secuencia no alcanzó 45° respecto del agarre estable.
- Derecho. El plano Y presentó las excursiones más claras, de aproximadamente −80° y −150° respecto del agarre, con `plane_g2` entre 0,9 y 1,0 G² en las poses sostenidas. X se acercó a la singularidad durante el primer giro. Con la polaridad original, las poses sostenidas entregaron Whammy cero.
- La polaridad candidata para la segunda toma fue X invertido a la izquierda y Y invertido a la derecha. El umbral permaneció en 45° y se tomó el reposo antes de mover los mandos.

## Segunda toma y ajuste físico

La toma con X e Y invertidos calibró el reposo en −99,2° a la izquierda y 178,1° a la derecha. Evidencia en `out/phase72/t16c/physical-polarity-log/`.

- El izquierdo llegó a +43,2° en la toma y el movimiento contrario dio −24,4°. RY permaneció en reposo. Al devolver la mano al agarre, la postura estable quedó entre +10° y +14° respecto al reposo inicial. Esto excede la zona de rearme física de ±5° que usó ese NRO.
- El derecho devolvió aproximadamente 21 200–24 500 durante la primera pose sostenida, 32 767 durante la segunda y 0 al centrar o girar en sentido contrario. El izquierdo se mantuvo en reposo durante los giros derechos.
- El ajuste físico fija X invertido para Star Power y Y invertido para Whammy. Con el umbral inicial de 45°, la zona neutral física sube a ±15°. El código conserva al menos 5° entre la zona neutral y cualquier umbral configurado. La simulación conserva ±5°. La prueba host cubre la recuperación de una interrupción geométrica al regresar 12° respecto al reposo, la ausencia de disparo a 43° y la activación y el rearme por encima de 45°.

Para `a951e37`, `tools/setup_sdk.sh --check` verificó la serie SDK, el NRO enlazó completo y pasó `tools/check_nro.py`. La suite host pasó 364 pruebas y se repitieron 15 pruebas focalizadas. El lanzamiento con las nuevas opciones por defecto quedó en el menú principal mediante NetLoader. Sus argumentos están en `out/phase72/t16c/physical-validation/launch.json`.

## Partida manual con los Joy-Con

Con `a951e37`, la captura `out/phase72/t16c/physical-validation/later-in-song.jpg` muestra Star Power activo. El jugador confirmó una activación al levantar el izquierdo, después de varios intentos, y percibió el Whammy físico como leve al girar rápido. Reportó cero destellos negros durante la partida.

- El log `out/phase72/t16c/physical-validation-evidence/game.log` registra dos excursiones izquierdas con `RY=32767`, de 1,28 y 0,21 segundos entre la primera y última muestra trazada de cada una. Hubo reposo entre ambas y cero flancos de Back en el log. Un segundo disparo en el HUD sigue pendiente.
- El derecho produjo valores intermedios y 32 767, con retorno a cero. El máximo sigue siendo el recorrido del eje que acepta el juego de Xbox 360.
- Durante una interrupción de 8,92 s del izquierdo, el derecho publicó 43 muestras. Durante otra de 6,07 s del derecho, el izquierdo publicó 29. Cada sensor volvió a abrir su propio handle, mantuvo salida neutral durante la recuperación y recuperó la calibración. El perfilador registró 48 muestras a 1020,0 / 460,8 / 1331,2 MHz. La toma con trazas confirma los clocks y el resultado visual de esa partida.

## Sensibilidad configurable

Los valores físicos por defecto pasan a 25° para Star Power y 30° para Whammy máximo, según el ajuste indicado tras la partida. La zona neutral izquierda sigue en 15° con el umbral de 25°, y el Whammy empieza desde 10°. La detección izquierda permite recuperarse tras una pérdida breve de orientación si el gesto todavía no se ha disparado. La frescura del flujo conserva el límite de 100 ms. Si el gesto ya estaba activo, una muestra inválida exige volver a neutral.

Agregar las siguientes claves al nivel raíz de `gh3.toml`, al lado del NRO, y reiniciar GH3 al cambiar un valor. El preset de simulación conserva 45° para Star Power y 50° para Whammy máximo.

```toml
input_guitar_alt = true
input_guitar_motion_physical = true
input_guitar_motion_physical_star_power_deg = 25.0
input_guitar_motion_physical_whammy_full_deg = 30.0
```

Se verificó el NRO `e5d2b69` con `tools/check_nro.py`, la serie SDK completa, 364 pruebas host y 15 pruebas focalizadas. La prueba en consola usó el TOML de `sdmc:/switch/gh3-nx-joycon-2530/`. Las opciones de entrada se leyeron desde ese archivo. El lanzamiento por NetLoader no pasó overrides de entrada por línea de comando.

- Izquierdo. Dos excursiones distintas publicaron 32 767, con reposo entre ambas. Los máximos angulares trazados fueron 35,4° y 44,9°, inferiores al umbral anterior de 45°.
- Derecho. La pose de 15,8° dio hasta 9 556 de 32 767. A 30,2° se registró el máximo de 32 767. El canal volvió a cero entre giros.
- Evidencia del TOML aplicado en `out/phase72/t16c/physical-25-30-config/` y trazas de la consola en `out/phase72/t16c/physical-25-30-evidence/`. Quedan abiertos el segundo disparo con carga dentro de la misma canción usando el ajuste nuevo, la regresión del replay y una comparación de frametimes con los Joy-Con físicos y las trazas apagadas.

## Partida física con 25° y 30°

El jugador confirmó que el Whammy respondió bien en Slow Ride, mientras que Star Power siguió costando varios intentos. El carrier derecho alcanzó 25 142 de 32 767 a 25,3°. En el izquierdo, los únicos dos valores altos registrados en la traza de 200 ms coincidieron con inclinaciones aparentes de 157,2° y 155,4°, rodeadas de muestras con aceleración fuera de rango. A las 22:18:39.242 y 22:18:39.454 hubo muestras válidas unos 32° y 41° sobre el reposo, pero la recuperación exigía volver a neutral y mantuvo RY en −13 057. La traza no prueba dos activaciones en el juego.

La toma diagnóstica fue a 1280×720 con frecuencias stock 1020,0 / 460,8 / 1331,2 MHz. Se exportaron 6 523 swaps sin desbordamiento. En el tramo de 35 s entre las capturas de juego de las 22:18:23 y 22:18:58 se midieron aproximadamente 26,9 FPS de cuadros nuevos, con p95 de 66,65 ms y p99 de 66,82 ms. El log registra compilación de shaders y pipelines en esta sesión. La toma manual con trazas y otro recorrido por la canción queda fuera de la comparación controlada con `a2d52a3`. Evidencia en `out/phase72/t16c/physical-rearm-25-30-evidence/`.

## Orientación fusionada para Star Power

La prueba física corta del izquierdo registró 1 727 entradas de `HidSixAxisSensorState.direction`. La fusión estaba habilitada en el handle izquierdo. La tercera columna negada coincidió con la gravedad medida en reposo, con una diferencia angular mediana de 0,19° en X y un p99 de 2,33° para muestras de poca aceleración y giro. Durante el levantamiento de las 22:26:40, la aceleración cruda cayó a 0,51 G y subió hasta 1,48 G. La orientación superó el umbral de 25° en seis lecturas en las que el acelerómetro estaba fuera de rango. Evidencia en `out/phase72/t16c/physical-fusion-probe-evidence/`.

Star Power usa esa orientación en el plano X invertido. La aceleración cruda y el giro siguen comprobando la quietud al calibrar y en la recuperación tras perder orientación. El proveedor sintético construye la matriz y recorre el mismo procesamiento. Los umbrales físicos siguen en 25°/30° desde el TOML. El caso host reproduce una falsa inclinación aparente de 155°, un gesto hacia abajo, tres lecturas altas durante un levantamiento rápido, retorno a neutral, rearme y caducidad.

El commit `17d0faa` pasó la aplicación de la serie SDK y las 364 pruebas host. El NRO enlazó completo y pasó `tools/check_nro.py`. Artefacto privado `out/phase72/build/joycon-motion-fused/gh3-joycon-motion-fused.nro`, SHA-256 `c8f4e5867bae0dcdfe8b1e75c2087b5354b27394a0f001af808c206d70ab5d44`.

Para validar el ajuste físico, sostener ambos Joy-Con en el agarre habitual durante el arranque y volver a esa postura entre gestos. En la toma diagnóstica, el agarre posterior al arranque llegó a desplazarse más de 15° respecto al reposo inicial, suficiente para impedir el rearme. La toma del menú valida la convención de la matriz. Quedan pendientes dos activaciones con el medidor cargado en la misma canción en el NRO corregido, la regresión del replay y la paridad de rendimiento con trazas apagadas.

## Partida física con orientación fusionada

Se jugó Slow Ride en Fácil con el NRO de `17d0faa`. La captura `during-2.jpg` muestra «Star Power Ready», `during-3.jpg` conserva la carga inmediatamente antes del primer levantamiento y `during-4.jpg` muestra el medidor descargado. En el registro, ese levantamiento alcanzó 42,0° de orientación fusionada a las 23:37:30.360, mientras el acelerómetro crudo indicaba 100,4° en el plano X y 5,37 G² de proyección. El carrier salió a 32 767 y volvió a −13 057. El segundo levantamiento, a las 23:39:21.361, mantuvo 32 767 durante al menos 1,26 s entre muestras trazadas y la captura `during-8.jpg` muestra el efecto azul de Star Power. El log no registra flancos de Minus. Después, cerca del final, aparece una tercera excursión del carrier, sin confirmación de una tercera activación cargada.

El Whammy derecho registró salida intermedia de 4 090–13 627 y saturación a 32 767 en otras excursiones, con regreso a cero entre giros. La sesión exportó 8 114 swaps sin desbordamiento y confirmó 1280×720 portátil con 28 muestras a 1020,0 / 460,8 / 1331,2 MHz. El tramo de 52 s de gameplay entre las 23:38:28 y 23:39:20, con la consola de depuración cerrada, dio 27,942 FPS de cuadros nuevos y p95/p99 de 66,600/66,807 ms. Hubo aperturas de la consola de depuración fuera de ese tramo. La toma fue manual, con trazas y en otra canción que el replay de `a2d52a3`; la regresión y la paridad controlada siguen abiertas. Evidencia en `out/phase72/t16c/physical-fused-gameplay/` y `out/phase72/t16c/physical-fused-gameplay-evidence/`.

**PHYSICAL GAMEPLAY PASS.** El jugador confirmó las dos activaciones de Star Power al levantar el Joy-Con izquierdo en la misma canción, que el gesto se sintió bien y que no observó micropantallazos negros. La segunda pulsación de la combinación de botones fue accidental. El registro separa el gesto de inclinación del atajo de exportación. El giro derecho a 30° de carrera máxima, probado también en la partida física anterior, conservó la respuesta proporcional.

## Comparación final con movimiento apagado

**REGRESSION PASS.** El T16C como jugador 1 completó el mismo replay de *Hit Me With Your Best Shot* en Fácil, Backyard Bash, con movimiento y perfil guitarra apagados. Ambos NRO usaron el mismo TOML, la misma caché de pruebas y el mismo calentamiento de 15 s. El perfilador confirmó 1280×720 portátil, límite de 30 FPS y 1020,0 / 460,8 / 1331,2 MHz en ambas partidas.

| Build | Notas | FPS nuevos | p95 / p99 | Intervalos ≥100 ms |
| --- | ---: | ---: | ---: | ---: |
| `17d0faa` | 95 % | 29,948 | 33,489 / 33,617 ms | 0 |
| `a2d52a3` | 94 % | 29,930 | 33,487 / 33,628 ms | 0 |

Los dos tramos completos de 167,121 s mantuvieron el audio sin underruns y el envío del T16C sin demoras superiores a 20 ms. La mediana de envío de trastes fue 5,02 ms en el NRO corregido y 7,15 ms en la línea base. La comparación verifica la paridad de cadencia con movimiento apagado. Para cuantificar el costo de los sensores físicos con movimiento activo queda pendiente una comparación en la misma canción y escenario, con las trazas apagadas. Evidencia en `out/phase72/t16c/motion-off-fused-retry/` y `out/phase72/t16c/baseline-after-fused/`.

## Confirmación sintética en el NRO final

**SYNTHETIC GAMEPLAY PASS.** Se repitió el guion del T16C con movimiento sintético en el NRO de `17d0faa`. La primera inclinación positiva ocurrió con el medidor por debajo de la carga necesaria. Después de regresar a neutral y cargar el medidor, la captura 034 mostró «Star Power Ready» y la 035 mostró la activación por inclinación positiva. Las capturas 036 y 037 confirmaron por separado carga disponible y activación por Minus. La prueba complementa el rechazo de la inclinación negativa y la validación de Whammy de los ensayos sintéticos previos. El rearme con dos activaciones cargadas quedó verificado en la partida física.

Entre los segundos 3,847 y 100 de la misma canción y escenario, el modo sintético produjo 29,963 FPS de cuadros nuevos, p95 de 33,481 ms y p99 de 33,614 ms. La línea base en ese recorte dio 29,921 FPS, 33,487 ms y 33,628 ms. Ninguno tuvo intervalos de 100 ms o más. Evidencia en `out/phase72/t16c/synthetic-fused-replay/`.

Tras la última toma se cotejaron por FTP el `gh3.toml` instalado y la configuración stock de sys-clk. Ambos SHA-256 coincidieron con los respaldos.

## Comparación física a frecuencias stock

Se comparó `a2d52a3` con movimiento apagado y `17d0faa` con los sensores de ambos Joy-Con activos. En ambos se usó el perfil guitarra, con las mismas opciones y trazas de entrada apagadas. El jugador repitió *Hit Me With Your Best Shot* en Carrera, Fácil, Backyard Bash, sin activar Star Power durante la medición. La línea base se reintentó tras una derrota al 36 %. Se compararon los segundos 15 a 75 desde la misma señal musical, dentro del juego en ambas tomas y antes de las pantallas de derrota y las exportaciones. El perfilador confirmó 1280×720 portátil y 1020,0 / 460,8 / 1331,2 MHz en las 50 muestras de ambas tomas.

| Build | FPS nuevos | p95 / p99 | Intervalo máximo | Intervalos ≥100 ms |
| --- | ---: | ---: | ---: | ---: |
| `a2d52a3`, movimiento apagado | 22,817 | 66,857 / 66,995 ms | 67,796 ms | 0 |
| `17d0faa`, Joy-Con activos | 23,817 | 66,833 / 67,040 ms | 91,409 ms | 0 |

El jugador percibió bajones en ambos NRO y confirmó que no vio micropantallazos negros en el corregido. La prueba confirma cadencia comparable en ese tramo con los sensores físicos activos. El tiempo de cuadro máximo fue más alto en el candidato y el objetivo de 30 FPS sostenidos quedó por encima de las dos tomas manuales. El replay automatizado anterior usa su propio perfil de rendimiento y sirve como comparación con movimiento apagado. Evidencia en `out/phase72/t16c/physical-perf-baseline-evidence/` y `out/phase72/t16c/physical-perf-enabled-evidence/`. Las señales PCM para alinear el juego se conservan junto a los respectivos lanzamientos.

## Diagnóstico de la brecha 22–24 FPS físicos vs ~30 FPS automatizados

**Conclusión [CONFIRMADO — problema preexistente de configuración, sin regresión por controles de movimiento]:** Las condiciones de lanzamiento entre las pruebas automatizadas (~29,95 FPS) y las partidas físicas (22,8–23,8 FPS) **no fueron equivalentes**. Las corridas automatizadas (`config_mode = "perf-flags-noprof"`) inyectaron por línea de comandos 6 flags de rendimiento que **no están activos ni en `switch/gh3.toml` (`original-gh3.toml` de `a2d52a3`) ni en los valores por defecto en C++**. Al omitirse en los lanzamientos físicos (`physical-perf-baseline/launch.json` y `physical-perf-enabled/launch.json`), ambos builds (`a2d52a3` con movimiento apagado y `17d0faa` con Joy-Con activos) cayeron en el mismo cuello de botella GPU/cadencia preexistente.

### Auditoría de equivalencia de condiciones

| Condición | Automatizadas (`baseline-after-fused`, `motion-off-fused-retry`, `synthetic-fused-replay`) | Físicas (`physical-perf-baseline` `a2d52a3`, `physical-perf-enabled` `17d0faa`) | ¿Equivalente? |
| --- | --- | --- | --- |
| Escenario / canción / resolución | *Hit Me With Your Best Shot*, Easy, Backyard Bash, 1280×720 portátil | *Hit Me With Your Best Shot*, Career, Easy, Backyard Bash, 1280×720 portátil | Sí |
| Frecuencias efectivas (`rex_perfil.log`) | `1020,0 / 460,8 / 1331,2 MHz`, `gh3_frame_vblanks_handheld=2` | `1020,0 / 460,8 / 1331,2 MHz` (50 muestras), `gh3_frame_vblanks_handheld=2` | Sí |
| Trazas de movimiento | Apagadas (`baseline`/`motion-off`) o `input_guitar_alt_trace=true` (`synthetic-fused-replay`, 29,963 FPS) | Apagadas (`input_guitar_motion_physical_trace=false`, `input_guitar_alt_trace=false`) | Sí (no causan el bajón) |
| Captura y telemetría | `swaps.bin` + `audio_probe` UDP + `pixelPeek=0` en canción | `swaps.bin` + `audio_probe` UDP (capturas fuera de la ventana 15–75 s) | Sí |
| Cálculo de FPS | `swaps.bin`: `Status::kFresh` / duración (en 15–75 s exactos: `29,917` y `29,950` FPS) | `swaps.bin`: `Status::kFresh` / duración en 15–75 s (`22,817` y `23,817` FPS) | Sí (nota: `rex_perfil.log` cuenta *todos* los `Swap()` incluidos `no_resolve`, por eso marca ~28–29,5 FPS pese a 15–21 % de cuadros repetidos) |
| `--gpu_specialize_texture_signs` | `true` → caché **`011F`** (`native-...-011F.cache`) | Omitido (default C++ **`false`**) → caché **`011B`** (`native-...-011B.cache`) | **No (causa principal GPU)** |
| `--gh3_recovery_vblank_step` | `2` (`recovery: vblank_step=2`) | Omitido (default C++ **`0`**) (`recovery: vblank_step=0`) | **No (causa principal `no_resolve`)** |
| `--gh3_recovery_worker_wait` / `--gh3_recovery_wake_one` | `true` / `true` | Omitidos (defaults C++ **`false`** / **`false`**) | **No** |
| `--gh3_mixer_pcm_credits` / `--gh3_native_pipeline_prewarm_incremental` | `true` / `false` (142/142 pipelines al inicio) | Omitidos (defaults C++ **`false`** / **`true`**) | **No** |
| `--log_flush_level` | `warn` (`--log_flush_interval=8`) | Omitido (`--log_flush_interval=8`) | No (menor) |

### Evidencia cuantitativa (misma ventana 15–75 s de *Hit Me With Your Best Shot*, Backyard Bash)

| Corrida | Build / Movimiento | Flags perf (`011F` + `recovery`) | `fresh_fps` (15–75 s) | `no_resolve` (%) | p50 / p95 / p99 (ms) | `fence_wait` mediano | `slow frames` (`wait_gpu` mediano) |
| --- | --- | --- | ---: | ---: | --- | ---: | --- |
| `baseline-after-fused` | `a2d52a3` / apagado | Sí | **29,917** | 0,28 % (5/1800) | 33,33 / 33,49 / 33,61 | **1,7 ms/s** | 2 (`0,0 ms`) |
| `motion-off-fused-retry` | `17d0faa` / apagado | Sí | **29,950** | 0,17 % (3/1800) | 33,33 / 33,49 / 33,63 | **1,7 ms/s** | 2 (`0,0 ms`) |
| `physical-perf-baseline` | `a2d52a3` / apagado | **No** | **22,817** | **12,5–21,2 %** | ~33,4 / **66,86 / 67,00** | **114–221 ms/s** | **275** (`35,8 ms`) |
| `physical-perf-enabled` | `17d0faa` / Joy-Con L+R | **No** | **23,817** | **15,4–20,6 %** | ~33,4 / **66,83 / 67,04** | **105–222 ms/s** | **105** (`31,8 ms`) |

- **Mecanismo confirmado:** Sin `--gpu_specialize_texture_signs=true` (caché `011B`), la GPU supera el presupuesto de 33,3 ms en Backyard Bash (`libnx` `fence_wait` sube 70×–130×, de `1,7 ms/s` a `105–222 ms/s`; `wait_gpu` mediano de `31,8–35,8 ms` en los cuadros lentos), reproduciendo el mismo A/B documentado previamente en `docs/sessions/2026-12-12-switch-perf-pass.md` (§3). Combinado con `gh3_recovery_vblank_step=0`, `worker_wait=false` y `wake_one=false`, esto dispara los swaps `no_resolve` / `stale_fb_held` del `0,2 %` al `15–21 %`, doblando el intervalo a `66,8 ms` y bajando `fresh_fps` a `22,8–23,8 FPS` en ambos NRO.
- **Descarte de regresión por controles de movimiento:**
  1. El baseline limpio `a2d52a3` (sin código de Fase 7.2 y con movimiento apagado) ya cae a `22,817 FPS` bajo los mismos flags físicos.
  2. Bajo los mismos flags físicos, `17d0faa` con ambos Joy-Con activos obtiene `23,817 FPS` (+1,00 FPS sobre `a2d52a3`), con consumo de CPU idéntico en `Main XThread` (`31,2 %` vs `31,4 %`) y `GPU ring native` (`20,25 %` vs `19,85 %`), y el hilo auxiliar de sensores (`GuitarMotionWorker`, hilo extra sin nombre `prio=0x3B`) consume apenas **`0,1 %` de CPU**.
  3. Con los 6 flags de rendimiento presentes (`perf-flags-noprof`), `17d0faa` iguala o supera a `a2d52a3` tanto apagado (`29,948` vs `29,930 FPS`) como con movimiento sintético dual + perfil guitarra (`29,963` vs `29,921 FPS`).
  4. `git diff --stat a2d52a3..17d0faa` confirma cero cambios en el renderer, D1–D6, audio o CMake.
- **Implicación preexistente fuera de esta fase:** `switch/gh3.toml` y el TOML antiguo de la consola omiten las seis claves de `2026-12-12-switch-perf-pass.md`. Con esos archivos y sin overrides, el arranque usa la caché `011B` y `recovery=false/0`. Una comparación física con el perfil validado requiere las seis claves que usa `perf-flags-noprof`.

## Revisión previa a integración

La plantilla del instalador contiene las seis claves desde `6549270`. El manifiesto de `2026.12.20.1` referencia esa plantilla por SHA-256 y el paquete de instalación completa distribuye los valores de la columna derecha.

| Clave | Default C++ | `switch/gh3.toml` | `release/gh3.toml` |
| --- | --- | --- | --- |
| `gpu_specialize_texture_signs` | `false` | Ausente | `true` |
| `gh3_native_pipeline_prewarm_incremental` | `true` | Ausente | `false` |
| `gh3_recovery_worker_wait` | `false` | Ausente | `true` |
| `gh3_recovery_wake_one` | `false` | Ausente | `true` |
| `gh3_recovery_vblank_step` | `0` | Ausente | `2` |
| `gh3_mixer_pcm_credits` | `false` | Ausente | `true` |

Ambos TOML fijan `gh3_frame_vblanks_handheld = 2` y `gh3_native_scene_scale = 1.0`. Sus defaults C++ son `1` y `1.0`, respectivamente.

El actualizador directo por carpeta usa `mergeUpdateConfig` para agregar claves ausentes desde la plantilla verificada. El ZIP de actualización omite `gh3.toml`, por lo que una actualización manual conserva también las ausencias de un TOML antiguo. Pasaron las 58 pruebas del instalador. Además se comprobó con el TOML antiguo de esta consola que la fusión incorpora las seis claves, respeta las seis preferencias contrarias si están explícitas y devuelve el mismo archivo al volver a actualizar.

### Propuesta para instalaciones y actualizaciones

Alinear `switch/gh3.toml` con el bloque ya publicado en `release/gh3.toml`. Para cubrir también el ZIP y el reemplazo manual del NRO, aplicar los mismos valores como defaults efectivos de GH3 únicamente en Switch. El inicio de la aplicación ya distingue el origen de cada CVar con `GetFlagSource`. Una aplicación de defaults después de cargar TOML y antes de inicializar la presentación debe limitarse a valores de origen `kDefault`, conservar la precedencia de TOML, ambiente y CLI, y mantener los defaults efectivos de cara al serializador. Puede alojarse en el arranque de `Gh3App` con un guard de Switch. El arranque debe dejar el TOML en disco intacto. Para garantizar 30 FPS con un TOML ausente, la misma regla debe contemplar `gh3_frame_vblanks_handheld = 2`. Con ambas plantillas vigentes, esa clave ya viene explícita.

El instalador puede conservar el esquema actual y su fusión de ausencias. La propuesta queda para revisión separada de Fase 7.2 con pruebas de un TOML antiguo sin las seis claves, uno con valores explícitos opuestos y un arranque en otra plataforma.

### Partida física con arranque normal y las seis claves

El NRO de `17d0faa` se abrió pulsando A en hbmenu en Application Mode, con el TOML del instalador como plantilla en una copia privada. Las seis claves, el opt-in de ambos Joy-Con y la telemetría salieron del TOML. La prueba usó caché caliente y trazas de entrada apagadas. El log registró la caché `011F`, precalentamiento de 142/142 pipelines, `wake_one=true`, `worker_wait=true`, `vblank_step=2` y salida portátil a 1280×720/30 FPS. Durante el juego las frecuencias fueron 1020,0 / 460,8 / 1331,2 MHz.

En *Hit Me With Your Best Shot*, Carrera, Fácil, Backyard Bash, la señal musical permitió comparar los mismos segundos 15–75 que las corridas anteriores.

| Build y entrada | FPS nuevos | p95 / p99 | Swaps sin cuadro nuevo | Intervalos ≥100 ms |
| --- | ---: | ---: | ---: | ---: |
| `a2d52a3`, T16C, seis claves | 29,917 | 33,483 / 33,605 ms | 5 de 1 800 | 0 |
| `17d0faa`, movimiento apagado, seis claves | 29,950 | 33,485 / 33,625 ms | 3 de 1 800 | 0 |
| `17d0faa`, Joy-Con físicos activos, seis claves desde TOML | 29,950 | 33,464 / 33,572 ms | 3 de 1 800 | 0 |

El tramo completo de notas, de 3,847 a 170,968 s, dio 29,924 FPS nuevos, p95/p99 de 33,486/33,608 ms y un intervalo máximo de 67,076 ms. Hubo cero underruns y cero cuadros PCM faltantes en 7 833 paquetes. La diferencia entre las capturas PCM de la línea base y la toma física se mantuvo en −3,125 ms en siete puntos de 15 a 150 s. El jugador confirmó fluidez, cero destellos negros o problemas de imagen y audio continuo y sincronizado.

La prueba verifica el rendimiento esperado con el NRO iniciado normalmente y el TOML configurado, usando una caché previamente calentada. La carpeta temporal recibió una copia de la caché de pruebas y usó el directorio de datos de otra instalación privada durante la toma. Luego se devolvió ese directorio, se retiró el favorito temporal y se cotejaron por SHA-256 el TOML estable instalado y sys-clk stock. Evidencia en `out/phase72/t16c/physical-normal-6opts/` y `out/phase72/t16c/physical-normal-6opts-evidence/`, incluidas las métricas de ambos recortes.

## Cierre aprobado de Fase 7.2 — 2026.12.21.1

`69d4437` registra los seis valores aprobados como defaults de las CVar en Switch. La lectura de TOML, ambiente y CLI usa la precedencia existente. Las CVar compartidas conservan sus defaults anteriores en los demás destinos. Las dos plantillas vigentes son idénticas y contienen 25° y 30° de sensibilidad física con el movimiento opt-in. El NACP conserva `Guillerme Manhaes (original) / erigold (GH3-NS)` de `ad90152`.

- **BUILD PASS.** NRO privado `0.5.0-69d4437`, 65 734 710 bytes, SHA-256 `cdc70107d79b70643365ddf0d8527a2b7cbca4c5e99371ada88fcbad76d976d7`. Enlace completo GCC ARM64 15.2.0 con los objetos guest de `a2d52a3` y las unidades recompiladas de entrada y defaults. NRO0/ASET y serie SDK verificados.
- **HOST TEST PASS.** 366 pruebas del port, 58 Node y 8 Python del instalador. El ZIP limpio se generó con la ISO de prueba y se verificaron sus 663 entradas y CRC. El ZIP de actualización y el reemplazo manual instalaron el NRO verificado y conservaron el TOML antiguo byte por byte y la partida de prueba. La actualización por carpeta con el API real de Chrome sobre OPFS verificó fusión de claves ausentes, preservación de las seis preferencias explícitas e idempotencia. Se verificó el binario anterior tanto al descargarlo por la ruta de rollback como al restaurarlo en las copias de actualización.
- **HARDWARE / REGRESSION PASS.** El NRO final se abrió con A desde hbmenu, sin argumentos, con un TOML que omite las seis claves y con movimiento apagado. Leyó la caché `011F`, precalentó 142/142 pipelines y registró `wake_one=true worker_wait=true vblank_step=2`. La misma canción, escenario y frecuencias de la comparación aprobada dieron 29,933 FPS de cuadros nuevos entre 15 y 75 s. El tramo completo de notas completó la canción («You Rock!») a 29,895 FPS, p95/p99 de 33,493/33,643 ms, cero intervalos de al menos 100 ms, cero underruns y cero cuadros PCM faltantes. La prueba complementa la partida con Joy-Con activos de la sección anterior con los mismos valores efectivos de rendimiento.
- **Preferencias explícitas.** Con las seis opciones contrarias en el TOML, el arranque normal del NRO final usó caché `011B`, precalentamiento incremental y `wake_one=false worker_wait=false vblank_step=0`. El TOML conservó su hash durante cada arranque. La prueba de actualización de carpeta conservó también el umbral explícito de Star Power de 28° del archivo de prueba.

### Caché fría a frecuencias stock

Tres arranques normales partieron de 0 KiB de caché de shaders. `a2d52a3` recibió las seis claves del TOML. El NRO final las obtuvo de sus defaults y también usó `011F`. Menús e introducción conservaron las pausas de compilación del escenario. La mayor pausa previa al juego con 64 shaders y 51 pipelines fue 17,48 s en la línea base y 17,07/17,05 s en el candidato.

| Corrida | FPS nuevos, 3,847–35 s | Intervalo máximo | Intervalos ≥100 ms |
| --- | ---: | ---: | ---: |
| `a2d52a3` fría | 29,211 | 416,788 ms | 2 |
| `69d4437` fría | 28,665 | 500,248 ms | 3 |
| `69d4437` fría, repetición | 29,114 | 500,244 ms | 2 |

La repetición volvió a 30,000 FPS entre 15 y 35 s, igual que la línea base. Los intervalos largos en ambos NRO coincidieron con compilación de shaders y pipelines. En la repetición hubo un underrun antes de comenzar la canción, durante la carga, y cero cuadros PCM faltantes en el tramo jugado. El primer arranque frío puede presentar esos tirones. La verificación de lanzamiento normal de la partida completa corresponde a caché caliente.

Evidencia privada en `out/phase72/t16c/release-2026.12.21.1/`. Tras la prueba se restituyeron los datos prestados y el NRO/TOML de la carpeta privada de ensayo. Se cotejaron de nuevo los hashes de la configuración estable y de sys-clk stock. **GO** para código y sitio estático con el NRO en distribución privada. El rollback conserva `a2d52a3`, su NRO verificado y el árbol del instalador `v2026.12.20.1`.
