# Guia de estudo da Propensão a Pagamento

Este é o projeto que leva você de "analista que faz painel" para "cientista de
dados que coloca modelo em produção". Em entrevista, a pergunta não vai ser
"qual algoritmo você usou". Vai ser "como você sabe que o modelo funciona" e
"o que acontece quando a carteira muda". Este guia prepara essas respostas.

## Ordem de leitura

1. `src/propensao/application/dataset.py`: a base no ponto do tempo. É o
   arquivo mais importante do projeto.
2. `tests/modelo/test_dataset_e_modelo.py`: o teste de vazamento.
3. `src/propensao/domain/metricas.py`: AUC, KS, Brier, ECE e captura.
4. `src/propensao/domain/selecao.py`: a regra de escolha.
5. `src/propensao/application/treino.py`: os três candidatos.
6. `src/propensao/infrastructure/artefato.py`: hash e cartão do modelo.
7. `src/propensao/api/`: contrato, autenticação e serviço.
8. `src/propensao/domain/drift.py`: PSI.

## Conceitos

### Ponto do tempo (point in time)

Cada linha responde: "no dia do corte, com o que se sabia até ali, esse
contrato vai pagar nos 30 dias seguintes?". Tudo que aconteceu depois do corte
é proibido nas variáveis. O teste `test_variaveis_nao_enxergam_o_futuro` corta
os eventos na data do corte e confere que nenhuma variável muda.

### Vazamento de dado (leakage)

Variável que carrega a resposta. O exemplo clássico da cobrança é o status
final do acordo: "pago" só existe porque a pessoa pagou. AUC de 0,99 no
notebook quase sempre é vazamento, não modelo bom.

### Por que dividir pelo tempo

Na divisão aleatória, o mesmo contrato aparece em março no treino e em abril
no teste, e o modelo "lembra" dele. Pelo tempo, o teste simula o que vai
acontecer: treinar com o passado e prever o futuro.

### Métricas

- **AUC**: chance de um pagador sorteado ter score maior que um não pagador
  sorteado. 0,5 é o acaso.
- **Gini**: `2 × AUC − 1`. É o número que a área de crédito usa.
- **KS**: maior distância entre as curvas acumuladas de pagadores e não
  pagadores. Diz onde o modelo separa melhor.
- **Brier**: erro quadrático médio da probabilidade. Mede ranking e
  calibração juntos.
- **ECE**: erro de calibração. Agrupa os scores em faixas e compara a
  probabilidade média prevista com a taxa real de cada faixa.
- **Captura no top 30%**: dos que pagaram, quantos estavam nos 30% de maior
  score. É a métrica que o gestor entende: "ligando para 30% da carteira,
  alcanço 89% de quem vai pagar".

### Calibração

Modelo calibrado: dos contratos com score de 0,40, cerca de 40% pagam. Importa
aqui porque o score vira prioridade por corte fixo. O LightGBM saiu com ECE de
0,009, contra 0,031 da regra.

### Intervalo de confiança por bootstrap

Sorteia o conjunto de teste com reposição várias vezes e recalcula a diferença
de AUC a cada vez. O intervalo de 95% é o miolo dessas diferenças. Se ele não
contém o zero, o ganho não é sorte da amostra.

### SHAP

Para cada linha, quanto cada variável empurrou o score para cima ou para baixo
em relação à média. O LightGBM calcula isso sozinho (`pred_contrib=True`, que
é TreeSHAP), sem a biblioteca `shap`. A API usa isso para devolver os três
motivos de cada score.

### PSI (Population Stability Index)

Compara a distribuição de uma variável hoje com a do treino, faixa por faixa:
`soma((atual − referência) × ln(atual / referência))`. Abaixo de 0,10 estável,
até 0,25 atenção, acima disso alerta.

## Perguntas de entrevista, com a resposta

**"Como você validou o modelo?"**
Divisão pelo tempo em treino, validação e teste. Escolhi o modelo na
validação e olhei o teste uma vez só, no fim. Comparei com a regra que a
operação já usaria, e a diferença de AUC foi 0,059, com intervalo de 0,053 a
0,065.

**"Por que LightGBM e não a logística?"**
Os dois foram comparados pela mesma regra. A logística ordena quase tão bem
(AUC 0,918), mas o LightGBM ficou mais calibrado (ECE 0,009 contra 0,023). Se
a diferença fosse pequena e a explicação pelo coeficiente fosse exigência do
negócio, eu ficaria com a logística.

**"Seu modelo tem AUC 0,93. Está bom?"**
Na média, sim. Mas sem acordo em andamento o AUC cai para 0,61. A maior parte
do sinal vem de quem já tem parcela a vencer. Eu diria isso para o gestor
antes de ele descobrir.

**"Como você sabe que não tem vazamento?"**
Tem teste: cortar os eventos na data do corte não muda nenhuma variável, e
outro teste garante que o status final do acordo nunca entra na base.

**"O que é drift e como você monitora?"**
É a carteira de hoje deixar de parecer com a do treino. O comando `monitorar`
calcula o PSI de cada variável e do score. No lote de teste, dias de atraso
deu 4,1 porque a carteira envelheceu, e o próprio score foi para 0,23.

**"Como você colocaria isso em produção?"**
Artefato versionado com hash, cartão do modelo, API com contrato fechado,
chave de API e limite, `/health` e `/ready`, execuções no MLflow e PSI
agendado. Retreino é decisão humana a partir do alerta.

**"E a LGPD?"**
O contrato da API não tem nome nem documento. O cartão proíbe usar o score
para conceder crédito ou decidir sem revisão humana, que é o direito do art.
20. E eu não afirmo equidade, porque a base não tem variável sensível para
medir.

## Exercícios

1. Troque `dias_de_atraso_no_corte` por uma versão relativa ao corte e veja
   se o PSI cai e se o AUC muda.
2. Rode `treinar --contratos 2000` e compare o intervalo de confiança: ele
   deve ficar mais largo.
3. Mude `CORTE_ALTA` para 0,30 e calcule quantos contratos a fila do dia
   ganharia.
