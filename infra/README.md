# Infraestrutura na AWS

A API de score da Propensão a Pagamento descrita como código, em OpenTofu. Tudo aqui é testado sem
conta da AWS: os testes usam provider simulado e checam as propriedades de
segurança que não podem regredir.

```
internet ──443──▶ ALB (TLS 1.2/1.3, /metrics bloqueado) ──8000──▶ ECS Fargate (2 tarefas, 2 zonas)
                    │                                                │
                    └─ 80 só redireciona                             ├─ imagem do ECR por digest
                                                                     ├─ chave da API no Secrets Manager
                                                                     └─ logs no CloudWatch (30 dias, KMS)
```

## O que tem

| Arquivo | Conteúdo |
|---|---|
| `aws/rede.tf` | VPC em duas zonas, grupos de segurança (a API só aceita o balanceador), Flow Logs |
| `aws/api.tf` | chave KMS com rotação, ECR imutável com escaneamento, segredo, logs, cluster, tarefa e serviço |
| `aws/balanceador.tf` | ALB com política TLS 1.3, redirecionamento de HTTP, `/metrics` respondendo 404 |
| `aws/identidade.tf` | papéis de execução, de tarefa (sem permissão) e de deploy por OIDC |
| `aws/operacao.tf` | alarme de 5xx (SLO), alarme de nenhuma tarefa saudável, orçamento mensal |
| `aws/tests/` | 15 testes com `mock_provider`, sem rede e sem custo |

## Segurança, item por item

| Controle | Onde | Teste |
|---|---|---|
| Contêiner sem root, disco só leitura, sem capabilities, sem privilégio | `api.tf` | `conteiner_endurecido` |
| Imagem por digest, nunca por tag | `variables.tf` (validação) | `rejeita_imagem_por_tag` |
| Tag imutável e escaneamento a cada envio | `api.tf` | `imagens_imutaveis_e_escaneadas` |
| Segredo no Secrets Manager, não em variável de ambiente | `api.tf` | `segredo_fora_da_variavel_de_ambiente` |
| TLS 1.2 e 1.3 apenas, HTTP só redireciona, cabeçalho inválido descartado | `balanceador.tf` | `tls_e_redirecionamento` |
| API acessível só pelo balanceador | `rede.tf` | `rede_so_aceita_o_balanceador` |
| Deploy por OIDC, preso ao ambiente protegido, sem curinga | `identidade.tf` | `oidc_preso_ao_ambiente_protegido` |
| Nenhuma ação curinga, `PassRole` preso ao ECS, conta de origem no papel | `identidade.tf` | `permissoes_minimas` |
| Logs com retenção e criptografia, chave com rotação | `api.tf` | `logs_e_chave` |
| Flow Logs, tópico de alerta com a chave do projeto | `rede.tf`, `operacao.tf` | `trilha_de_rede_e_alerta_cifrado` |
| Volta sozinho em deploy com falha, duas zonas, proteção contra exclusão | `api.tf`, `balanceador.tf` | `operacao_segura` |

Além dos testes, o CI roda o Trivy em modo `config` e falha em achado médio ou
maior. Dois achados são decisão registrada, com a justificativa no próprio
código e no [ADR 0001](docs/adr/0001-fargate-com-saida-publica.md): o
balanceador é público (é a porta de entrada) e a saída 443 das tarefas vai para
a internet.

## Como testar

```bash
cd infra/aws
tofu init -backend=false
tofu fmt -check -recursive
tofu validate
tofu test                 # 15 testes, provider simulado
trivy config --severity MEDIUM,HIGH,CRITICAL .
```

## Como subir de verdade

Precisa de uma conta AWS, um domínio com certificado no ACM e um bucket S3 para
o estado. Nada disso está no repositório.

1. **Estado.** Bucket S3 com versionamento e bloqueio de acesso público. A trava
   é o arquivo de lock nativo do S3 (`use_lockfile`), sem DynamoDB.

   ```bash
   tofu init \
     -backend-config="bucket=<bucket-do-estado>" \
     -backend-config="key=propensao/producao.tfstate" \
     -backend-config="region=sa-east-1" \
     -backend-config="use_lockfile=true" \
     -backend-config="encrypt=true"
   ```

2. **Primeira imagem.** O repositório do ECR precisa existir antes da imagem:

   ```bash
   tofu apply -target=aws_ecr_repository.api -var-file=producao.tfvars
   # docker build, docker push e anotar o digest
   ```

3. **Resto da infraestrutura**, com o digest no `producao.tfvars` (arquivo fora
   do git):

   ```bash
   tofu plan -var-file=producao.tfvars -out=plano
   tofu apply plano
   ```

4. **Chaves da API.** Gravar no segredo os hashes SHA-256 das chaves aceitas:

   ```bash
   aws secretsmanager put-secret-value --secret-id propensao-producao/chaves-sha256 \
     --secret-string "<hash1>,<hash2>"
   ```

5. **Deploys seguintes** saem pelo workflow `Deploy da API`, disparado à mão no
   GitHub. Ele assume o papel de deploy por OIDC, envia a imagem, espera o
   escaneamento do ECR, barra vulnerabilidade crítica e troca a definição de
   tarefa. No GitHub: ambientes `homologacao` e `producao` com revisor
   obrigatório e as variáveis `AWS_REGION`, `AWS_ACCOUNT_ID` e
   `AWS_DEPLOY_ROLE_ARN`.

6. **Custo.** A tag `componente` precisa estar ativada como tag de alocação de
   custo no Billing para o orçamento filtrar só este projeto.

Para apagar homologação: `tofu destroy -var-file=homologacao.tfvars`. Em
produção, o balanceador tem proteção contra exclusão e precisa ser desligada
antes, de propósito.

## Quem pode o quê

| Quem | Como entra | Pode |
|---|---|---|
| Pessoa que administra a conta | SSO com MFA | aplicar o OpenTofu, depois de ler o plano |
| GitHub Actions (deploy) | OIDC, só do ambiente protegido | enviar imagem a este ECR, registrar tarefa, atualizar este serviço |
| Tarefa da API em execução | papel de tarefa | nada na AWS: a API não chama serviço AWS |
| ECS ao subir a tarefa | papel de execução | puxar esta imagem, escrever neste log, ler este segredo |
