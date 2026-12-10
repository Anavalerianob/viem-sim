"""Verificação exaustiva da FSM do modelo de decisão (seção 4.4 da monografia).

Explora todos os estados alcançáveis do sistema FSM + fila + controlador semafórico,
com tempo discreto de 1 s, e confere as propriedades P1 a P4 do capítulo 5.

Uso: python verificar_fsm.py            (variante do texto, com falhas)
     python verificar_fsm.py --variante diagrama-imediato
"""
import argparse
from collections import deque

# Parâmetros da instância simulada (seção 5.2.1)
VERDE, AMARELO, VERMELHO = 30, 4, 2
CICLO = 2 * (VERDE + AMARELO + VERMELHO)        # 72 s
PREEMP_MAX = 60
FILA_MAX = 3
INTERVALO_MIN = CICLO                            # ciclo normal mínimo entre preempções (seção 4.4.1)
NS, LO = 0, 1                                    # as duas fases conflitantes

G, Y, R = 'G', 'Y', 'R'


def luzes_ciclo(pos):
    """Cores (NS, LO) do programa fixo na posição pos do ciclo."""
    fase, t = divmod(pos, VERDE + AMARELO + VERMELHO)
    cor = G if t < VERDE else (Y if t < VERDE + AMARELO else R)
    return (cor, R) if fase == NS else (R, cor)


def luzes(s):
    est, pos, d, t = s[0], s[1], s[2], s[3]
    if est == 'OCIOSO':
        return luzes_ciclo(pos)
    if est in ('EV_PRE', 'EV_POS', 'CTRL'):
        # d guarda a fase que estava verde (ou amarela) quando o entreverde começou; -1 se nenhuma
        if t < AMARELO and d >= 0:
            return (Y, R) if d == NS else (R, Y)
        return (R, R)
    if est == 'PREEMP':
        return (G, R) if d == NS else (R, G)
    raise ValueError(est)


def fase_ativa(pos):
    """Fase com verde ou amarelo no ciclo normal, ou -1 no vermelho geral."""
    c = luzes_ciclo(pos)
    if c[0] in (G, Y):
        return NS
    if c[1] in (G, Y):
        return LO
    return -1


# Estado: (est, pos, d, t, alvo, fila, falha, lib)
#   est   OCIOSO, EV_PRE, PREEMP, EV_POS, CTRL (transição feita pelo controlador após queda do relé)
#   pos   posição no ciclo fixo (só usada em OCIOSO)
#   d     fase em verde (PREEMP) ou fase que entra em amarelo (entreverdes)
#   t     tempo decorrido no estado; em OCIOSO, segundos de ciclo normal desde a última preempção
#   alvo  fase da viatura atendida (EV_PRE)
#   fila  tupla de fases pendentes
#   falha True se o ViEm_Servidor está travado (aguardando watchdog/relé)
#   lib   True quando o intervalo mínimo de ciclo normal desde a última preempção já foi cumprido
INICIAL = ('OCIOSO', 0, -1, 0, -1, (), False, True)
COM_INTERVALO = True
RETOMADA = 'seguinte'      # regra 4: ciclo retomado pela fase seguinte à preemptada ('primeira' = regra antiga)
ENTREVERDE_EV_PRE = AMARELO + VERMELHO   # encurtar em 1 s é a contraprova da P1


def pos_retomada(fase_preemptada):
    """Posição do ciclo em que o controlador retoma depois da preempção (regra 4 da seção 4.4.1).
    A aproximação que ficou fechada acumulou fila e recebe o verde primeiro."""
    if RETOMADA == 'primeira' or fase_preemptada < 0:
        return 0
    seguinte = 1 - fase_preemptada
    return seguinte * (VERDE + AMARELO + VERMELHO)


def iniciar_atendimento(pos, alvo, fila):
    """Regras 1 e 2 da seção 4.4: OCIOSO -> EV_PRE, ou direto para PREEMP se a fase já está verde."""
    if luzes_ciclo(pos)[alvo] == G:
        return ('PREEMP', 0, alvo, 0, -1, fila, False, False)
    return ('EV_PRE', 0, fase_ativa(pos), 0, alvo, fila, False, False)


CONTROLADOR_FAZ_ENTREVERDE = True


def sucessores(s, variante, com_falhas):
    """Lista de (evento, próximo estado). Cada passo é 1 s com no máximo um evento externo."""
    est, pos, d, t, alvo, fila, falha, lib = s
    out = []

    if falha:
        # ViEm_Servidor travado: o relé NA abre (perda de energia) ou o watchdog reinicia o ESP32.
        # Nos dois casos o modo prioritário cai e o controlador faz o próprio entreverde.
        if est == 'OCIOSO':
            # relé já aberto: o controlador segue o ciclo fixo, só a fila se perde no reinício
            # depois do reinício a FSM volta a contar o intervalo mínimo
            out.append(('rele_abre', ('OCIOSO', (pos + 1) % CICLO, -1, 0, -1, (), False, False)))
            return out
        if not CONTROLADOR_FAZ_ENTREVERDE:
            # premissa removida: o controlador volta ao ciclo sem entreverde próprio
            out.append(('rele_abre', ('OCIOSO', 0, -1, 0, -1, (), False, False)))
            return out
        cores = luzes(s)
        verde = NS if cores[NS] != R else (LO if cores[LO] != R else -1)
        out.append(('rele_abre', ('CTRL', 0, verde, 0, -1, (), False, False)))
        return out

    # avanço do tempo, sem evento externo
    if est == 'OCIOSO':
        if fila and lib:
            out.append(('desenfileira', iniciar_atendimento(pos, fila[0], fila[1:])))
        else:
            npos = (pos + 1) % CICLO
            # o intervalo é contado em segundos, não pela posição do ciclo, porque a retomada pode
            # começar no meio do ciclo; depois de cumprido, o contador volta a 0 para não multiplicar estados
            nt = 0 if lib else t + 1
            nlib = lib or nt >= INTERVALO_MIN or not COM_INTERVALO
            out.append(('tick', ('OCIOSO', npos, -1, 0 if nlib else nt, -1, fila, False, nlib)))
    elif est == 'EV_PRE':
        if t + 1 >= ENTREVERDE_EV_PRE:
            out.append(('fim_entreverde', ('PREEMP', 0, alvo, 0, -1, fila, False, False)))
        else:
            out.append(('tick', ('EV_PRE', 0, d, t + 1, alvo, fila, False, False)))
    elif est == 'PREEMP':
        if t + 1 >= PREEMP_MAX:
            out.append(('timeout', ('EV_POS', 0, d, 0, -1, fila, False, False)))
        else:
            out.append(('tick', ('PREEMP', 0, d, t + 1, -1, fila, False, False)))  # inclui perda de sinal
        out.append(('passagem', ('EV_POS', 0, d, 0, -1, fila, False, False)))
    elif est == 'EV_POS':
        fim = t + 1 >= AMARELO + VERMELHO
        if variante == 'diagrama-imediato' and fila:
            # leitura literal da seta tracejada da figura: EV_POS -> PREEMP com fila não vazia
            out.append(('fila_nao_vazia', ('PREEMP', 0, fila[0], 0, -1, fila[1:], False, False)))
        if fim:
            if variante == 'diagrama-apos-timer' and fila:
                out.append(('fila_nao_vazia', ('PREEMP', 0, fila[0], 0, -1, fila[1:], False, False)))
            else:
                # regra 4: retorno ao ciclo normal pela fase seguinte à preemptada
                out.append(('fim_entreverde', ('OCIOSO', pos_retomada(d), -1, 0, -1, fila, False, not COM_INTERVALO)))
        else:
            out.append(('tick', ('EV_POS', 0, d, t + 1, -1, fila, False, False)))
    elif est == 'CTRL':
        if t + 1 >= AMARELO + VERMELHO:
            # o controlador retoma pela fase seguinte à que estava aberta quando o relé abriu (mesma regra 4)
            out.append(('fim_entreverde', ('OCIOSO', pos_retomada(d), -1, 0, -1, (), False, not COM_INTERVALO)))
        else:
            out.append(('tick', ('CTRL', 0, d, t + 1, -1, (), False, False)))

    # pacote autenticado chegando (camada de detecção entrega Pedido)
    for fase in (NS, LO):
        if est == 'OCIOSO' and not fila and lib:
            out.append((f'pedido_{fase}', iniciar_atendimento(pos, fase, ())))
        elif est in ('OCIOSO', 'EV_PRE', 'PREEMP', 'EV_POS') and len(fila) < FILA_MAX:
            # fora de OCIOSO, ou em OCIOSO durante o intervalo mínimo, o pedido aguarda na fila
            out.append((f'pedido_{fase}', (est, pos, d, t, alvo, fila + (fase,), False, lib)))
        # fila cheia ou estado CTRL: pedido descartado, estado não muda

    # pacote com HMAC ou nonce inválido: descartado sem efeito (P4)
    out.append(('pacote_invalido', s))

    if com_falhas and est != 'CTRL':
        out.append(('trava', (est, pos, d, t, alvo, fila, True, lib)))
    return out


def explorar(variante, com_falhas):
    vistos = {INICIAL: None}
    arestas = {}
    fila_bfs = deque([INICIAL])
    while fila_bfs:
        s = fila_bfs.popleft()
        arestas[s] = sucessores(s, variante, com_falhas)
        for ev, n in arestas[s]:
            if n not in vistos:
                vistos[n] = (s, ev)
                fila_bfs.append(n)
    return vistos, arestas


def caminho(vistos, s):
    passos = []
    while vistos[s] is not None:
        ant, ev = vistos[s]
        passos.append((ev, s))
        s = ant
    return list(reversed(passos))


def checar_p1(vistos, arestas):
    """Entreverde: uma fase só ganha verde se a fase conflitante teve amarelo completo
    seguido de vermelho geral completo. Verificado com um monitor sobre todos os caminhos."""
    # monitor: (ultima_fase_verde, amarelo_cumprido, vermelho_geral_cumprido)
    ini = (INICIAL, (NS, AMARELO, VERMELHO))
    vistos_m = {ini}
    q = deque([ini])
    while q:
        s, (ult, ya, ra) = q.popleft()
        for ev, n in arestas[s]:
            ln = luzes(n)
            u, a, r = ult, ya, ra
            for fase in (NS, LO):
                if ln[fase] == G and luzes(s)[fase] != G:
                    if u != fase and u >= 0 and not (a >= AMARELO and r >= VERMELHO):
                        return False, (s, ev, n, (u, a, r))
                    u, a, r = fase, 0, 0
            if ln == (R, R):
                r = min(r + 1, VERMELHO)
            elif Y in ln:
                a, r = min(a + 1, AMARELO), 0
            m = (n, (u, a, r))
            if m not in vistos_m:
                vistos_m.add(m)
                q.append(m)
    return True, len(vistos_m)


def checar_p2(arestas):
    """Retorno ao ciclo normal: sem novos pedidos e sem novas falhas, todo estado
    alcança OCIOSO com fila vazia, sem ciclo que evite esse alvo. Devolve o pior caso em s."""
    proibidos = ('pedido_', 'trava')
    alvo = lambda s: s[0] == 'OCIOSO' and not s[5] and not s[6]
    memo = {}

    def pior(s, pilha):
        if alvo(s):
            return 0
        if s in memo:
            return memo[s]
        if s in pilha:
            raise RuntimeError(f'ciclo sem retorno ao ciclo normal em {s}')
        pilha.add(s)
        prox = [(ev, n) for ev, n in arestas[s] if not ev.startswith(proibidos) and ev != 'pacote_invalido']
        if not prox:
            raise RuntimeError(f'deadlock em {s}')
        v = max((0 if ev.startswith(INSTANTANEOS) else 1) + pior(n, pilha) for ev, n in prox)
        pilha.discard(s)
        memo[s] = v
        return v

    import sys
    sys.setrecursionlimit(100_000)
    return max(pior(s, set()) for s in arestas)


INSTANTANEOS = ('pedido_', 'pacote_invalido', 'trava', 'desenfileira', 'fila_nao_vazia')


def checar_p2a(arestas):
    """P2, parte 1: toda preempção termina em tempo limitado, quaisquer que sejam os pedidos
    e as falhas que chegarem no meio. Mede o maior tempo (em s) de um estado fora de OCIOSO até OCIOSO.
    Eventos instantâneos não contam tempo; laços sobre o mesmo estado são ignorados."""
    import sys
    sys.setrecursionlimit(100_000)
    memo = {}

    def pior(s, pilha):
        if s[0] == 'OCIOSO' and not s[6]:
            return 0
        if s in memo:
            return memo[s]
        if s in pilha:
            raise RuntimeError(f'preempção sem fim possível a partir de {s}')
        pilha.add(s)
        v = 0
        for ev, n in arestas[s]:
            if n == s:
                continue
            custo = 0 if ev.startswith(INSTANTANEOS) else 1
            v = max(v, custo + pior(n, pilha))
        pilha.discard(s)
        memo[s] = v
        return v

    return max(pior(s, set()) for s in arestas if s[0] != 'OCIOSO')


def checar_p2c(arestas):
    """P2, parte 3: entre o fim de uma preempção (volta a OCIOSO) e o início da seguinte
    há pelo menos INTERVALO_MIN segundos de ciclo normal. Monitor sobre todos os caminhos."""
    ini = (INICIAL, INTERVALO_MIN)
    vistos = {ini}
    q = deque([ini])
    while q:
        s, cont = q.popleft()
        for ev, n in arestas[s]:
            c = cont
            if s[0] != 'OCIOSO' and n[0] == 'OCIOSO':
                c = 0                                   # preempção (ou queda do relé) terminou
            elif s[0] == 'OCIOSO' and n[0] == 'OCIOSO' and not ev.startswith(INSTANTANEOS):
                c = min(c + 1, INTERVALO_MIN)
            if s[0] == 'OCIOSO' and n[0] in ('EV_PRE', 'PREEMP') and c < INTERVALO_MIN:
                return False, (s, ev, n, c)
            m = (n, c)
            if m not in vistos:
                vistos.add(m)
                q.append(m)
    return True, len(vistos)


def checar_p3(arestas):
    """Exclusão mútua: nunca há verde ou amarelo em duas fases conflitantes ao mesmo tempo,
    e só existe uma fase atendida por vez (garantido pela forma do estado)."""
    for s in arestas:
        ns, lo = luzes(s)
        if ns != R and lo != R:
            return False, s
    return True, None


def checar_p4(arestas):
    """Autenticação: nenhuma transição que inicia ou altera preempção ocorre com pacote inválido."""
    for s, lst in arestas.items():
        for ev, n in lst:
            if ev == 'pacote_invalido' and n != s:
                return False, (s, n)
    return True, None


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--variante', default='texto',
                   choices=['texto', 'diagrama-apos-timer', 'diagrama-imediato'])
    p.add_argument('--sem-falhas', action='store_true')
    p.add_argument('--controlador-sem-entreverde', action='store_true')
    p.add_argument('--retomada-primeira', action='store_true',
                   help='regra antiga: ciclo retomado pela primeira fase depois da preempção')
    p.add_argument('--sem-intervalo', action='store_true',
                   help='remove o intervalo mínimo entre preempções (contraprova da P2, parte 3)')
    p.add_argument('--entreverde-curto', action='store_true',
                   help='encerra EV_PRÉ 1 s antes do entreverde completo (contraprova da P1)')
    a = p.parse_args()
    CONTROLADOR_FAZ_ENTREVERDE = not a.controlador_sem_entreverde
    COM_INTERVALO = not a.sem_intervalo
    RETOMADA = 'primeira' if a.retomada_primeira else 'seguinte'
    ENTREVERDE_EV_PRE = AMARELO + VERMELHO - (1 if a.entreverde_curto else 0)

    vistos, arestas = explorar(a.variante, not a.sem_falhas)
    n_trans = sum(len(v) for v in arestas.values())
    print(f'variante={a.variante} falhas={not a.sem_falhas} retomada={RETOMADA}')
    print(f'estados alcançáveis: {len(vistos)}  transições: {n_trans}')

    ok, info = checar_p1(vistos, arestas)
    if ok:
        print(f'P1 entreverde: OK ({info} estados do produto com o monitor)')
    else:
        s, ev, n, mon = info
        print(f'P1 entreverde: VIOLADA. evento {ev} leva {s} -> {n}, monitor {mon}')
        for e, st in caminho(vistos, s)[-8:]:
            print('   ', e, st[:4], luzes(st))
    try:
        print(f'P2.1 preempção limitada: OK (no máximo {checar_p2a(arestas)} s fora de OCIOSO)')
    except RuntimeError as e:
        print('P2.1 preempção limitada: VIOLADA.', e)
    try:
        print(f'P2.2 retorno sem novos pedidos: OK (pior caso {checar_p2(arestas)} s até OCIOSO com fila vazia)')
    except RuntimeError as e:
        print('P2.2 retorno sem novos pedidos: VIOLADA.', e)
    ok, info = checar_p2c(arestas)
    print(f'P2.3 intervalo mínimo de {INTERVALO_MIN} s:', 'OK' if ok else f'VIOLADA. {info[1]} após {info[3]} s de ciclo normal')
    ok, s = checar_p3(arestas)
    print('P3 exclusão mútua:', 'OK' if ok else f'VIOLADA em {s}')
    ok, s = checar_p4(arestas)
    print('P4 autenticação:', 'OK' if ok else f'VIOLADA em {s}')
