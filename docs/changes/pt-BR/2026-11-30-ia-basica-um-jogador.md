# Mudança: IA Básica para Um Jogador (Rodada 14)

## Objetivo

Implementar a primeira versão do modo de um jogador (1P) no Wizard Duel, onde P0 é
controlado pelo jogador humano via Joystick 1 e P1 é controlado por uma IA defensiva.

O Wizard Duel continua prioritariamente como um jogo para dois jogadores:
- 2P permanece como o modo padrão com a chave do console em COLOR.
- 1P é a alternativa para jogar contra o computador ativada pela chave B/W.
- A IA funciona em ambos os modos de jogo: DUEL e SCORE.
- Esta rodada foca exclusivamente na seleção 1P/2P e na movimentação defensiva básica.
- Disparos automáticos, esquiva de mísseis e previsão avançada de trajetória da bola ficam fora de escopo.

## Adicionado

- Constante `COLOR_BW_BIT` (`%00001000`, bit 3 de `SWCHB`) e `SWCHB_DEFAULT` em `constants.inc`
- Constantes da IA em `constants.inc`:
  - `AI_DEADZONE = 2` (tolerância de +-2 scanlines ao redor do centro da raquete)
  - `AI_PADDLE_CENTER_OFFSET = 8` (centro da raquete = `P1Y + 8`)
  - `AI_REACTION_MASK = %00000011` (reavalia a decisão a cada 4 frames)
  - `AI_DIR_NONE = 0`, `AI_DIR_UP = 1`, `AI_DIR_DOWN = 2`
- Variáveis no segmento `VARS` em `main.asm`:
  - `ai_timer DS 1` (contador de frames para cadência do atraso de reação)
  - `ai_dir DS 1` (direção retida durante a janela de reação)
- Rotina `UpdateAI`:
  - Avalia a posição vertical da bola em relação ao centro da raquete P1 a cada 4 frames.
  - Acompanha `ball_y` quando a bola viaja para a direita em direção a P1 (`ball_dx == DIR_RIGHT`).
  - Retorna em direção ao centro da arena (`P1_Y_INIT + 8 = 91`) quando a bola se afasta para a esquerda (`ball_dx == DIR_LEFT`).
  - Implementa aritmética de distância não sinalizada (unsigned), eliminando estouro de sinal de 8 bits em toda a arena de 185 scanlines.
  - Aplica zona morta de +-2 scanlines para evitar trepidação (jitter).
  - Respeita rigorosamente os limites `[PLAYER_Y_MIN, PLAYER_Y_MAX]` e a velocidade máxima de 1 scanline por frame.
- Seleção 1P/2P em `UpdatePlayers`:
  - COLOR (bit 3 = 1): P1 lê o Joystick 2 (`JOY2_UP` / `JOY2_DOWN`).
  - B/W (bit 3 = 0): P1 ignora comandos direcionais do Joystick 2 e executa `UpdateAI`.
- Supressão de disparo em 1P em `UpdateMissiles`:
  - Em modo 1P (B/W), a leitura de `INPT5` é mascarada. P1 nunca dispara, nem por comando humano no joystick nem pela IA nesta rodada.
- `ResetRally` limpa `ai_timer` e `ai_dir` para reiniciar a IA limpa a cada rally.
- Suíte `tests/test_ai.py` (16 testes unitários cobrindo seleção de jogadores, rastreamento da IA, zona morta, limites de arena, limites de velocidade, atraso de reação, supressão de tiro e compatibilidade DUEL/SCORE).

## Alterado

- `tests/test_missile_fire.py`: inicialização do `riot[2]` atualizada com o bit COLOR (`0x0B`) nos testes de 2P.
- `tests/test_collision.py`: inicialização do `riot[2]` atualizada com o bit COLOR (`0x0B`) nos testes de 2P.
- `tests/test_memory.py`: asserção de RAM atualizada para 93 bytes ($80-$DC).
- `tests/test_ball.py`: asserção de RAM atualizada para 93 bytes.
- `tests/test_rom.py`: símbolos `UpdateAI`, `ai_timer` e `ai_dir` adicionados à lista de símbolos obrigatórios.
- `tests/test_build.py`: tratado comportamento de pipes do Stella GUI no Windows em `test_rominfo_reports_expected_format`.

## Raciocínio Técnico

### Seleção 1P/2P pela Chave Física COLOR/BW

No console Atari 2600, o bit 3 de `SWCHB` ($0282) é ligado à chave Color/B&W:
- Posição **COLOR**: a chave está aberta e o pull-up mantém o bit 3 em 1.
- Posição **B/W**: a chave conecta ao terra, forçando o bit 3 em 0.

Lendo `swchb_cur & COLOR_BW_BIT` durante o VBLANK:
- Nenhuma variável adicional de modo de jogadores é necessária na RAM; a posição física da chave determina diretamente o comportamento.
- O modo 2P é o padrão natural com a chave em COLOR (como na maioria dos consoles em TVs coloridas).
- O modo 1P entra em ação imediatamente ao deslizar a chave para B/W.
- As cores do jogo não sofrem alteração ao mudar para B/W (não alteramos `COLUP0`, `COLUP1` ou `COLUPF`).

### Aritmética Não Sinalizada na Comparação de Distância

Em um kernel de 185 scanlines, a subtração `ball_y - P1_CENTER` em complemento de dois pode gerar valores de `-174` a `+175`. Inteiros sinalizados de 8 bits cobrem apenas `-128..+127`. Em casos extremos (bola na linha 0 e P1 na linha 166), ocorreria overflow/underflow, transformando um valor negativo em positivo e invertendo o sentido da IA.

Para evitar isso, `UpdateAI` faz comparações não sinalizadas (unsigned):
1. Compara `P1_CENTER` com o alvo usando `CMP`.
2. Se `P1_CENTER > alvo`: o alvo está acima. Calcula distância não sinalizada `P1_CENTER - alvo`.
3. Se `alvo > P1_CENTER`: o alvo está abaixo. Calcula distância não sinalizada `alvo - P1_CENTER`.
4. Se a distância $\le$ `AI_DEADZONE` (2 scanlines): direção `AI_DIR_NONE`.
5. Se a distância $>$ `AI_DEADZONE`: ativa `AI_DIR_UP` ou `AI_DIR_DOWN`.

Isso elimina qualquer possibilidade de erro numérico de sinal.

### Atraso de Reação Humano

Para evitar que a IA seja roboticamente perfeita e acompanhe a bola de forma sobre-humana, `UpdateAI` incrementa `ai_timer` a cada frame e apenas recalcula a decisão de direção quando `ai_timer & AI_REACTION_MASK == 0` (a cada 4 frames, ~66 ms). Nos frames intermediários, ela executa a direção decidida, simulando o tempo de reação de um oponente humano.

## Impacto de Timing

Antes (PR #13 / main):
- Scanlines por frame: 262
- Pior caso do kernel: 54 / 76 ciclos (folga de 22 ciclos)
- Trabalho pior caso VBLANK: 2620 ciclos
- Margem VBLANK: 2244 ciclos
- Laço WSYNC Overscan: 5

Depois (Rodada 14):
- Scanlines por frame: 262 (inalterado)
- Pior caso do kernel: 54 / 76 ciclos (inalterado)
- Trabalho pior caso VBLANK: 2665 ciclos (+45 ciclos no pior caso)
- Margem VBLANK: 2199 ciclos (ampla folga restante)
- Laço WSYNC Overscan: 5 (inalterado)

O kernel visível e o overscan não sofreram nenhuma alteração. Os ~45 ciclos adicionados rodam inteiramente durante o VBLANK.

## Impacto de Memória

Antes:
- ROM usada: 2320 bytes / 4096 (56,6%)
- RAM usada: 91 bytes / 128 (71,1%)

Depois:
- ROM usada: 2576 bytes / 4096 (62,9%, +256 bytes)
- RAM usada: 93 bytes / 128 (72,7%, +2 bytes: `ai_timer`, `ai_dir`)
- RAM livre: 35 bytes (bem abaixo do limite orçamentário de 112 bytes)

## Testes

- 324 testes unitários automatizados executados com sucesso (`python tools/test.py`):
  - 16 novos testes em `tests/test_ai.py` (TODOS PASSAM)
  - Comparação de regressão (`python tools/regression.py`): TODOS OS LIMITES RÍGIDOS PASSAM
  - Limite de ROM <= 4096: PASS (2576 bytes)
  - Limite de RAM <= 128: PASS (93 bytes)
  - Scanlines por frame == 262: PASS

## Limitações Conhecidas

- A IA não dispara mísseis nesta rodada (apenas movimentação defensiva).
- A IA não desvia dos disparos efetuados por P0.
- A IA não prevê ângulos de rebatida nas paredes superior e inferior.

## Próximos Passos Lógicos

- Implementar lógica de disparo ofensivo para a IA (quando alinhada horizontalmente com P0).
- Adicionar heurísticas de esquiva de mísseis.
