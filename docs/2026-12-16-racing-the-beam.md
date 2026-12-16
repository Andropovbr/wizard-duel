# Wizard Duel | Revisão de timing, CPU e RAM

16/12/2026 · NTSC · commit `2607f0b` · [English version](#english-version)

**Prioridade imediata** — corrigir a distribuição de eventos simultâneos e a saída da última linha. A ROM pode manter 262 scanlines e ainda desenhar a bola com metade da altura. Os dois problemas têm causas independentes. Esta revisão só adiciona este relatório.

## Medições

**Suíte local no Windows** — 392 testes, 387 aprovados e 5 ignorados. A primeira execução no sandbox falhou ao iniciar DASM e Stella (WinError 623). A repetição fora do sandbox montou a ROM e terminou sem falhas. Não executei o CI Linux. As reproduções adicionais foram feitas em memória e não fazem parte da suíte.

| Item | Resultado | Interpretação |
|---|---:|---|
| ROM DASM | 2.576 de 4.096 B | 1.520 B disponíveis segundo o build. Imagem de 4.096 B. |
| RAM estática | 97 de 128 B | $80–$E0. Os 31 B restantes incluem a pilha. |
| Quadro nos perfis padrão | 19.912 ciclos, 262 linhas | Divisão nominal 3 + 64 + 185 + 10. Ver abaixo a janela efetiva de vídeo. |
| Kernel comum / com evento | 38 / 54 de 76 ciclos | Folga mínima de 22 ciclos entre sincronizações. |
| VBLANK padrão / caso adicional | 4.666 / 4.815 de 4.864 ciclos | A margem cai de 198 para 49 ciclos no modelo do projeto. |
| Primeiro WSYNC do overscan | 393–444 ciclos desde o início da linha do marcador | O benchmark padrão chega a 441. A próxima fronteira está em 456. |

Reprodução local com `python tools/test.py --build`, medições de `tools/benchmark.py` em memória e `python tools/regression.py --baseline docs/benchmarks/baseline.json --json`. A regressão passou nos limites rígidos. Os avisos de +2.048 B de ROM e +94 B de RAM comparam com a referência histórica de 528 B e 3 B. O relatório não altera esses custos. A contagem de linhas da regressão usa uma constante. As durações medidas abaixo vêm da execução da ROM em `tools/emu6502.py`.

## 1. Alta prioridade — conflito entre bola e M1

Em [BuildEvents e AppendEvent](../src/main.asm#L1927), reproduzi o caso em um quadro inteiro com o auxiliar `_boot_cpu` de `tools/benchmark.py`, após três quadros de inicialização. Use 2P, DUEL, `game_state=1`, controles soltos, `fire_prev=$80`, P0Y=P1Y=80, bola (1,79) indo para a esquerda e para baixo, velocidade inicial, `m_active=3`, M0 (50,80) e M1 (4,80). Após a atualização, bola e M1 estão em X=0 e X=2. Todos começam em Y=80.

| Linha | Primeira escrita | Segunda escrita |
|---:|---|---|
| 80 | GRP0 ligado | GRP1 ligado |
| 81 | ENABL ligado | ENAM0 ligado |
| 82 | ENABL desligado | ENAM1 ligado |
| 84 | ENAM0 desligado | — |
| 85 | ENAM1 desligado | — |
| 98 | GRP0 desligado | GRP1 desligado |

O quadro durou 19.912 ciclos. A tabela habilita a bola por **1 linha em vez de 2** e os dois mísseis por 3 em vez de 4. A rotina adia o ON e mantém o OFF na fila original. Além disso, [a troca de slots](../src/main.asm#L2309) move M1, já adiado para 82, para o segundo slot quando chega o OFF da bola com X < 15. A verificação de M1 na entrada só protege o evento novo. A violação da regra está confirmada. O efeito exato sobre os pixels de M1 requer um TIA.

**Correção proposta.** Validar os dois destinos após qualquer troca. Se ambos exigirem a primeira escrita, reagendar um deles. Tratar ON e OFF como um par e reservar a duração ao deslocar o início. Cinco transições simultâneas excedem a capacidade de duas escritas. Definir e testar a prioridade antes de aceitar deslocamentos que possam mudar colisões. Incluir no teste acima X da bola em 0, 14 e 15, M1 em 2, eventos consecutivos e o limite inferior da tela. Comparar intervalos ativos e latches com a geometria esperada, além da ordenação dos deltas.

## 2. Alta prioridade — a linha 184 termina no meio da imagem

No [kernel](../src/main.asm#L406), conto a partir da liberação do WSYNC. Cada slot usa 4 + 4 + 4 ciclos. As escritas terminam em **12 e 24**, enquanto 15 e 27 incluem os 3 ciclos do WSYNC anterior. A área visível começa após 68 clocks de cor. O segundo slot já entra nessa área. Manter o limite conservador de X até verificar a latência por registrador.

- Sem evento, 24 + 5 + 3 + 3 + 3 = 38 até o próximo WSYNC.
- Com evento, 24 + 5 + 2 + 4 + 3 + 2 + 2 + 6 + 3 + 3 = 54.
- Com marcador, 24 + 5 + 2 + 4 + 3 + 2 + 3 = 43 até `.kernelEnd`. O teste que informa 46 inclui o WSYNC inicial. Os desvios ficam na página $F1 e os acessos indexados à tabela não cruzam página.

No quadro medido em 2P, com bola inicialmente em (135,182), descendo para a direita e P1Y=166, a bola chega a (136,183). Numerando a linha de entrada de StartOfFrame como 0, VSYNC sobe em (0,15) e cai em (3,11). HMOVE ocorre em (68,3), VBLANK desliga em (68,8), a linha lógica 0 começa em 69 e ENABL liga em (252,12). Na linha 253, lógica 184, [o epílogo](../src/main.asm#L442) ativa VBLANK em 43 + 2 + 3 = **48**. Isso corresponde aproximadamente a X=76 (48 × 3 − 68), muito antes de X=136. A posição exata do corte depende da latência do TIA. A linha de preparação já está com o vídeo habilitado, com os objetos limpos.

**Correção proposta.** Manter o vídeo ativo até a borda direita. Avaliar WSYNC antes de ativar VBLANK e recalcular o overscan inteiro. Esperar de 43 a 76 acrescenta 33 ciclos e empurra o pior caso medido de 444 para 477. Só inserir a espera pode produzir 263 linhas. Compensar o custo ou reancorar a sincronização em uma fronteira comum. Testar Y=182/183 e X=0/75/76/136/159, verificando duas linhas completas, os sinais de vídeo e a duração do quadro.

## 3. Margens fora do kernel

- **VBLANK.** Repetir com `_boot_cpu(..., swchb=3)`, SCORE em jogo, `SWCHA=$EF`, INPT4=0, INPT5=$FF, `fire_prev=$80`, `ai_timer=3`, P0Y=87, P1Y=81, bola (130,88) descendo à direita, 12 rebotes, STEEP, `ball_suby=$80`, ambos ativos, M0 (156,91), M1 (132,91). `_measure_frame_vblank` retorna (4815,19912). É um estado injetado com M1 em voo durante decisão da IA. Em 1P, a IA não dispara. Testar também a troca de 2P para 1P durante o voo. Não há prova de máximo global.
- **Overscan.** Varri 1.152 combinações sintéticas na entrada de `.kernelEnd`, com dois modos, HP de 0 a 2 por jogador, quatro latches binários, duas direções X e 0 ou 12 rebotes. Inclui combinações fisicamente improváveis. O primeiro WSYNC ficou entre 393 e 444, dentro de (380,456), com quatro iterações. Medir os dois extremos a cada alteração. Os comentários que citam cinco iterações estão defasados.
- **Modelo.** O [emulador](../tools/emu6502.py#L134) mantém o timer em zero após a contagem e separa a pilha da RAM. Testar underflow do RIOT, fase da leitura de INTIM e espelhamento da pilha. Um atraso que perca a janela de zero pode passar despercebido. Usar o debugger do Stella para confirmar as transições e pixels. Não houve captura de vídeo nem ensaio em console físico.

## 4. Risco de posicionamento de M0 na direita

[PositionBall](../src/main.asm#L1818) soma 10 em X≥157. [PositionMissiles](../src/main.asm#L1852) continua somando 8. Em X=158, M0 passa 166 a PosObject. Pelo modelo de posição da bola aplicado aos mísseis em [test_positioning.py](../tests/test_positioning.py), o resultado seria X=156, repetindo a posição anterior. Os testes chamam `ball_rendered`, que aplica a correção ausente na rotina de M0. **Hipótese visual**, com divergência confirmada entre teste e ROM.

Para q=11, PosObject consome 2 + 11×5 + 4 + 2 + 5 + 4 + 4 = 76 ciclos até o strobe. O último BCS custa 2 e os anteriores 3. A leitura $F90F + $F1…$FF cruza página sempre. Medir RESM0/HMM0 e pixels na sequência 154, 156, 158. Só compartilhar a compensação se a medição confirmar o desvio. Preservar a fase de RESP e HMOVE.

## 5. Otimizações em ordem de menor risco

Estimativas locais, sem aplicação. Revalidar endereços de branches, os perfis acima e a equivalência das tabelas antes de aceitar ganhos.

1. **Evitar trabalho duplicado em AppendEvent.** Na troca, a linha já está em `evTbl,Y`. Eliminar a regravação final pouparia 3 + 5 = 8 ciclos por troca e 5 B de instruções. O opcode $99 custa 5 ciclos, apesar do comentário de 4. Confirmar que nenhum chamador depende de A ou dos flags.
2. **Simplificar a criação da tabela.** O chamador já gravou `evRow` antes de chamar AppendEvent. Remover o segundo `STA evRow` pouparia 3 ciclos por chamada, até 30 por quadro, se esse contrato continuar único. Manter o LDA do chamador, pois A contém o índice do registrador.
3. **Reutilizar um byte.** `swchb_cur` deixa de ser lido após UpdateMissiles. `tblLen` só começa a valer em BuildEvents. Um alias explícito pode baixar a RAM de 97 para 96 B sem mascaramento extra. Testar menu, RESET, gol, IA e todos os caminhos que pulam UpdateMissiles. Reservar a pilha antes de gastar a diferença. O caso de 4.815 ciclos usou 8 B de pilha e o caminho com ShiftBy5 pode exigir 9 B, deixando 22 B após essa reserva.
4. **Se houver pressão de RAM**, reduzir o marcador final de 5 para 1 B, passando de 60 para 56 B na tabela e de 97 para 93 B no total, isoladamente. O kernel só lê o delta do marcador. Retirar as quatro limpezas no final de ConvertDeltas pouparia 22 ciclos incluindo o LDA imediato. Adaptar também ShiftBy5, que copia o marcador inteiro, e os testes que inspecionam o preenchimento. Proteger o byte seguinte com sentinela e testar dez entradas. Não alterar o formato das entradas reais.

Priorizar os dois defeitos de exibição. Os ganhos em VBLANK não aumentam a margem do overscan. Evitar compactar HP e flags no caminho crítico sem medir o custo de extração.

## English version

**Local Windows suite** — 392 tests, 387 passed and 5 skipped. The initial sandbox run failed to launch DASM and Stella (WinError 623). The rerun outside the sandbox assembled the ROM and completed without failures. Linux CI was not run. The additional in-memory reproductions are outside the suite.

**Wizard Duel timing, CPU and RAM review** · 2026-12-16 · NTSC · `2607f0b`

**Fix simultaneous events and the final display line first.** Either can halve the ball's height while frame length remains 262 lines. This report is the only repository change.

| Metric | Result |
|---|---|
| DASM ROM | 2,576 of 4,096 B used, 1,520 B available in a 4,096 B image |
| Static RAM | 97 of 128 B ($80–$E0), 31 B left including stack space |
| Standard frame profiles | 19,912 cycles, 262 lines, nominal split 3 + 64 + 185 + 10 |
| Regular / event kernel | 38 / 54 of 76 cycles, at least 22 spare |
| Standard / additional VBLANK case | 4,666 / 4,815 of 4,864 cycles, margin falls from 198 to 49 |
| First overscan WSYNC | 393–444 cycles from marker line start, standard benchmark reaches 441, next boundary at 456 |

Local checks used `python tools/test.py --build`, in-memory measurements from `tools/benchmark.py` and `python tools/regression.py --baseline docs/benchmarks/baseline.json --json`. Hard limits passed. Growth warnings (+2,048 B ROM and +94 B RAM) compare against a historical 528 B and 3 B baseline. This report adds no runtime cost. Regression uses a constant for line count. The traces below execute the ROM in `tools/emu6502.py`.

### 1. High priority — ball and M1 event conflict

Reproduce in [BuildEvents and AppendEvent](../src/main.asm#L1927) using `tools/benchmark.py`'s `_boot_cpu` after three startup frames. Set 2P DUEL, `game_state=1`, controls released, `fire_prev=$80`, P0Y=P1Y=80, ball (1,79) moving down-left at initial speed, `m_active=3`, M0 (50,80), M1 (4,80). The updated ball and M1 reach X=0 and X=2. All five start at Y=80.

| Row | First write | Second write |
|---:|---|---|
| 80 | GRP0 on | GRP1 on |
| 81 | ENABL on | ENAM0 on |
| 82 | ENABL off | ENAM1 on |
| 84 | ENAM0 off | — |
| 85 | ENAM1 off | — |
| 98 | GRP0 off | GRP1 off |

The frame took 19,912 cycles. The table enables the ball for **1 of 2 lines** and both missiles for 3 of 4. Postponing ON leaves OFF scheduled independently. When the ball OFF arrives at X < 15, [the swap](../src/main.asm#L2309) pushes M1, already postponed to row 82, into slot two. The entry check only protects incoming M1 events. The slot violation is confirmed. Exact effects on M1 pixels require a TIA.

Validate both destinations after swaps. Reschedule one event if both need slot one. Schedule ON/OFF as a pair to preserve duration. Five transitions exceed two available writes. Specify and test priority before accepting shifts that can change collisions. Cover ball X=0, 14, 15, M1 X=2, consecutive rows and the bottom boundary. Check active spans and collision latches against intended geometry alongside delta ordering.

### 2. High priority — row 184 ends mid-picture

From WSYNC release, each [kernel slot](../src/main.asm#L406) costs 4 + 4 + 4 cycles. Writes finish at **12 and 24**. Counts of 15 and 27 include the preceding WSYNC's three cycles. Visible output starts after 68 color clocks, so slot two extends into the picture. Keep the conservative X threshold pending register latency checks.

- Regular line through next WSYNC takes 24 + 5 + 3 + 3 + 3 = 38 cycles.
- Event line takes 24 + 5 + 2 + 4 + 3 + 2 + 2 + 6 + 3 + 3 = 54.
- Marker takes 24 + 5 + 2 + 4 + 3 + 2 + 3 = 43 to `.kernelEnd`. The test's 46 includes initial WSYNC. Branches stay on page $F1 and indexed table reads stay within a page.

In 2P with P1Y=166 and ball (135,182) moving down-right, the ball reaches (136,183). Numbering the StartOfFrame entry line as 0, VSYNC rises at (0,15) and falls at (3,11). HMOVE lands at (68,3), VBLANK clears at (68,8), logical row 0 starts at 69 and ENABL turns on at (252,12). On line 253, logical row 184, [the epilogue](../src/main.asm#L442) asserts VBLANK at 43 + 2 + 3 = **48**, approximately X=76 (48 × 3 − 68), well before X=136. TIA latency determines the exact cutoff. The setup line is already unblanked with objects cleared.

Keep video active through the right edge. Evaluate WSYNC before blanking and recalculate overscan. Waiting from 43 to 76 adds 33 cycles, shifting the measured maximum from 444 to 477. Adding the wait alone risks 263 lines. Recover the cost or synchronize all paths on a new common boundary. Test Y=182/183 and X=0/75/76/136/159 for two full rows, video signals and frame length.

### 3. Margins outside the kernel

- **VBLANK.** Use `_boot_cpu(..., swchb=3)`, SCORE in play, `SWCHA=$EF`, INPT4=0, INPT5=$FF, `fire_prev=$80`, `ai_timer=3`, P0Y=87, P1Y=81, ball (130,88) down-right, 12 hits, STEEP, `ball_suby=$80`, both active, M0 (156,91), M1 (132,91). `_measure_frame_vblank` returns (4815,19912). This injected state combines an AI decision with M1 in flight. AI does not fire in 1P. Test switching from 2P to 1P during flight. No global maximum is established.
- **Overscan.** At `.kernelEnd`, 1,152 synthetic combinations covered both modes, HP 0–2 per player, four binary latches, both X directions and 0 or 12 hits, including physically unlikely combinations. First WSYNC ranged from 393 to 444 inside (380,456), with four iterations. Check both bounds after changes. Comments describing five iterations are stale.
- **Model.** The [emulator](../tools/emu6502.py#L134) holds the timer at zero and separates stack and RAM. Test RIOT underflow, INTIM read phase and stack mirroring. Missing the zero window may go undetected. Confirm signals and pixels in Stella's debugger. No video capture or physical console test was performed.

### 4. Potential M0 positioning error at the right edge

[PositionBall](../src/main.asm#L1818) adds 10 at X≥157. [PositionMissiles](../src/main.asm#L1852) still adds 8. At X=158, M0 passes 166 to PosObject. The missile model in [test_positioning.py](../tests/test_positioning.py) would predict X=156 again for that input. Tests call `ball_rendered`, which includes the missing correction. The test mismatch is confirmed, the visual effect remains a hypothesis.

At q=11, PosObject takes 2 + 11×5 + 4 + 2 + 5 + 4 + 4 = 76 cycles through the strobe. Final BCS costs 2, earlier ones 3. The $F90F + $F1…$FF read always crosses a page. Measure RESM0/HMM0 and pixels at 154, 156, 158. Share compensation only if confirmed, preserving RESP and HMOVE phase.

### 5. Optimization candidates, lowest risk first

These are local estimates. Check branch placement, the profiles above and table equivalence before accepting savings.

1. In AppendEvent's swap, the row is already in `evTbl,Y`. Removing the final rewrite saves 3 + 5 = 8 cycles per swap and 5 instruction bytes. Opcode $99 costs 5 cycles despite the comment claiming 4. Check callers for A and flag dependencies.
2. The caller already stored `evRow`. Removing the duplicate `STA evRow` in AppendEvent saves 3 cycles per call, up to 30 per frame if the calling contract remains unique. Keep the caller's LDA because A holds the register index.
3. `swchb_cur` is dead after UpdateMissiles and `tblLen` starts in BuildEvents. Explicit aliasing could reduce static RAM from 97 to 96 B without masking. Test menu, RESET, goals, AI and paths skipping UpdateMissiles. The 4,815-cycle case used 8 stack bytes. The ShiftBy5 path may require 9, leaving 22 B after reserving that space in the current layout.
4. If needed, shrink the final marker from 5 to 1 B, taking the table from 60 to 56 B and static RAM independently from 97 to 93 B. Only its delta is read by the kernel. Removing four final clears in ConvertDeltas saves 22 cycles including the immediate LDA. Adjust ShiftBy5's whole-marker copy and padding tests. Guard the next byte with a canary and test ten entries. Keep real entries unchanged.

Fix both display issues first. VBLANK savings cannot extend overscan. Measure extraction costs before packing HP or flags in critical paths.
