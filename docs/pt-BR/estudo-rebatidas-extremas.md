# Wizard Duel — Estudo Técnico: Rebatidas Extremas com Cinco Zonas (Rodada 19A)

**Status:** Exclusivamente análise técnica (nenhum código de gameplay modificado)  
**Baseline:** `main` @ `1984e3b` (após PR #19 / Rodada 18B)

---

## 1. Orçamento Atual de Hardware e Alinhamentos (`main` @ `1984e3b`)

| Métrica | Valor | Notas de Alinhamento / Folga |
| --- | --- | --- |
| ROM usada | `2576 / 4096 B` (`62,9%`) | `1520 B` livres no total; **`16 B`** de folga antes de `ApplyBallRebound` (`$F500`), **`67 B`** após `PredictBallY` (`$F5BD..$F600`), **`123 B`** após `PosObject` (`$F985..$FA00`) |
| RAM usada | `97 / 128 B` (`75,8%`) | `31 B` livres em hardware; `15 B` abaixo do teto interno de `112 B` |
| Kernel visível | `54 / 76` ciclos (`22` folga) | Inalterado |
| VBLANK 2P pior (`2p_high_x_2missiles`) | `4566` ciclos (margem `+298`) | `PositionPlayers` inicia no ciclo `587` (`21` ciclos abaixo da fronteira de scanline `608`) |
| VBLANK 1P decisão IA (M0 voando, P0 mov.) | `~3809..3917` ciclos | Margem `+947..+1055` ciclos (`PredictBallY`: `17..60` ciclos) |
| Overscan | `4` loops (`439` ciclos pré-loop) | Janela `(380, 456]`; `17` ciclos de folga abaixo de `K+456` |
| Scanlines por quadro | `262 / 262` NTSC (`19912` ciclos) | Exato |

---

## 2. Divisão em Cinco Zonas de Contato no Paddle

A métrica de contato permanece inalterada: `u = clamp((ball_y + 1) - paddle_y, 0, 18)` (`19` valores inteiros com centro exato em `u = 9` e simetria `u <-> 18 - u`). Vale notar que `u = 0` (`ball_y = paddle_y - 1`) e `u = 18` (`ball_y = paddle_y + 17`) são contatos rasantes de apenas 1 linha.

| Partição | Ext. Sup. | Sup. Int. | Centro | Inf. Int. | Ext. Inf. | Larguras | Avaliação para o Joystick do Atari 2600 (`1,5` sl/f) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **`3/4/5/4/3` (Recomendada)** | `0..2` | `3..6` | `7..11` | `12..15` | `16..18` | `3, 4, 5, 4, 3` | Simetria exata (`9±2`, `9±6`, `9±9`); extremidades (`1` rasante + `2` linhas cheias, `15,8%` cada) premiam mira intencional na ponta sem disparar por acidente; preserva centro de `5` linhas (`26,3%`) e diagonais intermediárias de `4` linhas (`21,1%`). |
| `4/3/5/3/4` | `0..3` | `4..6` | `7..11` | `12..14` | `15..18` | `4, 3, 5, 3, 4` | Extremidades mais fáceis de acertar (`21,1%`), mas encolhe as diagonais intermediárias para `3` linhas (menores que o extremo). Boa alternativa de ajuste fino se o playtest pedir pontas mais largas. |
| `2/4/7/4/2` | `0..1` | `2..5` | `6..12` | `13..16` | `17..18` | `2, 4, 7, 4, 2` | Mantém centro de `7` linhas, mas `0..1` (`1` rasante + `1` linha cheia, `10,5%`) é menor que um passo de `2` scanlines do paddle — na prática vira rebatida acidental. |
| `4/4/3/4/4` | `0..3` | `4..7` | `8..10` | `11..14` | `15..18` | `4, 4, 3, 4, 4` | Reduz o centro para apenas `3` linhas (`15,8%`), dificultando jogadas quase horizontais intencionais. |

**Recomendação:** Adotar **`3 / 4 / 5 / 4 / 3`** (`0..2`, `3..6`, `7..11`, `12..15`, `16..18`), mantendo `PLAYER_HEIGHT = 18` e a geometria de colisão inalteradas.

---

## 3. Análise das Inclinações Extremas (`1,5:1`, `2:1`, `3:1`)

Preservando Centro = `0,25:1` (`SLOPE_FLAT`) e Intermediárias = `1,00:1` (`SLOPE_DIAG`), avaliamos as três candidatas nas cinco faixas de aceleração horizontal (`ball_hits = 0..12`):

### Velocidade Vertical (`vy` em scanlines/frame) por Faixa

| Faixa (`ball_hits`) | `vx` (px/f) | `SLOPE_DIAG` (`1,0:1`) | **`1,5:1`** | **`2,0:1`** | **`3,0:1`** |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nível 0 (`0..2`) | `1,00` | `1,00` (`1`) | **`1,50` (`1..2`)** | `2,00` (`2`) | `3,00` (`3`) |
| Nível 1 (`3..5`) | `1,25` | `1,25` (`1..2`) | **`1,875` (`1..3`)** | `2,50` (`2..4`) | `3,75` (`3..6`) |
| Nível 2 (`6..8`) | `1,50` | `1,50` (`1..2`) | **`2,25` (`2..3`)** | `3,00` (`2..4`) | `4,50` (`3..6`) |
| Nível 3 (`9..11`) | `1,75` | `1,75` (`1..2`) | **`2,625` (`2..3`)** | `3,50` (`2..4`) | `5,25` (`3..6`) |
| Nível 4 (`12+`) | `2,00` | `2,00` (`2`) | **`3,00` (`3`)** | `4,00` (`4`) | `6,00` (`6`) |

### Verificações Físicas e de Hardware

1. **Risco de atravessar o paddle (tunneling):** Os paddles têm `4` px de largura útil (`2` frames de sobreposição mesmo a `vx = 2,00`) e `18` linhas de altura (`19` linhas de contato). Nenhuma das candidatas (`<= 3`, `<= 4` ou `<= 6` sl/f) atravessa o corpo do paddle, mas os saltos de `6` scanlines em `3:1` prejudicam o contato rasante nas pontas.
2. **Reflexão nas paredes em `UpdateBall`:** O código atual (`src/main.asm:1026-1061`) assume exclusivamente `step_y ∈ {1, 2}` (`CPX #1; ADC #1` e `SBC #1`/`#2`). Qualquer inclinação extrema exige generalizar o deslocamento vertical para `step_y` em `A`/`tempCount` (`1..3`, `1..4` ou `1..6`):
   - Parede inferior: `y_new = ball_y + step_y` (máx. `183 + 6 = 189 < 255`, sem overflow de 8 bits); se `y_new > 183`, espelha `y_ref = 366 - y_new` (`177..182`) e inverte `ball_dy = DIR_UP`.
   - Parede superior: `ball_y - step_y`; se `Carry = 0` (empréstimo), espelha `y_ref = (A EOR #$FF) + 1 = step_y - ball_y` (`1..6`) e inverte `ball_dy = DIR_DOWN`.
   - **Múltiplas reflexões em um único frame:** Impossíveis (`step_y <= 6 << BALL_Y_MAX = 183`).
3. **Cálculo exato de `step_y` com zero RAM e zero tabelas:**
   - **`1,5:1`:** Se `step_x == 2` (`X = 1`), `step_y = 3` (exato `1,5 * 2`); se `step_x == 1` (`X = 0`), soma `$80` ao `ball_suby` já existente -> `step_y = 1 + Carry` (`1` ou `2`, razão exata `1,50:1` nas 5 faixas!).
   - **`2,0:1`:** `step_y = step_x << 1` (`2` ou `4`, exato `2,00:1`).
   - **`3,0:1`:** `step_y = step_x * 3` (`3` ou `6`, exato `3,00:1`).
4. **Legibilidade visual (`BALL_HEIGHT = 2` scanlines a 60 Hz):**
   - `1,5:1` (`step_y <= 3`): no máximo `1` scanline de lacuna na velocidade máxima -> trajetória fluida e clara.
   - `2,0:1` (`step_y <= 4`): lacuna de `2` scanlines na velocidade máxima -> rápido e agressivo, ainda legível.
   - `3,0:1` (`step_y <= 6`): lacuna de `4` scanlines (`2x` a altura da bola) já a partir de `hits = 3` -> visual picotado/estroboscópico e confuso.

---

## 4. Jogadas Usando as Paredes (Horizontal vs. Vertical)

- As paredes superior (`y = 0`) e inferior (`y = 183`) **invertem apenas `ball_dy`** (sentido vertical); **nunca invertem `ball_dx`** (a bola continua avançando para o lado do adversário).
- Na travessia P0 -> P1 (`Δx = 118` px, altura `183` sl):
  - `1,0:1` (`Δy = 118`): só toca a parede quando disparada na metade próxima daquela parede.
  - **`1,5:1` (`Δy = 177 < 183`)**: **`96,7%`** das rebatidas extremas usam intencionalmente uma parede antes de chegar ao adversário, com **`0,0%` de duplas reflexões**!
  - `2,0:1` (`Δy = 236`): `70,7%` com 1 reflexão + `29,3%` com 2 reflexões.
  - `3,0:1` (`Δy = 354`): `92,8%` com 2+ reflexões (efeito pinball).
- **Conclusão:** As jogadas estratégicas de tabela estilo Pong são obtidas **apenas com ângulos mais inclinados (`1,5:1` ideal)**, sem alterar regras nem introduzir mecânicas artificiais nas paredes.

---

## 5. Impacto na IA da Rodada 18B (`PredictBallY`)

### Falha Crítica se `PredictBallY` Não For Atualizada

Em `src/main.asm:1568-1571`, `PredictBallY` testa `LDY ball_slope; BEQ .predDyReady` e envia *qualquer* valor não zero para `LSR; LSR` (`0,25:1`). Sem atualizar `PredictBallY`, `SLOPE_STEEP = 2` seria previsto como `0,25:1`, derrubando drasticamente a defesa da IA:
- `1,5:1`: `79,5%` -> **`43,2%`**
- `2,0:1`: `71,1%` -> **`11,8%`**
- `3,0:1`: `79,8%` -> **`16,7%`**

### Atualização de `PredictBallY` Mantendo `AI_PREDICT_X_MIN = 72` (`dx_max = 66` px)

| Inclinação | `dy_max` em `x = 72` | Reflexões máx. (`x >= 72`) | Fórmula de reflexão única `(A EOR #$FF) + 111` | Custo extra em `PredictBallY` |
| --- | ---: | ---: | --- | --- |
| **`1,5:1`** | **`99` (`< 183`)** | **1** (mesmo desde `x=20`: `177 < 183`!) | **100% exata (erro `<= 1` sl)** | **`+12 B` / `+10 c`** (`dx + (dx >> 1)`) |
| `2,0:1` | `132` (`< 183`) | 1 (quebra se `X_MIN < 46`!) | Exata em `x >= 72` (erro `<= 2` sl) | `+8 B` / `+6 c` (`ASL`) |
| `3,0:1` | **`198` (`> 183`)** | **2** | **QUEBRA (erro de `33` sl; sai de `[0,183]`)** | `+35..50 B` / `+30..50 c` (exige loop multi-reflexão) |

Com `1,5:1`, `PredictBallY` continua fechada para reflexão única (`~70 B` no total), cabe inteiramente na página `$F500..$F5FF` sem nenhum page crossing e preserva `AI_PREDICT_X_MIN = 72`.

---

## 6. Limites Técnicos e Riscos de Alinhamento

1. **RAM (`97 / 128 B`):** **`+0 B` de RAM!** `ball_slope` já suporta `0, 1, 2` (`SLOPE_DIAG`, `SLOPE_FLAT`, `SLOPE_STEEP`) e `1,5:1` reutiliza `ball_suby`.
2. **Overscan (`ApplyBallRebound` em `$F500`):** Adicionar `zoneSlopeTbl` (`19 B`) substitui o desvio `LDA #SLOPE_DIAG / #SLOPE_FLAT` por `LDA zoneSlopeTbl,X` (`+16 B` líquidos em `$F5xx`, **`+2` ciclos** -> pior caso `SCORE_KO + rebound` vai de `K+439` para `K+441 <= K+456`, mantendo `15` ciclos de folga e `OVERSCAN_LOOP_COUNT = 4` inalterado!).
3. **Alinhamentos de ROM (`$F500`, `$F600`, `$FA00`):**
   - Página `$F500` (`ApplyBallRebound` + `zoneTbl` + `zoneSlopeTbl` + `PredictBallY` atualizada): `112 + 19 + 19 + 70 = 220 B <= 256 B` (**cabe inteira em `$F500..$F5FF` com `36 B` livres**, zero page crossings!).
   - **Atenção crítica antes de `$F500`:** Restam apenas **`16 B`** de folga entre `newActiveTbl` (`$F4E0..$F4EF`) e `ApplyBallRebound` (`$F500`). Generalizar `UpdateBall` (`~+30..40 B`) apresenta duas escolhas limpas:
     - **Opção 1 (`+0 B` ROM):** Mover o helper de passo vertical de `UpdateBall` (`ComputeBallStepY`) via `JSR` para os **`123 B` livres** após `PosObject` (`$F985..$FA00`), mantendo a ROM em exatos **`2576 / 4096 B` (`+0 B`)**.
     - **Opção 2 (`+256 B` ROM):** Manter `UpdateBall` contígua e deixar `ApplyBallRebound` avançar para `$F600` (`2832 / 4096 B`, `69,1%`, ainda com `1264 B` livres).
4. **VBLANK 2P (`4566` ciclos, margem `+298`):** O caminho `SLOPE_DIAG` adiciona `0` ciclos; o caminho `SLOPE_STEEP` adiciona `~12..20` ciclos antes de `PositionPlayers` (`587` vs fronteira `608` -> `+0` ciclos se `<= 21 c`, ou no pior caso `+76 c` com `+222` ciclos de margem, mantendo rigorosamente `262` scanlines).

---

## 7. Experimentos Reprodutíveis de Jogabilidade (`study_19a.py`)

### Matriz de Disparos Extremos (`264` disparos/candidata: `hits ∈ {0,6,9,12}`, `P1Y ∈ {10,83,156}`, `11` alturas)

| Candidata | Distribuição de Reflexões (`0 / 1 / 2+`) | Fisicamente Impossíveis (`1,5` sl/f) | Defesas da IA Atualizada (Possíveis) | Falhas Evitáveis da IA | IA Centralizada (`hits=0..12`, `0` imp.) |
| --- | --- | ---: | ---: | ---: | ---: |
| **`1,5:1`** | **`3,3% / 96,7% / 0,0%`** | `35/264` (`13,3%`) | **`182/229` (`79,5%`)** (`100%` em `hits=0`, `~70%` em `hits=3..12`) | `47` (`20,5%`) | **`55/88` (`62,5%`)** |
| `2,0:1` | `0,0% / 70,7% / 29,3%` | `36/264` (`13,6%`) | `162/228` (`71,1%`) (`71%` já em `hits=0`) | `66` (`28,9%`) | `43/88` (`48,9%`) |
| `3,0:1` | `0,0% / 7,2% / 92,8%` | `31/264` (`11,7%`) | `186/233` (`79,8%`) (exige loop multi-reflexão) | `47` (`20,2%`) | `66/88` (`75,0%`) |

### Rallies Multi-Rebatida (`36` rallies, P0 mirando mistura extremo/intermediário/centro vs IA `x >= 72`)

| Configuração | Vitórias P0 | Vitórias P1 | Média de Rebatidas | Rallies Curtos (`<= 3` hits) | Avaliação |
| --- | ---: | ---: | ---: | ---: | --- |
| Baseline 3 zonas (`1,0:1`) | `19/36` (`52,8%`) | `15` | `10,4` | `0/36` (`0%`) | Equilibrado, menos jogadas de tabela |
| **5 zonas `3/4/5/4/3` (`1,5:1`)** | `32/36` (`88,9%`*) | `3` | **`7,4`** | **`5/36` (`13,9%`)** | **Rallies saudáveis, tabelas limpas de 1 quique** |
| 5 zonas `3/4/5/4/3` (`2,0:1`) | `33/36` (`91,7%`*) | `3` | `5,3` | **`17/36` (`47,2%`)** | **Excesso de pontos rápidos em `<= 3` rebatidas** |
| 5 zonas `3/4/5/4/3` (`3,0:1`) | `26/36` (`72,2%`*) | `10` | `7,2` | `8/36` (`22,2%`) | Pinball com duplas reflexões + visual picotado (`6` sl/f) |

*\*Nota: o bot P0 simulado possui reação de 0 frames e precisão perfeita de 100% nas bordas de 3 linhas (`u=1/17`). Para um jogador humano no joystick do Atari, acertar as extremidades de 3 linhas envolve risco real de errar a bola (alta recompensa com risco proporcional), tornando as partidas reais muito mais equilibradas.*

---

## 8. Recomendação Técnica para a Rodada 19B

**Adotar a divisão de 5 zonas `3 / 4 / 5 / 4 / 3` (`0..2`, `3..6`, `7..11`, `12..15`, `16..18`) com inclinação extrema `SLOPE_STEEP = 2` (`1,5:1`) e atualização de `PredictBallY` para reflexão única.**

### Especificação e Pseudocódigo

- **Constantes (`src/constants.inc`):** `SLOPE_STEEP = 2` (`1,5:1`), `ZONE_EXT_TOP_MAX = 2`, `ZONE_MID_TOP_MAX = 6`, `ZONE_CENTER_MAX = 11`, `ZONE_MID_BOT_MAX = 15`.
- **Tabelas (`src/main.asm`, página `$F5xx`):**
  - `zoneTbl` (19 B): `DIR_UP` × 7 (`0..6`), `0` × 5 (`7..11`), `DIR_DOWN` × 7 (`12..18`).
  - `zoneSlopeTbl` (19 B): `SLOPE_STEEP` × 3 (`0..2`), `SLOPE_DIAG` × 4 (`3..6`), `SLOPE_FLAT` × 5 (`7..11`), `SLOPE_DIAG` × 4 (`12..15`), `SLOPE_STEEP` × 3 (`16..18`).
- **Rotinas afetadas:** `ApplyBallRebound` (`+2` ciclos, `+16 B`), `UpdateBall` (generalização de `step_y ∈ {1, 2, 3}` + reflexão espelhada), `PredictBallY` (`+12 B`, `+10` ciclos para `SLOPE_STEEP`: `dy = dx + (dx >> 1)`). Zero alterações em `KernelLoop`, `Position*`, `BuildEvents`, `UpdatePlayers`, `UpdateMissiles` ou `OVERSCAN_LOOP_COUNT = 4`.

```text
ApplyBallRebound (em rebatida válida, u em 0..18):
    ball_suby = 0
    se zoneTbl[u] != 0: ball_dy = zoneTbl[u]
    ball_slope = zoneSlopeTbl[u]            ; 0=DIAG, 1=FLAT, 2=STEEP

UpdateBall (passo vertical, X = carry_x em {0,1}, Y = ball_hits limitado):
    se ball_slope == SLOPE_DIAG:
        step_y = 1 + X                      ; 1 ou 2 (exato 1,00:1)
    senão se ball_slope == SLOPE_FLAT:
        ball_suby += ballFracFlatTbl[Y]
        se Carry == 0: retornar
        step_y = 1                          ; exato 0,25:1
    senão:                                  ; SLOPE_STEEP (1,50:1)
        se X == 1:
            step_y = 3                      ; exato 1,5 * 2
        senão:
            ball_suby += $80
            step_y = 1 + Carry              ; 1 ou 2 (exato 1,5 * 1)
    aplicar step_y com reflexão espelhada exata em BALL_Y_MIN (0) e BALL_Y_MAX (183)

PredictBallY (quando ball_dx == DIR_RIGHT e ball_x >= 72):
    dx = max(0, 138 - ball_x)
    se ball_slope == SLOPE_DIAG:   dy = dx
    senão se ball_slope == SLOPE_FLAT: dy = dx >> 2
    senão:                         dy = dx + (dx >> 1)   ; máx 99 < 183 (1 reflexão!)
    projetar e refletir em 0 / 183 (mesma fórmula mod-256)
```

### Estratégia de Testes e Critérios de Sucesso para a Rodada 19B

- **Testes (`tests/test_extreme_rebounds.py`):** mapeamento completo de `u = 0..18` em P0 e P1 com simetria exata; taxas verticais exatas `1,50:1` nas 5 faixas de velocidade (`1,50, 1,875, 2,25, 2,625, 3,00`); reflexão espelhada exata para `step_y = 3` em `y = 0, 1, 2` e `y = 181, 182, 183`; grade direta de `PredictBallY` para `SLOPE_STEEP` (erro `<= 1` sl vs `UpdateBall`); verificação de Overscan (`<= K+456` em `SCORE_KO + rebound`); estresse de 262 scanlines em 1P/2P/DUEL/SCORE; ausência de tunneling em todas as velocidades e zonas.
- **Limites rígidos:** `ROM <= 4096 B` (`2576 B` usando folga `$F985`, ou `2832 B` inline), `RAM == 97 / 128 B` (`+0 B`), `Kernel == 54/76`, `Overscan == 4` loops (`<= 445` c), `Frame == 262` scanlines (`19912` c).
