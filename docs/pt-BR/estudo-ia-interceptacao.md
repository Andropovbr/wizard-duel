# Wizard Duel — Estudo Técnico: IA com Previsão de Interceptação (Rodada 18A)

**Status:** Exclusivamente análise técnica (nenhum código de gameplay alterado)  
**Baseline:** `main` @ `0ab0700` (após PR #18 / Rodada 17)

---

## 1. Orçamento Atual de Hardware (`main` @ `0ab0700`)

| Métrica | Valor | Limite / Observações |
| --- | --- | --- |
| ROM usada | `2576 / 4096 B` (`62,9%`) | `1520 B` livres; `16 B` de folga antes de `$F500` (`ApplyBallRebound`), **`125 B` livres de `ALIGN 256`** entre `zoneTbl` (`$F583`) e `ProcessHitEffects` (`$F600`) |
| RAM usada | `97 / 128 B` (`75,8%`) | `31 B` livres em hardware; `15 B` abaixo do teto interno de `112 B` |
| Kernel visível | `54 / 76` ciclos (`22` folga) | Inalterado |
| VBLANK (pior 2P: `2p_high_x_2missiles`) | `4566` ciclos | Margem `+298` ciclos (`UpdateAI` não executa em 2P) |
| VBLANK (1P decisão IA + M0 voando + P0 mov.) | `~3873` ciclos | **Margem `~991` ciclos** (`M1` fica sempre inativo em 1P) |
| VBLANK (1P decisão IA + sem M0) | `~2934` ciclos | Margem `~1930` ciclos |
| Overscan | `4` loops (`439` ciclos pré-loop) | Janela `(380, 456]`; `10` scanlines exatas |
| Scanlines por quadro | `262 / 262` NTSC (`19912` ciclos) | Exato |

---

## 2. Diagnóstico da IA Atual (`UpdateAI`)

### Funcionamento Exato Atual (`src/main.asm:801-886`)

1. **Cadência de decisão (4 frames):** `UpdatePlayers` incrementa `ai_timer` uma vez por quadro de gameplay (`INC ai_timer`) e calcula o passo alternado compartilhado (`1` em quadros ímpares, `2` em pares -> média exata `1,5` scanline/frame) no scratch de VBLANK `evRow`. `UpdateAI` testa `ai_timer & %00000011 == 0`: a cada 4 frames recalcula `ai_dir`; nos outros 3 salta direto para `.applyMove`.
2. **Alvo vertical:**
   - Se `ball_dx == DIR_RIGHT` (aproximando-se de P1): `target = ball_y` (linha superior da bola, `0..183`).
   - Caso contrário (`DIR_LEFT`, afastando-se): `target = P1_Y_INIT + AI_PADDLE_CENTER_OFFSET = 83 + 8 = 91` (centro da arena).
3. **Alinhamento ao centro e `AI_DEADZONE`:** Calcula `P1_CENTER = P1Y + 8` (`AI_PADDLE_CENTER_OFFSET = 8`). Como o paddle ocupa `P1Y..P1Y+17` e a bola `ball_y..ball_y+1`, alinhar `P1Y + 8 == ball_y` posiciona o contato em `u = (ball_y + 1) - P1Y = 9`, exatamente no centro geométrico de `u ∈ [0..18]` (não há erro off-by-one).
   - Se `|P1_CENTER - target| <= AI_DEADZONE` (`2`): `ai_dir = AI_DIR_NONE (0)`.
   - Se `P1_CENTER > target + 2`: `ai_dir = AI_DIR_UP (1)`.
   - Se `target > P1_CENTER + 2`: `ai_dir = AI_DIR_DOWN (2)`.
4. **Movimento:** `.applyMove` desloca `P1Y` por `evRow` (`1` ou `2` scanlines) com clamping seguro em `[PLAYER_Y_MIN (0), PLAYER_Y_MAX (166)]`, somando `6` scanlines por janela de 4 frames (`1,5` sl/f).
5. **Estado da bola já disponível em zero page:** `ball_x` (`0..159`), `ball_y` (`0..183`), `ball_dx` (`+1`/`$FF`), `ball_dy` (`+1`/`$FF`), `ball_slope` (`SLOPE_DIAG=0`, `SLOPE_FLAT=1`), `ball_hits` (`0..12`), `ball_subx`, `ball_suby`.

### Causas da Vulnerabilidade às Diagonais Rápidas

Medido em 528 cenários (todas as faixas de velocidade, ambas as inclinações, reflexões nas paredes, `P1Y ∈ {10, 83, 156}`):
- Partindo do centro (`P1Y = 83`) em `hits = 9` (`1,75 px/f`) e `hits = 12` (`2,00 px/f`), **100% dos disparos (`42/42`) são fisicamente alcançáveis** por um paddle de `1,5` sl/f (distância máxima `83` sl <= `59 * 1,5 = 88,5` sl), mas a IA atual defende apenas **`21,4%` (`9/42`) em `hits=9` e `19,0%` (`8/42`) em `hits=12`**.
- Em todas as posições iniciais, a IA atual defende apenas **`28/103` (`27,2%`)** das diagonais rápidas fisicamente alcançáveis (`76` falhas evitáveis no total).

Duas limitações estruturais explicam essas falhas:
1. **Perseguição na direção errada antes de uma reflexão:** Quando a bola sobe ou desce em diagonal em direção à parede antes de chegar a P1, perseguir `ball_y` puxa P1 *na direção da parede* — sentido oposto ao ponto real de chegada pós-quique — deixando P1 sem tempo hábil para voltar após o rebote.
2. **Atraso cumulativo + pausa na deadzone em diagonais de `1,75–2,00` sl/f:** Mesmo sem bater na parede, esperar `ball_y` ultrapassar `P1_CENTER ± 2` desperdiça os primeiros frames da travessia enquanto a bola abre vantagem vertical de `0,25..0,50` sl/f a cada quadro.

Observação sobre o código atual: em `.targetBelow`, `UpdateAI` recalcula `target - P1Y - 8` em vez de subtrair `P1_CENTER` (`X`), mas o resultado é matematicamente idêntico; não há bug lógico na perseguição — a vulnerabilidade vem integralmente da ausência de antecipação.

---

## 3. Estudo Comparativo de Três Alternativas

### Propriedade Matemática da Física de `UpdateBall`

Em `UpdateBall` (`src/main.asm:925-1049`):
- **`SLOPE_DIAG` (`ball_slope == 0`):** `step_y == step_x` em **todo frame** (`1 + carry_x`), em **todas** as 5 faixas de aceleração (`1,00..2,00 px/f`). Logo, `|Δy / Δx| == 1,00` **exatamente**, sem depender de `ball_hits` nem de `ball_subx`!
- **`SLOPE_FLAT` (`ball_slope == 1`):** `ballFracFlatTbl` (`$40, $50, $60, $70, $80`) equivale a `0,25 * vx` em todas as faixas. Logo, `|Δy / Δx| == 0,25 = 1/4` (`LSR; LSR`) em todas as velocidades!
- **Número máximo de reflexões:** De P0 (`x = 20`) até o plano de contato de P1 (`x = 138`), `Δx <= 118` px (e mesmo a partir de `x = 0`, `Δx <= 138 < BALL_Y_MAX = 183`). Portanto, sob `SLOPE_DIAG` (`1:1`) e `SLOPE_FLAT` (`0,25:1`), **no máximo UMA reflexão na parede superior ou inferior é matematicamente possível** antes de alcançar P1.

Validado exaustivamente contra a física exata de `UpdateBall` em todas as 5 velocidades, linhas iniciais e 749 trajetórias com reflexão:
- Erro máximo em `SLOPE_DIAG`: **`1` scanline** (apenas quando `step_x = 2` cruza `x = 138` caindo em `x = 139`).
- Erro máximo em `SLOPE_FLAT`: **`0` scanlines** (ou `±1` com `ball_suby` inicial não nulo, irrelevante frente a um paddle de 18 linhas).

### Alternativa A — Previsão Geométrica (Fórmula Fechada, Sem Mult/Div)

- **Funcionamento:** Nos quadros de decisão da IA quando `ball_dx == DIR_RIGHT`, calcula `dx = max(0, P1_INTERCEPT_X - ball_x)`. Em `SLOPE_DIAG`, `dy_tot = dx`; em `SLOPE_FLAT`, `dy_tot = dx >> 2` (`LSR; LSR`). Projeta verticalmente e aplica reflexão espelhada única:
  - `DIR_DOWN`: `s = ball_y + dy_tot`; se `Carry=1` ou `s > 183`, reflete pela identidade exata módulo 256 `(s EOR #$FF) + 111` (válida tanto para `184..255` quanto para `256..321`!).
  - `DIR_UP`: `ball_y - dy_tot`; se `Carry=0` (empréstimo), reflete por `(A EOR #$FF) + 1`.
- **ROM:** `~48–56 B` (cabe inteiramente nos **`125 B` livres de `ALIGN 256`** após `zoneTbl` -> **`+0 B` de ROM total**!).
- **RAM:** **`0 B`** (usa apenas `A`, `Y` e o `tempSwap` já utilizado por `UpdateAI`).
- **Ciclos:** **`~38–48` ciclos no pior caso** apenas em quadros de decisão da IA 1P (1 a cada 4 frames); **`0` ciclos em 2P**.
- **Risco:** Mínimo; nenhuma ameaça ao VBLANK (`~991` ciclos de margem em 1P) nem ao Overscan; zero page crossing ao residir em `$F583..$F5FF`.

### Alternativa B — Simulação Simplificada (Por Quadro de Decisão)

- **Funcionamento:** Copiar `(ball_x, ball_y, ball_dy, ball_subx, ball_suby)` para temporários e iterar passos até `x >= 138`.
- **Iterações:** Até **`118` iterações** (`x = 20..138` a `1 px/passo`).
- **Ciclos:** Mesmo um loop enxuto de 25 ciclos custa `118 * 25 = 2.950` ciclos no pior caso — **estoura drasticamente a margem de `~991` ciclos do VBLANK em 1P**, derrubando o frame para 263–266 scanlines! Mesmo engrossando para `4 px/passo` (30 iterações × ~35 ciclos ≈ `1.050` ciclos), ainda ameaça o VBLANK e introduz erro de `±4` scanlines em reflexões.
- **RAM:** `4–6` bytes temporários.
- **ROM:** `~70–110 B`.
- **Veredito:** **Inviável** no orçamento de VBLANK do Atari 2600.

### Alternativa C — Previsão Incremental (Distribuída em Múltiplos Frames)

- **Funcionamento:** Fracionar a simulação da Alternativa B em vários frames (ex.: `8` passos/frame por `15` frames) com estado persistente `(sim_x, sim_y, sim_dy, sim_valid, ai_pred_y)`.
- **ROM:** `~110–160 B` (máquina de estados + hooks de invalidação em `ApplyBallRebound` e `ResetRally`).
- **RAM:** **`+4 a +5` bytes persistentes** (`97 -> 101..102 / 128 B`; não pode reutilizar scratch de VBLANK pois precisa sobreviver entre quadros).
- **Ciclos:** `~200–250` ciclos/frame no VBLANK 1P + custo de invalidação no Overscan (`ApplyBallRebound` tem equalização rigorosa na janela `(K+380, K+456]`!).
- **Latência:** `8–15` frames de atraso após cada rebatida de P0 antes de produzir um alvo válido (a `2,00 px/f`, 15 frames consomem 25% da travessia inteira!).
- **Veredito:** Estritamente inferior à Alternativa A em todos os critérios (ROM, RAM, ciclos, risco de Overscan, latência e complexidade).

### Tabela Comparativa

| Critério | A. Geométrica (Com Limiar X) | B. Simulação Simplificada | C. Previsão Incremental |
| --- | --- | --- | --- |
| ROM adicional (líquida) | **`+0 B`** (`~52 B` na folga `$F583`) | `+70..110 B` | `+110..160 B` |
| RAM adicional | **`0 B`** (`97 / 128 B`) | `0 B` (scratch) ou `+4 B` | **`+4..5 B`** (`101..102 / 128 B`) |
| Ciclos / frame 1P (pior) | **`+38..48 c`** (a cada 4 frames) | **`+1.050..2.950 c` (ESTOURO)** | `+200..250 c` todo frame |
| Ciclos / frame 2P | **`0 c`** | `0 c` | `0 c` |
| Risco VBLANK / Overscan | **Nenhum** (`~940 c` livres em 1P) | **Alto (263+ scanlines)** | **Moderado** (invalidação Overscan) |
| Precisão vs física real | **`<= 1` scanline** | `0..4` scanlines | `0..1` scanline (após 8–15f) |
| Manutenção e testes | **Baixa** (fórmula fechada) | Média | Alta (estados + invalidação) |

---

## 4. Geometria de Interceptação e Casos de Borda

- **Plano horizontal de interceptação:** `P1_INTERCEPT_X = PLAYER2_X + 2 = 138` (primeiro pixel aceso de `PADDLE_BITS = %00111100` em `PLAYER2_X = 136`; faixa acesa `138..141`). Se `ball_x >= 138`, faz clamp `dx = 0` e usa `ball_y`.
- **Intervalo vertical do paddle e posição ideal:** Paddle cobre `P1Y..P1Y+17`; bola cobre `ball_y..ball_y+1`. Comparar `P1_CENTER = P1Y + 8` com `y_pred` alinha a chegada em `u = 9` (centro exato de `0..18`), oferecendo `±9` scanlines de margem para cada lado.
- **Quase horizontal (`SLOPE_FLAT`):** `dy_tot = dx >> 2` (`0..34` scanlines), refletido pela mesma regra se tocar parede.
- **Diagonal (`SLOPE_DIAG`):** `dy_tot = dx` (`0..138` scanlines), com reflexão espelhada única exata em `0` e `183`.
- **Bolas próximas às bordas (`y_pred < 8` ou `y_pred > 174`):** `P1Y` faz clamp em `0` (`P1_CENTER = 8`) ou `166` (`P1_CENTER = 174`), ainda cobrindo `y = 0` (`u = 1`) e `y = 183` (`u = 18`).
- **Bola afastando-se (`ball_dx == DIR_LEFT`):** Inalterado — ignora previsão e retorna ao centro (`91`).
- **Interceptações fisicamente impossíveis:** P1 desloca-se em direção a `y_pred` no limite legal de `1,5` sl/f, sem oscilação nem reversões erráticas.

---

## 5. Experimentos Empíricos e Análise de Balanceamento

### Descoberta Crítica: Previsão Plena de Quadra Inteira Torna a IA Invencível

Foram simulados 528 cenários isolados (4 velocidades × 2 inclinações × 2 sentidos × 3 posições iniciais da IA × 11 alturas de lançamento) e **36 rallies longos multi-rebatida** contra um jogador P0 hábil alternando topo/centro/base:

| Variante de IA | Possíveis Defendidas | Falhas Evitáveis | Diagonais Rápidas (`hits=9,12`) | Com Reflexão na Parede | Vitórias de P0 em 36 Rallies (média hits) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `current_reactive` (`main`) | `378/454` (`83,3%`) | `76` (`16,7%`) | `28/103` (`27,2%`) | `146/188` (`77,7%`) | `30/36` (`83,3%`, méd `9,5`) |
| `geo_full` (prevê desde `x=20`) | `452/454` (`99,6%`) | `2` (`0,4%`) | `102/103` (`99,0%`) | `188/188` (`100,0%`) | **`0/36` (`0,0%`, méd `10,4`)** |
| `geo_dx_half` (50% de `dx`) | `452/454` (`99,6%`) | `2` (`0,4%`) | `102/103` (`99,0%`) | `188/188` (`100,0%`) | **`0/36` (`0,0%`, méd `11,0`)** |
| `geo_x64_track` (`ball_y` se `x<64`, geo se `x>=64`) | `427/454` (`94,1%`) | `27` (`5,9%`) | `77/103` (`74,8%`) | `179/188` (`95,2%`) | `17/36` (`47,2%`, méd `10,4`) |
| **`geo_x72_track` (`ball_y` se `x<72`, geo se `x>=72`)** | **`425/454` (`93,6%`)** | **`29` (`6,4%`)** | **`75/103` (`72,8%`)** | **`177/188` (`94,1%`)** | **`19/36` (`52,8%`, méd `10,4`)** |
| `geo_x80_track` (`ball_y` se `x<80`, geo se `x>=80`) | `416/454` (`91,6%`) | `38` (`8,4%`) | `66/103` (`64,1%`) | `172/188` (`91,5%`) | `21/36` (`58,3%`, méd `10,4`) |
| `geo_x64_center` (centro se `x<64`, geo se `x>=64`) | `426/454` (`93,8%`) | `28` (`6,2%`) | `91/103` (`88,3%`) | `174/188` (`92,6%`) | `19/36` (`52,8%`, méd `9,4`) |

*(Dos 528 cenários isolados, 74 são fisicamente impossíveis para qualquer algoritmo devido à velocidade máxima de `1,5` sl/f do paddle.)*

### Por Que a Previsão Geométrica com Limiar de Distância (`geo_x72_track`) É a Melhor Opção

- **`geo_full`** torna a IA **praticamente invencível** (`0/36` vitórias humanas em rallies longos, `99,6%` das bolas possíveis defendidas), pois calcula o pixel exato de chegada no instante em que P0 toca a bola.
- **`geo_x72_track`** (acompanha `ball_y` enquanto `ball_x < AI_PREDICT_X_MIN = 72` e ativa a previsão geométrica exata quando `ball_x >= 72`):
  - Eleva a defesa em diagonais rápidas de **`27,2%` para `72,8%`** (e em bolas com reflexão de **`77,7%` para `94,1%`**).
  - Mantém a IA desafiadora porém superável (**`52,8%`** de vitórias para um jogador hábil em rallies longos, com média de `10,4` rebatidas).
  - Produz movimento visualmente orgânico: a IA começa a reagir ao disparo enquanto a bola está no campo adversário, trava no ponto exato de interceptação ao cruzar o meio da quadra e ainda pode ser ludibriada por tabelas curtas na metade de P0 ou alternâncias rápidas entre cantos.
  - O ajuste fino de dificuldade resume-se a **uma única constante de 1 byte** (`AI_PREDICT_X_MIN`: `64`, `72` ou `80`).

---

## 6. Arquitetura Recomendada para a Rodada 18B

### Algoritmo (`PredictBallY` + `AI_PREDICT_X_MIN = 72`)

- **Constantes (`src/constants.inc`):**
  - `AI_P1_INTERCEPT_X = PLAYER2_X + 2` (`138`)
  - `AI_PREDICT_X_MIN  = 72` (limiar horizontal de ativação da previsão geométrica)
- **Variáveis adicionais:** **Nenhuma (`0 B` de RAM)**. Reutiliza `A`, `Y` e `tempSwap`.
- **Posicionamento em ROM:** Inserir `PredictBallY` (`~52 B`) na folga de `125 B` do `ALIGN 256` logo após `zoneTbl` (`$F583..$F5FF`), antes de `ProcessHitEffects` (`$F600`). Crescimento líquido de ROM: **`+0 bytes` (`2576 / 4096 B`)**.

### Pseudocódigo

```text
se ball_dx != DIR_RIGHT:
    target = P1_Y_INIT + AI_PADDLE_CENTER_OFFSET   ; 91 (retorna ao centro)
senão se ball_x < AI_PREDICT_X_MIN:
    target = ball_y                                ; leitura reativa no campo de P0
senão:
    dx = max(0, AI_P1_INTERCEPT_X - ball_x)        ; 0..66 (ou 0..138 se limiar menor)
    dy = dx se (ball_slope == SLOPE_DIAG) senão (dx >> 2)
    se ball_dy == DIR_DOWN:
        s = ball_y + dy                            ; soma 8 bits + Carry
        se Carry == 1 ou s > BALL_Y_MAX:
            target = ((s ^ 0xFF) + 111) & 0xFF     ; reflexão exata: 366 - soma_real
        senão:
            target = s
    senão:                                         ; DIR_UP
        se ball_y >= dy:
            target = ball_y - dy
        senão:
            target = dy - ball_y                   ; reflexão exata em y = 0
```

### Integração, Testes e Critérios de Sucesso para a Rodada 18B

- **Rotinas afetadas:** `UpdateAI` (`src/main.asm`, substitui `LDA ball_y` em `.targetBall` por `JSR PredictBallY`), nova sub-rotina `PredictBallY` após `zoneTbl` e 2 constantes em `src/constants.inc`. Nenhuma alteração em `UpdateBall`, `ApplyBallRebound`, `UpdatePlayers`, `BuildEvents`, `KernelLoop`, `OverscanWait` ou no modo 2P.
- **Estratégia de testes (`tests/test_ai_prediction.py`):**
  1. Verificação direta de precisão (`SLOPE_DIAG` e `SLOPE_FLAT`, `DIR_UP`/`DIR_DOWN`, com e sem reflexão superior/inferior, caso `ball_y + dy > 255` e fallback `ball_x >= 138`).
  2. Verificação do limiar de ativação (`ball_x < AI_PREDICT_X_MIN` segue `ball_y`; `ball_x >= AI_PREDICT_X_MIN` mira o ponto previsto).
  3. Preservação do retorno ao centro em `DIR_LEFT`, atraso de 4 frames, velocidade `1,5` sl/f e ausência de disparos da IA.
  4. Regressão de defesa em diagonais rápidas e bolas com reflexão (comprovando salto expressivo de defesas sobre a Rodada 17 mantendo a IA vencível em rallies alternados).
  5. Estresse de 262 scanlines em 1P (decisão da IA + M0 voando + P0 movendo + bola rápida) e manutenção exata do pior caso 2P (`4566` ciclos).
- **Limites rígidos para a Rodada 18B:**
  - `ROM <= 4096 B` (esperado: **`2576 B`, `+0 B`**)
  - `RAM <= 112 B` (esperado: **`97 B`, `+0 B`**)
  - `Frame == 262` scanlines (`19912` ciclos) em todos os cenários
  - `Kernel == 54 / 76` ciclos, `VBLANK 2P == 4566` (margem `+298`), `Overscan == 4` loops (`439` ciclos)
