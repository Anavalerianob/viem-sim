# viem-sim

Dois experimentos do capítulo 5 do meu TCC (preempção semafórica descentralizada, instância ViEm): a verificação da FSM e o Monte Carlo da inferência de direção. A simulação no SUMO está no repositório viem-sumo.

## Onde cada número do TCC é gerado

| No TCC | Comando | Saída |
| --- | --- | --- |
| Quadro de verificação da FSM | `python fsm/verificar_fsm.py` e as variantes abaixo | `fsm/resultados/` |
| Espera da segunda viatura (42 s, 72 s, 108 s) | `python fsm/segunda_viatura.py` | `fsm/resultados/saida_segunda_viatura.txt` |
| Tabela de acerto da inferência de direção | `python rssi/monte_carlo_rssi.py` | `rssi/resultados/acerto_por_k.csv` |
| Acerto por atenuação fora do lóbulo | `python rssi/monte_carlo_rssi.py` | `rssi/resultados/acerto_por_atenuacao.csv` |
| Tabela de passagem, coluna de 6 dB e distância | `python rssi/monte_carlo_passagem.py` | `rssi/resultados/passagem.csv` |
| Tabela de passagem, coluna de 3 dB | `python rssi/monte_carlo_passagem.py --vantagem 3` | `rssi/resultados/passagem_cond2_3db.csv` |

Tudo é semeado com `default_rng(2026)`, então rodar de novo dá exatamente os mesmos números.

## fsm/

Modelo da FSM em tempo discreto de 1 s, com fila, temporizadores, ciclo do controlador e travamento do servidor. O script explora todos os estados alcançáveis e checa P1 (entreverde), P2 (volta ao ciclo normal), P3 (exclusão mútua) e P4 (autenticação).

```
python fsm/verificar_fsm.py
python fsm/verificar_fsm.py --variante diagrama-imediato
python fsm/verificar_fsm.py --controlador-sem-entreverde
python fsm/verificar_fsm.py --sem-intervalo
python fsm/verificar_fsm.py --entreverde-curto
python fsm/verificar_fsm.py --retomada-primeira
python fsm/segunda_viatura.py
```

A P2 é checada em três partes: cada preempção termina em tempo limitado, sem pedidos novos a FSM volta a OCIOSO com a fila vazia, e entre duas preempções há pelo menos 72 s de ciclo normal.

Com as regras do texto: 162.738 estados com falhas (4.780 sem), tudo OK. Preempção de no máximo 72 s (78 s com falha), e 504 s no pior caso para voltar a OCIOSO com a fila vazia, que são quatro preempções de 72 s com três intervalos de 72 s no meio.

Quatro variantes falham de propósito, e servem para mostrar que o verificador pega violação quando ela existe:

| Comando | O que quebra |
| --- | --- |
| `--variante diagrama-imediato` | EV_PÓS pulando direto para PREEMPÇÃO viola P1 e P2.1 |
| `--controlador-sem-entreverde` | nas falhas, a segurança depende do controlador fazer o entreverde dele |
| `--entreverde-curto` | EV_PRÉ 1 s mais curto viola P1, com 1 s de vermelho geral em vez de 2 |
| `--sem-intervalo` | a checagem do intervalo mínimo pega a falta da regra |

A regra 4 mudou em novembro. Antes o ciclo voltava pela primeira fase depois da preempção, e uma segunda viatura em direção conflitante podia esperar 108 s, contra 42 s num semáforo sem preempção. O `segunda_viatura.py` mostrou isso. Agora o ciclo volta pela fase seguinte à preemptada e o pior caso caiu para 72 s, que é a própria preempção. A regra antiga continua disponível com `--retomada-primeira`.

Na mesma mudança, o intervalo mínimo passou a ser contado em segundos. Antes ele dependia da posição do ciclo, o que só dava certo porque o ciclo sempre recomeçava na posição 0, e era impreciso depois de uma falha em OCIOSO. Por isso o número de estados com falhas subiu de 7.390 para 162.738, inclusive na regra antiga.

Na primeira rodada o verificador acusou violação em falha durante OCIOSO. Era erro meu no modelo: em OCIOSO o relé já está aberto e o controlador nem percebe o travamento.

## rssi/

Monte Carlo do argmax de RSSI com 4 Yagis no centro do cruzamento. Raio direto mais 20 reflexões vindas de direções aleatórias, fator K de Rice como parâmetro, sombreamento de 8 dB, perda com expoente 3,5.

```
python rssi/monte_carlo_rssi.py   # uns 40 s
```

O fator K manda em tudo. Com K = 0 dB um pacote acerta 85,5% a 400 m. A média de 3 pacotes sobe para 96,2%. Com K = -3 dB fica entre 67% e 84%, o que não serve. O K real de um cruzamento só se descobre medindo.

Eu escrevia aqui que as reflexões em direção uniforme eram o caso pessimista. Não são. Concentrando as reflexões no eixo da via, que é o que acontece numa rua, metade delas passa a vir do lado oposto e o acerto a K = 0 dB cai de 96,2% para 94,3% com espalhamento de 30 graus e para 90,8% com 15 graus. O caso uniforme é otimista, não pessimista.


Tem também o `monte_carlo_passagem.py`, que simula a viatura atravessando o cruzamento e mede a regra de detecção de passagem (seção 4.4.5): com que frequência a preempção termina cedo demais (antes de a viatura cruzar) ou tarde demais (só pelo temporizador), por fator K.

```
python rssi/monte_carlo_passagem.py               # 6 dB nas duas condições, o adotado
python rssi/monte_carlo_passagem.py --vantagem 3  # a coluna de 3 dB da tabela
```

A regra usa qualquer outra antena, não só a de saída, porque a viatura pode virar. Simula três trajetórias (reto, esquerda, direita), que dão quase o mesmo resultado, e mede também a distância da viatura ao cruzamento quando o encerramento é prematuro.

A regra tem duas condições. A condição 1 é a queda do RSSI da antena de entrada abaixo do seu pico (`--queda`). A condição 2 é a vantagem de qualquer outra antena sobre a de entrada (`--vantagem`). A tabela do TCC compara 6 dB e 3 dB na condição 2, com a condição 1 fixa em 6 dB.

Com os 6 dB adotados, nunca termina só pelo temporizador, e o encerramento prematuro fica em 0,6% com K = 3 dB, 7,5% com K = 0 dB e 32,4% com K = -3 dB. Com 3 dB na condição 2 sobe para 3,0%, 22,0% e 53,6%, que é o motivo de ter ficado em 6 dB. Nos prematuros com K = 0, a viatura ainda está a uns 200 m do cruzamento. Como o encerramento devolve a FSM ao intervalo mínimo, ela só consegue reabrir a preempção depois de 72 s de ciclo normal, e nesse meio tempo chega no vermelho.

As duas condições eram constantes no topo do arquivo, então nenhuma das duas colunas do TCC dava para reproduzir sem editar o script, e a distância no prematuro era calculada mas não ia para o CSV. Pior: numa tentativa anterior de resolver isso eu criei só a flag `--queda` e publiquei um CSV que variava a condição errada. Agora as duas condições têm flag, o nome do arquivo de saída diz qual foi variada, e o CSV traz as colunas `queda_db`, `vantagem_db` e `dist_prematuro_mediana_m`.

## Ambiente

Python 3.11 ou mais novo.

```
pip install -r requirements.txt
```
