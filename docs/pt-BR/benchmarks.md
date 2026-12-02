# Wizard Duel - Benchmarks e comparação de regressão

## Métricas acompanhadas

Medidas deterministicamente a partir dos artefatos do build (sem tela):

| Métrica           | Significado                                        |
| ----------------- | -------------------------------------------------- |
| ROM usada         | marca d'água alta do código/dados emitidos abaixo de $FFFA |
| RAM usada         | variáveis do RIOT alocadas via `DS`                |
| Scanlines do quadro | constante `FRAME_SCANLINES` (262 para NTSC)       |
| Scanlines em gameplay | máximo observado nos cenários de menu e gameplay |
| Pior caso do kernel | maior custo de scanline do kernel, recalculado do listing |
| Melhor caso do kernel | menor custo de scanline do kernel              |
| Kernel slack      | `kernel_budget - kernel_worst`                     |
| Timer do VBLANK   | `VBLANK_TIMER_VALUE` (77 desde a Rodada 6)         |
| Trabalho VBLANK (menu) | `TIM64T` -> primeiro `LDA INTIM` em `STATE_MENU` |
| Trabalho VBLANK (gameplay) | pior `TIM64T -> LDA INTIM` em `STATE_PLAYING` |
| Trabalho do VBLANK | `max(vblank_menu_work, vblank_gameplay_work)`     |
| Folga do VBLANK   | `(timer - 1) * 64 - vblank_work`                   |
| Loop do overscan  | escritas de `OVERSCAN_LOOP_COUNT` `WSYNC` + pior pré-loop |

## Folga do VBLANK

A espera do VBLANK só é determinística quando o trabalho anterior termina
confortavelmente antes de o timer expirar; caso contrário `WaitVBlank` cai
para fora no fim variável do trabalho e o quadro treme (bug da Rodada 6).
`vblank_work` é medido com o timing de branch realista do emulador separadamente
para `STATE_MENU` (`vblank_menu_work`) e cenários estressados de `STATE_PLAYING`
(`vblank_gameplay_work`, registrando o cenário responsável em
`vblank_worst_scenario`: movimento 2P simultâneo, dois mísseis ativos/disparando,
empilhamento no `BuildEvents`, `PosObject` em X alto, decisão de IA 1P, gol/KO
em SCORE). `vblank_margin = (timer - 1) * 64 - vblank_work` é a folga antes de
o poll sair cedo. Uma folga negativa ou `gameplay_scanlines != 262` significa que
o comprimento do quadro depende da entrada e é uma regressão hard.

## Kernel slack

Uma scanline NTSC tem 76 ciclos de CPU. O kernel da Rodada 11 é orientado a
eventos e aplica a tabela de eventos diretamente em toda scanline: uma linha
sem evento custa 38 ciclos, uma linha de evento custa 54 ciclos e a linha do
marcador (fim) custa 46 ciclos, portanto:

```text
kernel slack = 76 - 54 = 22 ciclos
```

O custo do kernel é constante independentemente de quantas escritas uma
entrada contém ou de quais objetos dispararam (sem desvios dependentes de
dados), então o caminho de evento de 54 ciclos é o único que compete com o
orçamento.

O slack é uma **métrica de primeira classe**: é registrado em `latest.md`,
em `history.csv`, em `baseline.json` e no relatório de regressão. Trabalho de
hardware que cresce o kernel consome diretamente o slack; um caminho de
scanline que atinja 76 ciclos é uma falha hard. Reduzir o slack é uma
regressão de performance mesmo que o quadro continue renderizando.

## Estratégia de baseline

`python tools/regression.py` resolve o baseline nesta ordem (a primeira
correspondência vence):

1. `--baseline <arquivo>`: arquivo JSON explícito com as métricas.
2. **Branch base, montada localmente**: em PRs, a branch base
   (`GITHUB_BASE_REF`) ou `origin/main` é verificada em um git worktree
   temporário, montada com o próprio tooling da base e medida. Esta é a
   comparação preferida: reflete o código real da base e não pode esconder
   regressões acumuladas dentro de uma branch. `fetch-depth: 0` é exigido no
   CI para isso funcionar.
3. **Baseline commitado da branch base**: `git show
   <base>:docs/benchmarks/baseline.json` quando a base não pode ser montada
   (ex.: ela é anterior ao tooling).
4. **Baseline persistido local**: `docs/benchmarks/baseline.json`, um ponto
   de referência deliberado, criado quando ausente e atualizado apenas
   explicitamente com `python tools/benchmark.py --update-baseline`. Rodadas
   de benchmark por branch nunca o reescrevem, então comparar contra ele
   mantém as regressões acumuladas visíveis.
5. Sem baseline: a comparação é pulada, o relatório diz isso e a ferramenta
   sai com código 0.

A comparação deliberadamente **não** usa a linha mais recente de
`history.csv`, porque ela é a última execução desta própria branch e poderia
esconder regressões acumuladas em vários commits da branch.

## Regressão hard vs soft

### Regressões hard (código de saída 1)

Violar um limite de hardware sempre reprova o CI:

* ROM > 4096 bytes
* RAM > 128 bytes
* pior caso do kernel > 76 ciclos por scanline
* contagem de scanlines do quadro != 262
* build quebrado, testes falhando, ferramentas exigidas indisponíveis

### Regressões soft (avisos, código de saída 0)

Crescimento que permanece dentro dos limites de hardware é reportado, mas
não reprova o CI. Os limites estão centralizados como constantes em
`tools/regression.py` (valores iniciais conservadores):

| Métrica           | Limite de aviso                              |
| ----------------- | -------------------------------------------- |
| Crescimento de ROM | > 32 bytes OU > 5,0%                        |
| Crescimento de RAM | > 4 bytes OU > 10,0%                        |
| Pressão de RAM    | RAM usada >= 75% do limite rígido de 112 bytes |
| Pressão forte de RAM | RAM usada >= 90% do limite rígido de 112 bytes |
| Pior caso do kernel | aumento > 4 ciclos                         |
| Kernel slack      | redução > 4 ciclos                            |

O limite rígido de RAM do projeto é 112 bytes: os 128 bytes do RIOT RAM
menos 16 bytes de margem para que a capacidade restante seja visível
antes que o limite de hardware seja atingido.  Exceder 112 bytes reprova
o CI (um portão hard).  O crescimento de RAM em relação ao baseline é
rastreado como aviso soft e NÃO reprova o CI enquanto o limite rígido
não for excedido.  Cruzar 75% do limite rígido produz um aviso de pressão;
cruzar 90% produz um aviso de pressão forte. Esses valores são
intencionalmente conservadores; servem para tornar regressões
significativas visíveis, não para falhar a cada byte.
Atualize-os somente com uma razão técnica documentada.

## Lendo o relatório do CI

`regression.py` imprime uma tabela de comparação:

```text
Metric             Baseline       Current        Delta
ROM used           528 B          612 B          +84 B (+15.9%)
RAM used           3 B            5 B            +2 B
Kernel worst case  56 cycles      60 cycles      +4 cycles
Kernel slack       20 cycles      16 cycles      -4 cycles
Frame scanlines    262            262            0

Hard limits: all PASS
Warnings:
  ROM used: ROM grew by 84 B (+15.9%)
Status: PASS with 1 warning
```

* `Delta` mostra a mudança absoluta e percentual (`0` vazio = sem mudança).
* Qualquer linha `FAIL - ...` significa regressão hard e código de saída não
  zero.
* `Status: PASS` - nada a fazer. `Status: PASS with N warnings` - dentro dos
  limites de hardware, mas revise os avisos. `Status: FAIL` - limites de
  hardware violados.

No CI o mesmo relatório é anexado ao resumo do job do GitHub Actions e salvo
como artefato `build/regression-report.txt` / `build/regression-report.json`.

## Histórico persistido

`docs/benchmarks/history.csv` registra uma linha por execução de benchmark
(`latest.md` reflete a execução mais recente). Na Rodada 1 o CSV ganhou a
coluna `kernel_slack`; na Rodada 6 ganhou `vblank_work` / `vblank_margin`.
`tools/benchmark.py` migra as linhas anteriores no lugar (calculando
`slack = kernel_budget - kernel_worst` e deixando as colunas de VBLANK vazias
para linhas medidas antes de o emulador modelar timing de branch realista),
então nenhum dado histórico é perdido.

## Baseline e estado atual

O baseline persistido `docs/benchmarks/baseline.json` foi criado a partir
do estado da Rodada 1 e é deliberadamente mantido como ponto de referência
(só é reescrito com `--update-baseline`):

```text
Baseline da Rodada 1:
ROM usada:          528 bytes
RAM usada:          3 bytes
Scanlines do quadro: 262
Pior caso do kernel: 56 / 76 ciclos
Kernel slack:       20 ciclos
Melhor caso do kernel: 44 ciclos

Rodada 2 atual (medida, após a correção de timing do ENABL):
ROM usada:          528 bytes   (tabelas removidas; o padding de página absorve)
RAM usada:          7 bytes
Scanlines do quadro: 262
Pior caso do kernel: 62 / 76 ciclos
Kernel slack:       14 ciclos
Melhor caso do kernel: 62 ciclos   (kernel sem ramificações: melhor == pior)

Rodada 3 atual (kernel orientado a eventos + mísseis):
ROM usada:          1296 bytes  (builder de eventos + mísseis)
RAM usada:          122 bytes   (tabela de eventos + registros + array de ordem)
Scanlines do quadro: 262
Pior caso do kernel: 69 / 76 ciclos   (linha de evento de duas escritas)
Kernel slack:       7 ciclos
Melhor caso do kernel: 18 ciclos   (linha sem evento)

Rodada 3.1 atual (entradas de evento de tamanho variável + redução de RAM):
ROM usada:          1296 bytes  (igual; builder substituído, não maior)
RAM usada:          48 bytes    (122 -> 48, sem buffers de registros/ordem)
Scanlines do quadro: 262
Pior caso do kernel: 65 / 76 ciclos   (linha de evento de duas escritas)
Kernel slack:       11 ciclos   (7 -> 11)
Melhor caso do kernel: 18 ciclos   (linha sem evento)

Rodada 4 atual (colisão + overscan fixo):
ROM usada:          1296 bytes  (métrica; ALIGN 256 absorve o crescimento)
RAM usada:          49 bytes    (48 -> 49, +hit_flags)
Scanlines do quadro: 262
Pior caso do kernel: 65 / 76 ciclos
Kernel slack:       11 ciclos
Melhor caso do kernel: 18 ciclos
Loop do overscan:   8 WSYNCs

Rodada 5 atual (HP e morte de jogador):
ROM usada:          1296 bytes  (métrica; alinhamento de página absorve o crescimento)
RAM usada:          51 bytes    (49 -> 51, +p0_hp/p1_hp)
Scanlines do quadro: 262
Pior caso do kernel: 65 / 76 ciclos   (kernel inalterado)
Kernel slack:       11 ciclos
Melhor caso do kernel: 18 ciclos
Loop do overscan:   7 WSYNCs   (8 -> 7 para absorver o ProcessHitEffects)

Rodada 6 atual (correção do tremor do VBLANK):
ROM usada:          1296 bytes
RAM usada:          51 bytes
Scanlines do quadro: 262
Pior caso do kernel: 65 / 76 ciclos   (kernel 192 -> 185 linhas, mesmo custo por linha)
Kernel slack:       11 ciclos
Timer do VBLANK:    77         (69 -> 77; expira em ~4864 ciclos)
Trabalho do VBLANK: 4455 ciclos (emulado, timing de branch realista)
Folga do VBLANK:    409 ciclos  (expiração do timer - pior trabalho; deve ser positiva)
Loop do overscan:   7 WSYNCs
```

Rodada 11 atual (kernel table-direct, correção de delta=1):
```
ROM usada:          1808 bytes  (+512 sobre a Rodada 8; builder ciente de offsets + regras de slot)
RAM usada:          80 bytes    ($80-$CF; tabela de eventos uniforme de 60 bytes)
Scanlines do quadro: 262
Pior caso do kernel: 54 / 76 ciclos   (linha de evento; constante para toda entrada)
Kernel slack:       22 ciclos   (era 11 nas Rodadas 3.1-8; 76-54)
Melhor caso do kernel: 38 ciclos   (linha sem evento)
Linha do marcador:  46 ciclos   (encerra o kernel na linha 185)
Timer do VBLANK:    77
Trabalho do VBLANK: 4528 ciclos (emulado, timing de branch realista)
Folga do VBLANK:    336 ciclos
Loop do overscan:   6 WSYNCs    (fim do kernel movido; overscan de 10 linhas)
```

Rodada de contato com a bola atual (contato bola x jogador, sobre a Rodada 11):
```
ROM usada:          1808 bytes  (inalterada: 24 bytes adicionados absorvidos pela folga dos ALIGN)
RAM usada:          81 bytes    ($80-$D0; +1 = ball_contact_flags)
ProcessCollisions:  117 ciclos  (84 -> 117; custo fixo sem branches, contato com a bola +33)
Scanlines do quadro: 262        (500 quadros consecutivos de estresse máximo medidos)
Pior caso do kernel: 54 / 76 ciclos   (kernel intocado nesta rodada)
Timer/trabalho/folga do VBLANK: 77 / 4528 / 336 ciclos (intocados)
Loop do overscan:   6 WSYNCs    (primeiro WSYNC do overscan ainda no ciclo 304 da região)
```

Esses números são medidos a partir dos artefatos a cada execução, não
"verdade" fixada no tooling.