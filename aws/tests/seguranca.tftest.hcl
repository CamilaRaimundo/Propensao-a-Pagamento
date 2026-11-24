# Testes da infraestrutura com provider simulado: nenhuma chamada à AWS,
# nenhuma conta, nenhum custo. Cada `run` monta o plano inteiro e confere uma
# propriedade de segurança ou de operação que não pode regredir.

mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = {
      names = ["sa-east-1a", "sa-east-1b", "sa-east-1c"]
    }
  }
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }

  # O provider valida o formato de ARN nos campos que recebem outro recurso;
  # o simulado gera texto aleatório, então cada um ganha um ARN de mentira.
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:sa-east-1:123456789012:alertas" }
  }
  mock_resource "aws_lb" {
    defaults = {
      arn        = "arn:aws:elasticloadbalancing:sa-east-1:123456789012:loadbalancer/app/api/0123456789abcdef"
      arn_suffix = "app/api/0123456789abcdef"
    }
  }
  mock_resource "aws_lb_target_group" {
    defaults = {
      arn        = "arn:aws:elasticloadbalancing:sa-east-1:123456789012:targetgroup/api/0123456789abcdef"
      arn_suffix = "targetgroup/api/0123456789abcdef"
    }
  }
  mock_resource "aws_lb_listener" {
    defaults = { arn = "arn:aws:elasticloadbalancing:sa-east-1:123456789012:listener/app/api/0123456789abcdef/0123456789abcdef" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/papel" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:sa-east-1:123456789012:key/00000000-0000-0000-0000-000000000000" }
  }
  mock_resource "aws_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:sa-east-1:123456789012:repository/propensao"
      repository_url = "123456789012.dkr.ecr.sa-east-1.amazonaws.com/propensao"
    }
  }
  mock_resource "aws_secretsmanager_secret" {
    defaults = { arn = "arn:aws:secretsmanager:sa-east-1:123456789012:secret:propensao-AbCdEf" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:sa-east-1:123456789012:log-group:/ecs/propensao" }
  }
  mock_resource "aws_ecs_cluster" {
    defaults = {
      arn = "arn:aws:ecs:sa-east-1:123456789012:cluster/propensao"
      id  = "arn:aws:ecs:sa-east-1:123456789012:cluster/propensao"
    }
  }
  mock_resource "aws_ecs_task_definition" {
    defaults = { arn = "arn:aws:ecs:sa-east-1:123456789012:task-definition/propensao:1" }
  }
  mock_resource "aws_ecs_service" {
    defaults = { id = "arn:aws:ecs:sa-east-1:123456789012:service/propensao/propensao" }
  }
}

variables {
  ambiente        = "producao"
  imagem_digest   = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
  certificado_arn = "arn:aws:acm:sa-east-1:123456789012:certificate/00000000-0000-0000-0000-000000000000"
  email_de_alerta = "alertas@example.com"
}

run "conteiner_endurecido" {
  command = apply

  assert {
    condition     = jsondecode(aws_ecs_task_definition.api.container_definitions)[0].readonlyRootFilesystem == true
    error_message = "o sistema de arquivos do contêiner precisa ser só leitura"
  }
  assert {
    condition     = jsondecode(aws_ecs_task_definition.api.container_definitions)[0].user == "10001:10001"
    error_message = "o contêiner não pode rodar como root"
  }
  assert {
    condition     = jsondecode(aws_ecs_task_definition.api.container_definitions)[0].linuxParameters.capabilities.drop == ["ALL"]
    error_message = "todas as capabilities do Linux precisam ser removidas"
  }
  assert {
    condition     = jsondecode(aws_ecs_task_definition.api.container_definitions)[0].privileged == false
    error_message = "contêiner privilegiado é proibido"
  }
  assert {
    condition     = strcontains(jsondecode(aws_ecs_task_definition.api.container_definitions)[0].image, "@sha256:")
    error_message = "a imagem precisa ser referenciada por digest, não por tag"
  }
  assert {
    condition     = aws_ecs_service.api.enable_execute_command == false
    error_message = "ECS Exec abre shell em produção; precisa ficar desligado"
  }
}

run "segredo_fora_da_variavel_de_ambiente" {
  command = apply

  assert {
    condition     = length(jsondecode(aws_ecs_task_definition.api.container_definitions)[0].secrets) == 1
    error_message = "a chave da API precisa vir do Secrets Manager"
  }
  assert {
    condition = alltrue([
      for e in jsondecode(aws_ecs_task_definition.api.container_definitions)[0].environment :
      !strcontains(lower(e.name), "chave") && !strcontains(lower(e.name), "senha")
    ])
    error_message = "segredo em variável de ambiente comum fica visível na definição da tarefa"
  }
}

run "imagens_imutaveis_e_escaneadas" {
  command = apply

  assert {
    condition     = aws_ecr_repository.api.image_tag_mutability == "IMMUTABLE"
    error_message = "tag de imagem mutável permite trocar o que está em produção sem rastro"
  }
  assert {
    condition     = aws_ecr_repository.api.image_scanning_configuration[0].scan_on_push == true
    error_message = "toda imagem enviada precisa ser escaneada"
  }
  assert {
    condition     = aws_ecr_repository.api.encryption_configuration[0].encryption_type == "KMS"
    error_message = "o repositório de imagens precisa de criptografia com chave do projeto"
  }
}

run "tls_e_redirecionamento" {
  command = apply

  assert {
    condition     = aws_lb_listener.https.ssl_policy == "ELBSecurityPolicy-TLS13-1-2-2021-06"
    error_message = "a política TLS precisa aceitar só TLS 1.2 e 1.3"
  }
  assert {
    condition     = aws_lb_listener.http_redireciona.default_action[0].type == "redirect"
    error_message = "a porta 80 não pode servir a API, só redirecionar"
  }
  assert {
    condition     = aws_lb_listener.http_redireciona.default_action[0].redirect[0].protocol == "HTTPS"
    error_message = "o redirecionamento precisa ir para HTTPS"
  }
  assert {
    condition     = aws_lb.api.drop_invalid_header_fields == true
    error_message = "cabeçalho inválido precisa ser descartado (contrabando de requisição)"
  }
  assert {
    condition     = aws_lb_listener_rule.bloqueia_metricas.action[0].fixed_response[0].status_code == "404"
    error_message = "/metrics não pode ser exposto para a internet"
  }
}

run "rede_so_aceita_o_balanceador" {
  command = apply

  assert {
    condition     = aws_vpc_security_group_ingress_rule.api_do_balanceador.cidr_ipv4 == null
    error_message = "a API não pode aceitar tráfego por faixa de IP, só do balanceador"
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.api_do_balanceador.referenced_security_group_id == aws_security_group.balanceador.id
    error_message = "a entrada da API precisa referenciar o grupo do balanceador"
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.api_do_balanceador.from_port == 8000 && aws_vpc_security_group_ingress_rule.api_do_balanceador.to_port == 8000
    error_message = "a entrada da API precisa ser só a porta 8000"
  }
  assert {
    condition     = alltrue([for s in aws_subnet.publica : s.map_public_ip_on_launch == false])
    error_message = "sub-rede não pode dar IP público automático a qualquer recurso"
  }
}

run "oidc_preso_ao_ambiente_protegido" {
  command = apply

  assert {
    condition = anytrue([
      for c in data.aws_iam_policy_document.assumir_pelo_github.statement[0].condition :
      c.test == "StringEquals"
      && c.variable == "token.actions.githubusercontent.com:sub"
      && toset(c.values) == toset(["repo:CamilaRaimundo/portfolio-dados:environment:producao"])
    ])
    error_message = "o papel de deploy só pode ser assumido pelo ambiente protegido do repositório, sem curinga"
  }
  assert {
    condition = anytrue([
      for c in data.aws_iam_policy_document.assumir_pelo_github.statement[0].condition :
      c.variable == "token.actions.githubusercontent.com:aud" && toset(c.values) == toset(["sts.amazonaws.com"])
    ])
    error_message = "o público do token OIDC precisa ser o STS"
  }
}

run "permissoes_minimas" {
  command = apply

  assert {
    condition = alltrue([
      for s in data.aws_iam_policy_document.deploy.statement :
      !contains(s.actions, "*") && !anytrue([for a in s.actions : endswith(a, ":*")])
    ])
    error_message = "o papel de deploy não pode ter ação curinga"
  }
  assert {
    condition = alltrue([
      for s in data.aws_iam_policy_document.deploy.statement :
      s.sid != "PassarSoOsPapeisDaApi" || anytrue([
        for c in s.condition : c.variable == "iam:PassedToService" && toset(c.values) == toset(["ecs-tasks.amazonaws.com"])
      ])
    ])
    error_message = "iam:PassRole precisa estar preso ao ECS"
  }
  assert {
    condition = alltrue([
      for s in data.aws_iam_policy_document.execucao.statement :
      s.sid == "TokenDoEcr" || !contains(s.resources, "*")
    ])
    error_message = "o papel de execução só pode ter recurso curinga no token do ECR, que não aceita outro"
  }
  assert {
    condition     = length(data.aws_iam_policy_document.assumir_pelo_ecs.statement[0].condition) == 1
    error_message = "o papel do ECS precisa da condição de conta de origem (confused deputy)"
  }
}

run "logs_e_chave" {
  command = apply

  assert {
    condition     = aws_cloudwatch_log_group.api.retention_in_days == 30
    error_message = "log sem retenção acumula dado pessoal para sempre (LGPD, minimização)"
  }
  assert {
    condition     = aws_cloudwatch_log_group.api.kms_key_id != null
    error_message = "o grupo de logs precisa de criptografia com a chave do projeto"
  }
  assert {
    condition     = aws_kms_key.propensao.enable_key_rotation == true
    error_message = "a chave KMS precisa de rotação automática"
  }
}

run "operacao_segura" {
  command = apply

  assert {
    condition     = aws_ecs_service.api.deployment_circuit_breaker[0].rollback == true
    error_message = "deploy com falha precisa voltar sozinho para a versão anterior"
  }
  assert {
    condition     = aws_ecs_service.api.desired_count >= 2
    error_message = "uma tarefa só não sobrevive à queda de uma zona"
  }
  assert {
    condition     = aws_lb.api.enable_deletion_protection == true
    error_message = "o balanceador de produção precisa de proteção contra exclusão"
  }
  assert {
    condition     = aws_lb_target_group.api.health_check[0].path == "/ready"
    error_message = "o balanceador precisa checar a prontidão (/ready), não só se o processo existe"
  }
  assert {
    condition     = anytrue([for n in aws_budgets_budget.mensal.notification : n.threshold == 80 && n.notification_type == "FORECASTED"])
    error_message = "o alerta de custo precisa sair antes de estourar o orçamento"
  }
}

run "homologacao_pode_ser_apagada" {
  command = apply

  variables {
    ambiente = "homologacao"
  }

  assert {
    condition     = aws_lb.api.enable_deletion_protection == false
    error_message = "homologação não precisa de proteção contra exclusão"
  }
  assert {
    condition = anytrue([
      for c in data.aws_iam_policy_document.assumir_pelo_github.statement[0].condition :
      toset(c.values) == toset(["repo:CamilaRaimundo/portfolio-dados:environment:homologacao"])
    ])
    error_message = "o papel de homologação precisa estar preso ao ambiente de homologação"
  }
}

run "rejeita_imagem_por_tag" {
  command = plan

  variables {
    imagem_digest = "latest"
  }

  expect_failures = [var.imagem_digest]
}

run "rejeita_ambiente_desconhecido" {
  command = plan

  variables {
    ambiente = "dev"
  }

  expect_failures = [var.ambiente]
}

run "rejeita_uma_tarefa_so" {
  command = plan

  variables {
    tarefas = 1
  }

  expect_failures = [var.tarefas]
}

run "trilha_de_rede_e_alerta_cifrado" {
  command = apply

  assert {
    condition     = aws_flow_log.vpc.traffic_type == "ALL"
    error_message = "a VPC precisa registrar o fluxo aceito e o recusado"
  }
  assert {
    condition     = aws_cloudwatch_log_group.fluxo.retention_in_days == 30 && aws_cloudwatch_log_group.fluxo.kms_key_id != null
    error_message = "o registro de fluxo precisa de retenção e criptografia"
  }
  assert {
    condition     = aws_sns_topic.alertas.kms_master_key_id == aws_kms_key.propensao.arn
    error_message = "o tópico de alerta precisa da chave do projeto, não da chave padrão da AWS"
  }
  assert {
    condition = anytrue([
      for s in data.aws_iam_policy_document.chave.statement :
      s.sid == "AlarmesPublicamNoTopico"
    ])
    error_message = "sem permissão na chave, o CloudWatch não consegue publicar o alerta no tópico cifrado"
  }
}

run "deploy_confere_o_escaneamento" {
  command = apply

  assert {
    condition = anytrue([
      for s in data.aws_iam_policy_document.deploy.statement :
      contains(s.actions, "ecr:DescribeImageScanFindings") && !contains(s.resources, "*")
    ])
    error_message = "o deploy precisa ler o escaneamento da imagem, e só deste repositório"
  }
}
