"""Monte Carlo da inferência de direção por argmax de RSSI (seção 4.3.3 da monografia).

Quatro antenas Yagi no centro do cruzamento, uma apontada para cada aproximação.
A viatura se aproxima pela via Sul. Para cada pacote, o sinal em cada antena é a soma
de um raio direto (LOS) e de M raios espalhados vindos de direções aleatórias, com
razão de potência K (fator de Rice). Sombreamento comum, desvio por antena e ruído de
medição do RSSI são somados em dB. A direção inferida é o argmax do RSSI.

Uso: python monte_carlo_rssi.py   (gera resultados/*.csv e imprime as tabelas)
"""
import csv, os
import numpy as np

rng = np.random.default_rng(2026)

# Instância de referência
EIRP_DBM = 10.0
PERDA_CABO_DB = 2.0
SENSIBILIDADE_DBM = -123.0          # SX1278, SF7, BW 125 kHz
FREQ_HZ = 433e6

# Antena Yagi (seção 4.5): ganho 6 a 12 dBi, abertura 50 a 70 graus
GANHO_YAGI_DBI = 9.0
ABERTURA_GRAUS = 60.0

# Canal (valores conservadores para ambiente urbano)
EXPOENTE_PERDA = 3.5                 # log-distância, acima do espaço livre (n = 2)
SIGMA_SOMBRA_DB = 8.0                # sombreamento, comum às quatro antenas co-localizadas
SIGMA_ANTENA_DB = 1.0                # diferença fixa entre ramos (cabo, montagem)
SIGMA_MEDICAO_DB = 1.0               # ruído de leitura do RSSI por pacote
N_RAIOS = 20                         # raios espalhados por pacote

AZIMUTES = {'Norte': 90.0, 'Sul': -90.0, 'Leste': 0.0, 'Oeste': 180.0}
NOMES = list(AZIMUTES)
CERTA = NOMES.index('Sul')
DESLOCAMENTO_LATERAL_M = 3.5         # viatura na faixa da direita


def ganho_yagi(theta_graus, atenuacao_fora_db):
    """Lóbulo principal cos^n com a abertura dada; fora dele, piso de atenuacao_fora_db."""
    n = np.log(0.5) / np.log(np.cos(np.radians(ABERTURA_GRAUS / 2)))
    th = np.radians(np.abs((theta_graus + 180) % 360 - 180))
    with np.errstate(divide='ignore'):
        lobo = 10 * n * np.log10(np.clip(np.cos(th), 1e-12, None))
    lobo = np.where(th < np.pi / 2, lobo, -np.inf)
    return GANHO_YAGI_DBI + np.maximum(lobo, -atenuacao_fora_db)


def perda_db(d):
    fspl_1m = 20 * np.log10(4 * np.pi * FREQ_HZ / 3e8)
    return fspl_1m + 10 * EXPOENTE_PERDA * np.log10(d)


def simular(dist_m, k_db, atenuacao_fora_db, n_pacotes, n_testes=20_000):
    """Fração de acertos da direção para uma distância, um fator K e uma janela de pacotes."""
    x, y = DESLOCAMENTO_LATERAL_M, -dist_m
    az_los = np.degrees(np.arctan2(y, x))                    # direção da viatura vista do centro
    az_ant = np.array([AZIMUTES[n] for n in NOMES])

    k = 10 ** (k_db / 10)
    p_los, p_esp = k / (k + 1), 1 / (k + 1)                  # potência total normalizada em 1

    g_los = 10 ** (ganho_yagi(az_los - az_ant, atenuacao_fora_db) / 10)              # (4,)
    az_raios = rng.uniform(-180, 180, (n_testes, n_pacotes, N_RAIOS))
    g_raios = 10 ** (ganho_yagi(az_raios[..., None] - az_ant, atenuacao_fora_db) / 10)  # (T,P,M,4)
    fase_los = rng.uniform(0, 2 * np.pi, (n_testes, n_pacotes, 1))
    fase_raios = rng.uniform(0, 2 * np.pi, (n_testes, n_pacotes, N_RAIOS, 4))  # antenas separadas

    campo = (np.sqrt(p_los * g_los) * np.exp(1j * fase_los)
             + (np.sqrt(p_esp / N_RAIOS * g_raios) * np.exp(1j * fase_raios)).sum(axis=2))
    ganho_canal_db = 10 * np.log10(np.abs(campo) ** 2)                         # (T,P,4)

    sombra = rng.normal(0, SIGMA_SOMBRA_DB, (n_testes, 1, 1))
    desvio = rng.normal(0, SIGMA_ANTENA_DB, (n_testes, 1, 4))
    medicao = rng.normal(0, SIGMA_MEDICAO_DB, (n_testes, n_pacotes, 4))
    rssi = EIRP_DBM - perda_db(dist_m) - PERDA_CABO_DB + ganho_canal_db + sombra + desvio + medicao

    recebido = rssi >= SENSIBILIDADE_DBM
    rssi_lin = np.where(recebido, 10 ** (rssi / 10), 0.0)
    algum = recebido.any(axis=2).sum(axis=1) > 0                 # ao menos um pacote decodificado
    media = rssi_lin.sum(axis=1) / np.maximum(recebido.sum(axis=1), 1)
    escolha = media.argmax(axis=1)
    acerto = (escolha == CERTA) & algum
    return acerto.mean(), algum.mean()


if __name__ == '__main__':
    os.makedirs('resultados', exist_ok=True)
    distancias = [50, 100, 200, 300, 400, 500]
    fatores_k = [10, 6, 3, 0, -3]

    print('Acerto por fator K e distância (atenuação fora do lóbulo 15 dB)')
    with open('resultados/acerto_por_k.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['k_db', 'distancia_m', 'pacotes', 'acerto', 'recepcao'])
        for k in fatores_k:
            for npk in (1, 3):
                linha = []
                for d in distancias:
                    a, r = simular(d, k, 15, npk)
                    w.writerow([k, d, npk, f'{a:.4f}', f'{r:.4f}'])
                    linha.append(a)
                print(f'K={k:>3} dB  {npk} pacote(s): ' + '  '.join(f'{d}m={100*a:5.1f}%' for d, a in zip(distancias, linha)))

    print('\nAcerto por atenuação fora do lóbulo (400 m)')
    with open('resultados/acerto_por_atenuacao.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['atenuacao_db', 'k_db', 'pacotes', 'acerto'])
        for at in (10, 15, 20):
            for k in fatores_k:
                for npk in (1, 3):
                    a, _ = simular(400, k, at, npk)
                    w.writerow([at, k, npk, f'{a:.4f}'])
            print(f'atenuação {at} dB: ' + '  '.join(
                f'K={k}: {100*simular(400, k, at, 1)[0]:.1f}%/{100*simular(400, k, at, 3)[0]:.1f}%' for k in fatores_k))
