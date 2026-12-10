"""Pior espera de uma segunda viatura em direção conflitante.

Cenário: uma preempção em andamento e um Pedido da outra fase chegando em qualquer instante dela,
sem falhas e sem outros pedidos. Mede o tempo até a fase da segunda viatura ficar verde,
pela regra de retomada do texto e pela regra antiga.

Uso: python segunda_viatura.py
"""
import functools
import sys

import verificar_fsm as v

sys.setrecursionlimit(200_000)


def tempo(ev):
    return 0 if ev.startswith(v.INSTANTANEOS) else 1


def pior_espera():
    @functools.lru_cache(maxsize=None)
    def ate_verde(s, fase):
        if v.luzes(s)[fase] == v.G:
            return 0
        prox = [tempo(ev) + ate_verde(n, fase) for ev, n in v.sucessores(s, 'texto', False)
                if not ev.startswith('pedido_') and ev != 'pacote_invalido' and n != s]
        return max(prox or [0])

    pior = 0
    for pos in range(v.CICLO):
        for f1 in (v.NS, v.LO):
            ocioso = ('OCIOSO', pos, -1, 0, -1, (), False, True)
            s1 = dict(v.sucessores(ocioso, 'texto', False))[f'pedido_{f1}']   # primeira viatura
            pilha, vistos = [s1], {s1}
            while pilha:
                s = pilha.pop()
                if s[0] == 'OCIOSO':
                    continue
                # a segunda viatura chega neste instante da primeira preempção
                com_segunda = (*s[:5], s[5] + (1 - f1,), False, s[7])
                pior = max(pior, ate_verde(com_segunda, 1 - f1))
                for ev, n in v.sucessores(s, 'texto', False):
                    if not ev.startswith('pedido_') and ev != 'pacote_invalido' and n not in vistos:
                        vistos.add(n)
                        pilha.append(n)
    return pior


if __name__ == '__main__':
    ciclo_fixo = max(next(k for k in range(1, 200) if v.luzes_ciclo((p + k) % v.CICLO)[v.LO] == v.G)
                     for p in range(v.CICLO) if v.luzes_ciclo(p)[v.LO] != v.G)
    print(f'ciclo fixo sem preempção: pior espera {ciclo_fixo} s')
    for regra in ('seguinte', 'primeira'):
        v.RETOMADA = regra
        print(f'retomada pela fase {regra}: pior espera {pior_espera()} s')
