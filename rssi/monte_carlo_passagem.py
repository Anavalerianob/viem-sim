"""Monte Carlo da detecção de passagem (seção 4.4.5 da monografia).

A viatura vem pela via Sul a 50 km/h e transmite um pacote por segundo. A preempção começa quando
ela entra na zona de 400 m. A cada pacote, o ViEm_Servidor aplica a regra da seção 4.4.5:
a antena de entrada (Sul) fica pelo menos QUEDA_DB abaixo do seu pico em N_PACOTES pacotes
consecutivos, e no último deles qualquer outra antena supera a de entrada em VANTAGEM_DB.

A regra usa "qualquer outra antena" porque a viatura pode seguir em frente ou virar, de modo que a
antena por onde ela sai não é conhecida de antemão. Três trajetórias são avaliadas: reto (saída pelo
Norte), conversão à esquerda (Oeste) e conversão à direita (Leste).

O canal é o mesmo do monte_carlo_rssi.py (raio direto + raios refletidos com fator K), com duas
diferenças: o sombreamento varia ao longo do percurso, correlacionado entre pacotes, e as antenas
ficam num poste, o que evita distâncias quase nulas quando a viatura passa sob elas.

Resultados por trajetória e fator K: fração de encerramentos prematuros (antes de a viatura cruzar o
centro), atraso do encerramento depois do cruzamento e fração encerrada só pelo temporizador.

A regra tem duas condições: a condição 1 é a queda do RSSI da antena de entrada abaixo do seu
pico (--queda) e a condição 2 é a vantagem de qualquer outra antena sobre a de entrada (--vantagem).
A tabela de encerramento prematuro da monografia compara 6 dB e 3 dB na CONDIÇÃO 2, com a
condição 1 fixa em 6 dB. Cada coluna vem de uma execução.

Uso: python monte_carlo_passagem.py                 (6 dB nas duas, gera resultados/passagem.csv)
     python monte_carlo_passagem.py --vantagem 3    (coluna de 3 dB da tabela)
"""
import argparse
import csv
import os

import numpy as np

from monte_carlo_rssi import (AZIMUTES, NOMES, N_RAIOS, EIRP_DBM, PERDA_CABO_DB,
                              SENSIBILIDADE_DBM, SIGMA_ANTENA_DB, SIGMA_MEDICAO_DB,
                              SIGMA_SOMBRA_DB, DESLOCAMENTO_LATERAL_M, ganho_yagi, perda_db)

rng = np.random.default_rng(2026)

# Regra da seção 4.4.5 (parâmetros iniciais, configuráveis)
QUEDA_DB = 6.0
N_PACOTES = 3
VANTAGEM_DB = 6.0

VELOCIDADE = 50 / 3.6                # m/s
ZONA_M = 400.0
PREEMP_MAX_S = 60.0
ALTURA_POSTE_M = 6.0
DESCORRELACAO_SOMBRA_M = 50.0        # distância em que o sombreamento perde a correlação
ATENUACAO_FORA_DB = 15.0

ENTRADA = NOMES.index('Sul')
OUTRAS = [i for i in range(len(NOMES)) if i != ENTRADA]      # qualquer antena que não a de entrada
AZ_ANT = np.array([AZIMUTES[n] for n in NOMES])

TRAJETORIAS = {'reto': 'Norte', 'esquerda': 'Oeste', 'direita': 'Leste'}


def trajetoria_xy(trajeto, t, t_cross):
    """Posição (x, y) da viatura ao longo do tempo, em metros, com centro na origem.

    Aproxima-se pela via Sul (y negativo, deslocada para a faixa da direita) até o centro em t_cross;
    depois segue reto pelo Norte, ou converte para Oeste ou Leste.
    """
    lat = DESLOCAMENTO_LATERAL_M
    aprox = t <= t_cross
    d = VELOCIDADE * (t - t_cross)                           # distância percorrida após o centro
    x = np.where(aprox, lat, lat)
    y = np.where(aprox, -ZONA_M + VELOCIDADE * t, 0.0)
    if trajeto == 'reto':
        y = np.where(aprox, y, VELOCIDADE * (t - t_cross))   # continua ao Norte, x = lat
    elif trajeto == 'direita':                               # vira para Leste
        x = np.where(aprox, lat, d + lat)
        y = np.where(aprox, y, lat)
    elif trajeto == 'esquerda':                              # vira para Oeste
        x = np.where(aprox, lat, -d - lat)
        y = np.where(aprox, y, lat)
    else:
        raise ValueError(trajeto)
    return x, y


def ensaios(trajeto, k_db, n_testes=5000):
    k = 10 ** (k_db / 10)
    p_los, p_esp = k / (k + 1), 1 / (k + 1)
    n_pac = int(PREEMP_MAX_S) + 1
    t_cross = ZONA_M / VELOCIDADE
    fase = rng.uniform(0, 1, n_testes)
    t = fase[:, None] + np.arange(n_pac)[None, :]
    x, y = trajetoria_xy(trajeto, t, t_cross)
    dist = np.sqrt(x ** 2 + y ** 2 + ALTURA_POSTE_M ** 2)
    az = np.degrees(np.arctan2(y, x))

    rho = np.exp(-VELOCIDADE / DESCORRELACAO_SOMBRA_M)
    sombra = np.empty((n_testes, n_pac))
    sombra[:, 0] = rng.normal(0, SIGMA_SOMBRA_DB, n_testes)
    for i in range(1, n_pac):
        sombra[:, i] = rho * sombra[:, i - 1] + np.sqrt(1 - rho ** 2) * rng.normal(0, SIGMA_SOMBRA_DB, n_testes)
    desvio = rng.normal(0, SIGMA_ANTENA_DB, (n_testes, 1, 4))

    g_los = 10 ** (ganho_yagi(az[..., None] - AZ_ANT, ATENUACAO_FORA_DB) / 10)
    az_raios = rng.uniform(-180, 180, (n_testes, n_pac, N_RAIOS))
    g_raios = 10 ** (ganho_yagi(az_raios[..., None] - AZ_ANT, ATENUACAO_FORA_DB) / 10)
    campo = (np.sqrt(p_los * g_los) * np.exp(1j * rng.uniform(0, 2 * np.pi, (n_testes, n_pac, 1)))
             + (np.sqrt(p_esp / N_RAIOS * g_raios)
                * np.exp(1j * rng.uniform(0, 2 * np.pi, (n_testes, n_pac, N_RAIOS, 4)))).sum(axis=2))
    rssi = (EIRP_DBM - perda_db(dist)[..., None] - PERDA_CABO_DB + 10 * np.log10(np.abs(campo) ** 2)
            + sombra[..., None] + desvio + rng.normal(0, SIGMA_MEDICAO_DB, (n_testes, n_pac, 4)))
    rssi = np.where(rssi >= SENSIBILIDADE_DBM, rssi, -np.inf)

    dist_horiz = np.sqrt(x ** 2 + y ** 2)                    # distância ao centro no plano, por pacote
    t_fim = np.full(n_testes, np.nan)
    dist_fim = np.full(n_testes, np.nan)                     # distância ao centro no instante do encerramento
    pico = np.full(n_testes, -np.inf)
    seguidos = np.zeros(n_testes, int)
    for i in range(n_pac):
        e = rssi[:, i, ENTRADA]
        outras_max = rssi[:, i, OUTRAS].max(axis=1)          # a maior entre as demais antenas
        recebido = np.isfinite(rssi[:, i, :]).any(axis=1)
        ativo = np.isnan(t_fim) & recebido
        pico = np.where(ativo, np.maximum(pico, e), pico)
        abaixo = e <= pico - QUEDA_DB
        seguidos = np.where(ativo, np.where(abaixo, seguidos + 1, 0), seguidos)
        passou = ativo & (seguidos >= N_PACOTES) & (outras_max >= e + VANTAGEM_DB)
        t_fim = np.where(passou, t[:, i], t_fim)
        dist_fim = np.where(passou, dist_horiz[:, i], dist_fim)

    pelo_temporizador = np.isnan(t_fim)
    prematuro = ~pelo_temporizador & (t_fim < t_cross)
    atraso = (t_fim - t_cross)[~pelo_temporizador & ~prematuro]
    dist_prem = dist_fim[prematuro]                          # só nos encerramentos prematuros
    return {
        'prematuro': prematuro.mean(),
        'temporizador': pelo_temporizador.mean(),
        'atraso_mediana': float(np.median(atraso)) if atraso.size else float('nan'),
        'atraso_p90': float(np.percentile(atraso, 90)) if atraso.size else float('nan'),
        'dist_prematuro_mediana': float(np.median(dist_prem)) if dist_prem.size else float('nan'),
    }


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Monte Carlo da detecção de passagem (seção 4.4.5).')
    p.add_argument('--queda', type=float, default=QUEDA_DB,
                   help='queda em dB abaixo do pico exigida na condição 1 (padrão: %(default)s, '
                        'valor adotado na instância; a monografia também reporta 3)')
    p.add_argument('--vantagem', type=float, default=VANTAGEM_DB,
                   help='vantagem em dB de outra antena sobre a de entrada, condição 2 (padrão: %(default)s)')
    p.add_argument('--pacotes', type=int, default=N_PACOTES,
                   help='pacotes consecutivos abaixo do pico (padrão: %(default)s)')
    p.add_argument('--saida', default=None,
                   help='arquivo CSV de saída (padrão: resultados/passagem.csv para a queda de 6 dB '
                        'e resultados/passagem_<queda>db.csv para as demais)')
    a = p.parse_args()

    # os parâmetros da regra são lidos como globais dentro de ensaios()
    QUEDA_DB, VANTAGEM_DB, N_PACOTES = a.queda, a.vantagem, a.pacotes

    saida = a.saida
    if saida is None:
        # a monografia adota 6 dB nas duas condições; a coluna de comparação da tabela de
        # passagem varia a CONDIÇÃO 2 (vantagem de outra antena), não a condição 1
        if QUEDA_DB == 6.0 and VANTAGEM_DB == 6.0:
            saida = 'resultados/passagem.csv'
        elif QUEDA_DB == 6.0:
            saida = f'resultados/passagem_cond2_{VANTAGEM_DB:g}db.csv'
        else:
            saida = f'resultados/passagem_cond1_{QUEDA_DB:g}db.csv'

    os.makedirs(os.path.dirname(saida) or '.', exist_ok=True)
    print(f'queda={QUEDA_DB:g} dB  vantagem={VANTAGEM_DB:g} dB  pacotes={N_PACOTES}  ->  {saida}')
    with open(saida, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['trajetoria', 'k_db', 'queda_db', 'vantagem_db', 'prematuro', 'temporizador',
                    'atraso_mediana_s', 'atraso_p90_s', 'dist_prematuro_mediana_m'])
        for trajeto in TRAJETORIAS:
            print(f'\nTrajetória {trajeto} (saída pelo {TRAJETORIAS[trajeto]})')
            print('K (dB) | prematuro | só pelo temporizador | atraso após cruzar: mediana / p90 | '
                  'distância no prematuro')
            for k in (10, 6, 3, 0, -3):
                r = ensaios(trajeto, k)
                d = r['dist_prematuro_mediana']
                w.writerow([trajeto, k, f'{QUEDA_DB:g}', f'{VANTAGEM_DB:g}', f"{r['prematuro']:.4f}",
                            f"{r['temporizador']:.4f}", f"{r['atraso_mediana']:.1f}",
                            f"{r['atraso_p90']:.1f}", '' if d != d else f'{d:.1f}'])
                print(f"{k:>5}  | {100*r['prematuro']:6.1f}%   | {100*r['temporizador']:6.1f}%             | "
                      f"{r['atraso_mediana']:.1f} / {r['atraso_p90']:.1f} s"
                      f"{'' if d != d else f' | {d:.0f} m'}")
