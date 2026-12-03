# Wizard Duel — Backlog e Notas de Evolução Futura

Este documento registra candidatas a evoluções de gameplay e engenharia
identificadas ao longo das rodadas de desenvolvimento. Os itens aqui **não**
constituem requisitos comprometidos; cada proposta deve ser avaliada de forma
independente quanto a ROM/RAM, timing de VBLANK/Overscan e balanceamento antes
de qualquer implementação.

---

## 1. Rebatidas Extremas (Expansão para 5 Zonas de Contato no Paddle)

**Registrado em:** Rodada 17 (Balanceamento da velocidade dos paddles)  
**Status:** Implementado na Rodada 19B (zonas `3/4/5/4/3`, `SLOPE_STEEP = 2` em `1,50:1`; ver [estudo-rebatidas-extremas.md](estudo-rebatidas-extremas.md))

### Motivação

A Rodada 16B introduziu três zonas determinísticas de contato no paddle (`topo`,
`centro`, `base`) com diagonais `~1,00:1` e trajetória quase horizontal
`~0,25:1`. A Rodada 17 equilibrou a mobilidade dos paddles para `1,5`
scanlines/frame, tornando as diagonais padrão alcançáveis sem eliminar o desafio
em velocidades mais altas.

Uma camada tática natural para estudos futuros é permitir que jogadores
habilidosos utilizem intencionalmente as **paredes superior e inferior da
arena** em jogadas com ângulos mais acentuados, semelhantes às rebatidas
estratégicas nas pontas do paddle em Pong.

### Escopo de Estudo Futuro

- Avaliar a expansão da geometria de contato (`u ∈ [0, 18]`) de **3 para 5
  zonas**:
  - Extremidade superior (`u` próximo de `0`) -> diagonal superior mais inclinada
    (ex.: razão vertical/horizontal `> 1,00:1`, como `1,50:1` ou `2,00:1`)
  - Zona intermediária superior -> diagonal superior moderada
  - Centro -> quase horizontal (`SLOPE_FLAT`)
  - Zona intermediária inferior -> diagonal inferior moderada
  - Extremidade inferior (`u` próximo de `18`) -> diagonal inferior mais inclinada
- Avaliar implicações de hardware do Atari 2600:
  - Passos verticais `> 2` scanlines/frame e segurança da reflexão espelhada em
    `BALL_Y_MIN` (`0`) e `BALL_Y_MAX` (`183`).
  - Interação com a aceleração horizontal progressiva (`ball_hits = 0..12`,
    `1,00..2,00 px/frame`), garantindo que rebatidas extremas não atravessem
    paddles ou paredes.
  - Timing de Overscan em `ApplyBallRebound` (janela `(K+380, K+456]`) e
    codificação em `ball_slope` (`0..2` cabe no byte já existente, sem RAM extra).
  - Impacto sobre a superabilidade da IA 1P nas faixas iniciais de velocidade
    (`ball_hits = 0..6`), onde a IA a `1,5` scanlines/frame atualmente defende
    com consistência os disparos padrão de `1,00:1`.
