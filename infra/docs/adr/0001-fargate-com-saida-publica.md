# ADR 0001: ECS Fargate, OpenTofu e saída pública controlada

- **Status:** aceito
- **Data:** 23/11/2026

## Contexto

A API de score da Propensão a Pagamento precisa de um lugar para rodar que mostre o que se pede de
dado em produção: contêiner, segredo fora do código, TLS, log centralizado,
alerta, deploy sem chave fixa e custo sob controle. O portfólio não tem conta
paga, então a infraestrutura precisa ser provada sem ser aplicada.

## Decisões

1. **OpenTofu em vez de Terraform.** Mesma linguagem e mesmo provider da AWS,
   licença aberta (MPL) e criptografia do estado no cliente. Quem conhece um
   escreve o outro.
2. **Testes com `mock_provider`.** `tofu test` monta o plano inteiro sem chamar
   a AWS e confere 15 propriedades de segurança e operação. Cada teste foi
   conferido quebrando a propriedade de propósito e vendo o teste falhar.
   Alternativa recusada: LocalStack, que exige Docker e imita só parte dos
   serviços.
3. **ECS Fargate em vez de EKS ou Lambda.** Uma API com dois processos não
   justifica um cluster Kubernetes (plano de controle cobrado por hora, mais
   operação). Lambda exigiria adaptar a API e esquenta o modelo a cada partida
   a frio.
4. **Duas tarefas em duas zonas, com circuit breaker e volta automática.** Uma
   tarefa só cai junto com a zona; deploy quebrado não pode ficar no ar.
5. **Deploy separado da infraestrutura.** O GitHub Actions só troca a imagem,
   com um papel que não altera rede, IAM nem KMS. Mudança de infraestrutura é
   aplicada por quem administra a conta, lendo o plano antes. O serviço ignora
   mudança de `task_definition` no OpenTofu para o próximo `apply` não desfazer
   o deploy.
6. **OIDC preso ao ambiente.** O `sub` do token precisa ser exatamente
   `repo:<dono>/<repo>:environment:<ambiente>`, com `StringEquals`. Branch,
   fork e pull request não assumem o papel.

## Risco aceito: tarefas em sub-rede pública com saída 443 aberta

As tarefas precisam falar com ECR, CloudWatch Logs e Secrets Manager, que são
serviços públicos da AWS. Há três caminhos:

| Caminho | Custo fixo | Exposição |
|---|---|---|
| Sub-rede pública, IP público, saída 443 | nenhum além da API | saída para qualquer endereço na porta 443 |
| Sub-rede privada com NAT Gateway | cobrado por hora e por GB | mesma saída, sem IP público na tarefa |
| Sub-rede privada com endpoints de interface | cobrado por hora, por endpoint e por zona (4 serviços × 2 zonas) | saída só para os serviços da AWS |

Ficou o primeiro, porque neste porte o custo fixo dos outros dois passa o da
API inteira. Conferir na calculadora da AWS antes de rever a decisão. O risco é
uma tarefa comprometida conseguir mandar dado para fora pela 443. Compensações:

- entrada só a partir do balanceador, em uma porta;
- contêiner sem root, sem capabilities, com disco só leitura e sem ECS Exec;
- papel de tarefa sem nenhuma permissão na AWS;
- Flow Logs da VPC por 30 dias para investigar saída estranha;
- a API não guarda dado pessoal: recebe atributos, devolve score.

O Trivy aponta esse ponto (AWS-0104) e o balanceador público (AWS-0053). Os dois
ficam marcados no código com `#trivy:ignore` e o motivo ao lado, para o CI
continuar falhando em qualquer achado novo.

## O que faria mudar de ideia

- A API passar a ler banco ou dado pessoal: sub-rede privada com endpoints,
  e grupo de saída só para os prefixos da AWS.
- Mais de um serviço na mesma VPC: o NAT Gateway passa a dividir o custo e
  vale a pena.
- Exigência de auditoria (PCI, BACEN): WAF no balanceador, GuardDuty e
  CloudTrail com validação de integridade, que hoje ficam fora por custo.
