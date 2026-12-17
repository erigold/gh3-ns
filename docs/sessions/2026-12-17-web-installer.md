# GH3 Switch · Validación física del instalador web

17 de diciembre de 2026. El instalador web generó la instalación experimental de la Fase 6 con el NRO local de 65.599.542 bytes. Su SHA-256 coincide con B54 y con la lectura de la microSD en la Switch.

    3c562b4a471c0d83c4c97c0c62307abe9cc29cebd2f902ed48ed680c46732efd

- **CONFIRMADO · HARDWARE PASS.** Switch OLED en portátil a 1280 × 720, hbmenu en Application Mode. El log registró el montaje del directorio game de la instalación experimental. Antes de iniciar, el inventario de la microSD coincidió en ruta y tamaño con el paquete local, con 663 archivos y 3.663.611.365 bytes.
- **CONFIRMADO · GAMEPLAY PASS.** *Hit Me With Your Best Shot* se completó con 43.992 puntos y *Pulso Fase 6*, convertido desde el portal, con 18.150 puntos. Las dos puntuaciones persistieron tras reiniciar.
- **CONFIRMADO · PERF PASS comparativo.** La canción original registró 29,506 FPS de cuadros nuevos frente a 29,530 de B54 en la misma ventana de 167,121 s. El p99 fue 66,533 ms frente a 66,496 ms. Hubo cero muestras PCM perdidas y cero huecos de secuencia en los dos ensayos de Fase 6. [Registro de B54](https://github.com/erigold/gh3-ns/blob/443b3dc/docs/sessions/2026-12-14-portable-game-builder.md)
- **CONFIRMADO.** Se restauró sys-clk y se verificaron los relojes efectivos de 1020/460,8/1331,2 MHz después del reinicio. Se cotejaron las 5.678 entradas de la instalación de referencia y los SHA-256 de su NRO, TOML y XEX.
- **CONFIRMADO · Fase 6.1.** El paquete generado por Chrome desde la ISO original se instaló por red en una carpeta nueva de la microSD y arrancó antes y después de aplicar el ZIP de actualización. Después de actualizar, la Switch verificó 676 archivos por SHA-256 y el juego mostró ambas puntuaciones guardadas. El cotejo de la referencia volvió a confirmar sus 5.678 entradas y sus tres SHA-256 de control. Se reutilizó el NRO congelado y la medición de rendimiento de Fase 6.
- **PENDIENTE.** El recorrido con escritura directa del navegador a una microSD en el lector. **NO-GO** para publicar el candidato por los fallos de preservación de preferencias y recuperación de una descarga corrupta del actualizador. [Validación del candidato](https://github.com/erigold/gh3-ns-installer/blob/main/docs/VALIDATION-RC.md)
