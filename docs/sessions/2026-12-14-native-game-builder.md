# Fase 5.3 · Game Builder nativo e distribuição

O Game Builder usa o mesmo projeto CMake guest e o mesmo Runtime SDK da
[Fase 5.2](2026-12-13-game-builder.md). Em macOS arm64, `--native-toolchain`
executa ReXGlue, devkitA64, CMake, Ninja, `nacptool` e `elf2nro` no host.
O SDK continua sendo um pré-requisito local. O builder recompila o guest
em um diretório novo a cada corrida. `-ffile-prefix-map` fixa os caminhos
do SDK, do guest, do diretório de build e do prefixo devkitPro.

## Toolchain

- GCC 15.2.0 com o patch devkitA64 15.2.0-7 e GNU binutils 2.45.1 com o
  patch 2.45.1-2. As duas versões e os patches correspondem ao
  [devkitA64 r29.1](https://github.com/devkitPro/buildscripts/tree/6af2efa45ab83f39416bc24d5c889c75a3ad6c03).
- libnx 4.12.0-1, switch-tools 1.13.1-1 e ReXGlue v0.10.0
  `f5337cd` com a série de patches do projeto.
- Portlibs ELF AArch64 extraídas da imagem oficial
  `devkitpro/devkita64:20260219`. O manifesto linux/amd64 é
  `sha256:82575ea78651b530b2e232bb3799cfd1fe331514e053d5f724bb4b28191fb79d`.
  A camada com as bibliotecas e os metadados é
  `sha256:da5be4661c9ac4e389f9e5f939e58bff7d32bc60569fa7c14e849d5246881691`.
  A obtenção por HTTPS e a extração local são independentes do daemon Docker.

| Portlib | Pacote | SHA-256 do arquivo estático |
| --- | --- | --- |
| `libexpat.a` | `switch-libexpat 2.2.5-3` | `935be427b0e5ccbac77a9b08770c38a0efdfe3d88c7fd6b2d0027bf321d1094e` |
| `libz.a` | `switch-zlib 1.3.1-1` | `b923529e2b74133d6dbb519b1a4b2a3565944c7a8b59ef44167066a5f54bf3e0` |
| `libzstd.a` | `switch-libzstd 1.5.7-1` | `040cf457c652b676522028a857f9e3994311e8887467549ee64e215d36b5e785` |

O prefixo deve expor `devkitA64/`, `libnx/`, `tools/bin/` e
`portlibs/switch/lib/`. Para obter os componentes oficialmente, use
[devkitPro pacman](https://github.com/devkitPro/pacman/releases) com pacotes
da versão do SDK. Se o canal apresentar apenas outra versão, a alternativa
observada é compilar as ferramentas de host do tag fixado acima, aplicar os
patches e usar o sysroot AArch64 e as bibliotecas target correspondentes
do canal oficial. Na compilação de host com Xcode atual, usamos
`--with-system-zlib`. O configure do GCC detectou o suporte LTO depois de
receber `--with-as` e `--with-ld` apontando para o binutils AArch64 já
compilado. As ferramentas `nm`, `ar` e `ranlib` do host continuaram sendo
as do macOS durante esse configure.

| Fonte da toolchain | SHA-256 observado |
| --- | --- |
| `gcc-15.2.0.tar.xz` | `438fd996826b0c82485a29da03a72d71d6e3541a83ec702df4271f6fe025d24e` |
| `gcc-15.2.0-7.patch` | `0f1afc8c133faf2621fe68d30cae6b39dd915e6d60b5b6d174fe06d225c946f4` |
| `binutils-2.45.1.tar.xz` | `5fe101e6fe9d18fdec95962d81ed670fdee5f37e3f48f0bef87bddf862513aa5` |
| `binutils-2.45.1-2.patch` | `eeb8d74bd74393f6e3a86ebef732fee2bb8f4d19b89aad6b7d3fd23439d2344a` |

**DESCARTADO** · Arm GNU Toolchain 15.2.Rel1 para macOS. O executável
arm64 se identificou como GCC 15.2.1 e rejeitou `-mtp=soft`, necessário
para TLS no Switch. O devkitA64 GCC 16.1.0 instalado é uma variante
experimental. O builder exige a opção explícita `--experimental-gcc`
para uma versão diferente, verifica a ausência de objetos LTO no SDK
e testa um link C++ com TLS e LTO na toolchain selecionada.

## CONFIRMADO · BUILD PASS a partir do XEX original

Apple Silicon, macOS 27.2.1, devkitA64 GCC 15.2.0, GNU ld 2.45.1 e seis
jobs. O CLI leu o mesmo tarball do Runtime SDK usado na Fase 5.2 e fez
codegen, compilação, link e empacotamento em um diretório novo. ReXGlue
produziu 143 arquivos C++. O build preparou 10 unidades com os hooks de
espera do Switch. O NRO passou em `check_nro.py`. O diretório local do
projeto e o caminho da conta macOS estavam ausentes dos bytes do NRO.

| Medida | Docker | macOS arm64 |
| --- | ---: | ---: |
| Codegen e pós-processamento | 22,696 s | 22,361 s |
| Configuração e compilação guest | 111,783 s | 76,677 s |
| Link e empacotamento | 238,246 s | 165,107 s |
| Total | 374,037 s | 266,936 s |
| Pico de memória observado | 3.014,72 MiB | 4.269,59 MiB |
| Espaço lógico temporário observado | 1.086,37 MiB | 1.185,72 MiB |
| NRO | 64.829.494 bytes | 65.599.542 bytes |

O total caiu 107,101 s (28,6%) nesta corrida. O pico Docker usa o cgroup.
O pico nativo soma o RSS amostrado da árvore de processos a cada 0,5 s,
inclui possíveis páginas compartilhadas em mais de um processo e pode
perder picos entre amostras. O espaço temporário Docker é o tamanho ao
fim do link. O modo nativo também amostra os arquivos temporários do GCC
durante o build.

- NRO SHA-256 `ee96327b15e9177016dcb1442d91edc37109cdbed9855f1f589f2f21f5c10cfc`.
- ELF SHA-256 `3bd87a322687e8bda157392830f9d2bc5d137e205074b0149f0eba45572195c9`.
- ELF sem símbolos SHA-256 `2edd4318765e73d9b195dfb8e130391c0c3ba8d39622fe48dcbe9b88fc02dd2c`.
- NACP SHA-256 `7a4d9a5049a4b3b6b212ea2ca88125f26d2b0f1260cf0b25ae4adeb50272851b`.

O ícone, o NACP e os tamanhos de `.text`, `.data` e `.bss` coincidem com
Docker. `.rodata` cresceu 770.048 bytes. As diferenças binárias tornam
necessária a prova do NRO nativo em hardware.

Uma segunda corrida limpa em um caminho com espaços produziu os mesmos
SHA-256 do NRO, dos dois ELFs e do NACP em 240,067 s. Ela mediu
22,128 s de codegen, 44,900 s de
compilação guest, 171,831 s de link e empacotamento, 4.035,08 MiB de RSS
e 1.190,12 MiB temporários. GNU Make, chamado pelo LTO, emitiu avisos sobre
nomes de alvos com espaços. O link e o empacotamento terminaram com êxito.

**CONFIRMADO · HOST TEST PASS** · 362 testes passaram num checkout de
verificação sem `generated/`, com ReXGlue, SPIRV-Tools e Mesa preparados.
`tools/check_no_game_content.sh` aprovou os arquivos publicáveis.

## CONFIRMADO · HARDWARE PASS e GAMEPLAY PASS

O NRO com o SHA-256 acima iniciou em Application Mode e chegou ao menu
principal, à seleção de dificuldade e à lista de músicas. A captura de
tela do menu mede 1280 × 720. Os canais locais de PCM e temperatura
forneceram telemetria do mesmo processo.

`Hit Me With Your Best Shot` foi concluída em Easy no Quickplay com
57.874 pontos, cinco estrelas e 240/242 notas. A tela de estatísticas
mostrou 9/12 frases de Star Power e multiplicador médio de 4,046. Depois
de aceitar o novo recorde, fechar o software e lançar o mesmo NRO em
perfil stock, o setlist ainda mostrava os 57.874 pontos.

`American Idiot` foi concluída em Easy com 45.150 pontos, cinco estrelas,
216/221 notas, 10/11 frases de Star Power e multiplicador médio de 4,013.
Houve dois comandos de Star Power em cada partida. As duas partidas completas
usaram zero PixelPeek durante as janelas de gameplay. O receptor PCM
registrou 15.909 pacotes nas duas janelas sem perda de amostras.

O `rex_perfil.log` confirmou modo portátil e 1785/614,4/1600 MHz em
116 amostras. O pico SoC/placa foi 46,3/45,7 °C. O hash do INI de sys-clk
restaurado após recuperar o transporte FTP foi igual ao original
(`5a1942cc16bb31f56dde4284d59552e9f59dee0b808740fe56e55cfc83bcbe29`).
SHA-256 do log `b4db1b0fe83d19b3bfce8db0567cc499d702fd02e2b27308175f10dbec387d01`.

| Corrida | Quadros novos/s | p99 (ms) | Pior janela móvel de 1 s | Intervalos ≥100 ms |
| --- | ---: | ---: | ---: | ---: |
| Original, Docker Fase 5.2 | 29,968 | 33,64 | 28 | 0 |
| Original, macOS arm64 | 29,655 | 66,38 | 25 | 0 |
| Personalizada, macOS arm64 | 30,000 | 33,61 | 29 | 0 |
| Original, macOS arm64 e cache de shaders da Fase 5.2 | 29,595 | 66,44 | 24 | 0 |

A menor janela da referência foi recalculada a partir do binário de swaps
da Fase 5.2 com a mesma janela móvel. As corridas originais nativas
apresentaram 58 e 68 swaps sem resolve nos trechos medidos, comparados
com 6 na Fase 5.2. A segunda corrida também completou a música com cinco
estrelas, zero PixelPeek, os clocks efetivos verificados e restauração
automática do INI. SHA-256 do segundo `rex_perfil.log`
`dab8db8935c019c588a11e39d13019fae4f48969cc043c8dfe699a19154689c5`.

## CONFIRMADO · PERF PASS comparativo da Fase 5.3.1

A sequência ABBA em Switch real usou os NROs Docker da Fase 5.2 (A) e
macOS arm64 da Fase 5.3 (B). O modo Career fixou Backyard Bash, Axel Steel
com guitarra e roupa padrão, Easy e `Hit Me With Your Best Shot`. Cada
execução partiu de uma cópia verificada do cache de 147 arquivos, usou o
mesmo `gh3.toml` e repetiu os mesmos comandos sincronizados ao PCM.

| Corrida | Quadros novos/s | p99 (ms) | Máximo (ms) | Intervalos >50 ms | Intervalos ≥100 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| A1 | 29,512 | 66,538 | 67,014 | 81 | 0 |
| B1 | 29,446 | 66,538 | 66,956 | 92 | 0 |
| B2 | 29,643 | 66,438 | 99,691 | 59 | 0 |
| A2 | 29,524 | 66,486 | 99,726 | 79 | 0 |

As diferenças de B frente a A foram −0,066 e +0,120 quadros novos/s
nos dois pares. O p99 do binário Docker também chegou a 66,54 ms.
A imagem da medição histórica de 29,968 quadros novos/s mostra um palco
interno diferente do Backyard Bash confirmado pelo seletor de Career.

As quatro partidas terminaram com cinco estrelas. Durante gameplay houve
zero PixelPeek, zero lacunas na sequência de PCM e zero amostras PCM
perdidas. O coletor rejeitou um datagrama na sessão B2 e registrou a
sequência completa. O log de vídeo confirmou 720p, e o `rex_perfil.log`
confirmou o modo portátil e 1785/614,4/1600 MHz efetivos. A temperatura
inicial do SoC foi de 44,6 a 45,8 °C. O INI original de sys-clk foi
restaurado e conferido após cada execução. Os NROs na SD foram cotejados
com os hashes Docker `d26d88a6fcd3f86292d6a6a8ccb81f4dbacd3fb8e7198f03c118eb433901465f`
e nativo registrado acima. Os hashes do manifesto de cache, do TOML e
do replay são `0001e617ba60fac90dc60e9ba6caaf5e1a7fd4ac53c8064a96bf9a13be666319`,
`9f0a10e6101b339eff32499c2eeb213b61dfdbe94da25999a4edf074eae422e8` e
`ce1abc4235515d3191c4e55dbfd9522bcd7fc27618776a3e86575fa3bc49955e`,
respectivamente. O relatório, os logs e as capturas privadas estão em
`out/phase53-abba/`.

**PENDENTE · Dívida de desempenho.** O oráculo registrou zero swaps no
estado `reused` e 81, 92, 60 e 80 swaps sem resolve. Os intervalos
sem quadro novo deixam a imagem anterior visível por mais tempo. O tempo
de quadro ainda oscila em Backyard Bash e a redução dessas repetições
fica para a fase de otimização.

## Distribuição portátil

**CONFIRMADO** · O Runtime SDK comprimido da medição ocupa 60.280.684 bytes.
Os três pacotes oficiais de portlibs somam 2.901.307 bytes comprimidos
pelos metadados pacman. O prefixo local também precisa de GCC, binutils,
newlib/libstdc++, libnx, switch-tools, ReXGlue e seu dylib, além de Python,
CMake e Ninja. A medição do prefixo utilizado foi de 433.484.160 bytes
lógicos. Comprimi-lo com tar e gzip -6 resultou em 116.888.615 bytes. O
executável e o dylib de ReXGlue somaram 4.581.444 bytes comprimidos.
Os dois arquivos mais o SDK totalizam 181.750.743 bytes (173,33 MiB),
antes de Python, CMake e Ninja. Uma imagem OCI completa acrescenta
centenas de MB de download e serve para pesquisa de proveniência.

**HIPÓTESIS** · Um instalador em espaço de usuário pode baixar diretamente
dos canais oficiais e montar um prefixo privado. Fixar versões por host e
commit de ReXGlue, verificar assinatura de pacotes e SHA-256 de cada
arquivo baixado, validar a relocabilidade e manter a instalação fora do
diretório do jogo. O canal pacman retornou HTTP 403 no host da medição.
A disponibilidade oficial do conjunto completo de versões antigas e o
tamanho de um pacote portátil completo continuam pendentes. Uma cópia
do prefixo local fez um link C++ com LTO em outro diretório, mas
`g++ -print-prog-name=ld` ainda apontou para o linker do prefixo original.
A instalação portátil precisa passar pelo mesmo teste com o prefixo
original inacessível.

Os textos das [três portlibs](../licenses/switch-portlibs/) acompanham
o pacote SD. Antes de qualquer distribuição futura, conferir os avisos e a
fonte correspondente do runtime GPL, os componentes LGPL, as licenças
dos binários de toolchain e as condições aplicáveis ao re-hosting de
pacotes do devkitPro. O ReXGlue local tem assinatura ad hoc. Uma entrega
macOS deve ser testada com quarentena e
[Gatekeeper](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution).
Em Windows, validar os binários obtidos pelo
[instalador oficial](https://github.com/devkitPro/installer/releases) e a
experiência sob [SmartScreen](https://learn.microsoft.com/en-us/windows/security/operating-system-security/virus-and-threat-protection/microsoft-defender-smartscreen/).

**PENDENTE** · Em Linux x64, executar o builder num host real com
devkitA64 linux/amd64 fixado, ReXGlue do mesmo commit e medição consistente
de pico de memória. Em Windows x64, validar a descoberta de executáveis
MSYS2, caminhos com espaços e drives diferentes, extração em diretório
do usuário, e a medição de memória sem `resource`. O primeiro incremento
em cada host deve gerar um NRO completo de um XEX suportado e registrar
hashes, seções NRO, ABI e tempos antes da prova na mesma Switch.
