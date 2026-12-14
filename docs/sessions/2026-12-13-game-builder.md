# Fase 5.2 · Construção local a partir de um XEX original

O alvo `gh3_runtime_open` compila o runtime do port sem a árvore de codegen.
`tools/build_runtime_sdk.py` empacota seu arquivo estático, ReXGlue, NVK,
headers, configuração e scripts para link local. O SDK inclui o manifesto
SHA-256 e instruções de licença e fonte correspondente. A auditoria de 1.084
arquivos do manifesto e 22 bibliotecas encontrou apenas os três hooks guest
permitidos em `libgh3_runtime_open.a`. O SDK usado na medição é privado.

Para preparar um SDK local, use Python 3.12 ou posterior e rode a compilação
Switch do README para produzir as bibliotecas ReXGlue e NVK da mesma revisão.
Passe a pasta de saída com os arquivos estáticos de ReXGlue a
`tools/build_runtime_sdk.py --sdk-libs-dir` e o SDK do driver a `--driver-sdk`.
O script compila e audita `gh3_runtime_open` em Docker.

## CONFIRMADO · BUILD PASS

ReXGlue v0.10.0 com os patches do projeto gerou 143 arquivos C++ a partir de
um `default.xex` original suportado. Docker linux/amd64 compilou todos os
objetos guest com devkitA64 GCC 15.2.0 e seis jobs. O diretório de trabalho
era novo e nenhum arquivo de `DATA/` participou do build.

| Medida | Docker |
| --- | ---: |
| Codegen e pós-processamento | 22,696 s |
| Configuração e compilação guest | 111,783 s |
| Link e empacotamento do NRO | 238,246 s |
| Total | 374,037 s |
| Pico de memória de cgroup | 3.014,72 MiB |
| Espaço lógico do diretório de trabalho ao fim do link | 1.086,37 MiB |
| Runtime SDK comprimido | 60.280.684 bytes |
| NRO | 64.829.494 bytes |

- SDK SHA-256 `2243f8bcb518ca006af120fe3a64c72d91cfa456523aed3fe09e0763dae11f51`.
- NRO SHA-256 `d26d88a6fcd3f86292d6a6a8ccb81f4dbacd3fb8e7198f03c118eb433901465f`.

O NRO passou em `check_nro.py`. Em relação à referência da corrida, os
tamanhos de `.text`, `.rodata` e `.data` e os hashes de ícone e NACP são
iguais. O hash do executável e os hashes das três seções diferem.

## CONFIRMADO · HARDWARE PASS e GAMEPLAY PASS

O NRO acima iniciou em Application Mode em um Switch OLED. Foram
concluídas duas músicas em Easy com 100% de acertos. A automação usou zero
PixelPeek durante gameplay. A soma foi de 16.777 pacotes PCM com zero
inválidos. O SHA-256 do INI de sys-clk após cada corrida coincidiu com o
original.

| Música | Resultado |
| --- | --- |
| Hit Me With Your Best Shot, Backyard Bash | 62.440 pontos, sequência 242, dois acionamentos de Star Power |
| American Idiot, personalizada | 45.350 pontos, sequência 221 |

A corrida original entregou 29,968 quadros novos por segundo, p99 de
33,64 ms, pior janela de 1 s de 29 FPS e zero intervalos de 100 ms ou mais.
O [checkpoint PERF PASS](2026-12-12-switch-perf-pass.md) registrou 29,952
quadros novos por segundo na média de quatro músicas. A persistência de
pontuação após reiniciar e a captura de `rex_perfil.log` da Fase 5.2
permanecem PENDENTES na evidência recuperada.
