# Imagem, segredo, tarefa e serviço da API.

data "aws_caller_identity" "atual" {}

resource "aws_kms_key" "propensao" {
  description             = "Chave da API de score: logs, segredo e imagens"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.chave.json
}

data "aws_iam_policy_document" "chave" {
  statement {
    sid       = "AdministracaoPelaConta"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.atual.account_id}:root"]
    }
  }
  statement {
    sid       = "LogsDoCloudWatch"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:Describe*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["logs.${var.regiao}.amazonaws.com"]
    }
    # O CloudWatch só usa a chave para o grupo de logs desta API.
    condition {
      test     = "ArnEquals"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values = [
        "arn:aws:logs:${var.regiao}:${data.aws_caller_identity.atual.account_id}:log-group:/ecs/${local.nome}",
        "arn:aws:logs:${var.regiao}:${data.aws_caller_identity.atual.account_id}:log-group:/vpc/${local.nome}/fluxo",
      ]
    }
  }
  # O alarme publica no tópico SNS cifrado com esta chave; sem isso o alerta
  # some em silêncio.
  statement {
    sid       = "AlarmesPublicamNoTopico"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.atual.account_id]
    }
  }
}

resource "aws_ecr_repository" "api" {
  name                 = local.nome
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.propensao.arn
  }
}

resource "aws_ecr_lifecycle_policy" "api" {
  repository = aws_ecr_repository.api.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Guarda as 20 imagens mais novas"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 20 }
      action       = { type = "expire" }
    }]
  })
}

# O valor do segredo (os hashes das chaves dos clientes) é gravado fora do
# código, pelo console ou pela CLI. Aqui só existe o contêiner do segredo.
resource "aws_secretsmanager_secret" "chaves" {
  name                    = "${local.nome}/chaves-sha256"
  description             = "Hashes SHA-256 das chaves de API aceitas, separados por vírgula"
  kms_key_id              = aws_kms_key.propensao.arn
  recovery_window_in_days = 7
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/ecs/${local.nome}"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.propensao.arn
}

resource "aws_ecs_cluster" "principal" {
  name = local.nome
  setting {
    name  = "containerInsights"
    value = "enhanced"
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = local.nome
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.execucao.arn
  task_role_arn            = aws_iam_role.tarefa.arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name                   = "api"
    image                  = "${aws_ecr_repository.api.repository_url}@${var.imagem_digest}"
    essential              = true
    user                   = "10001:10001"
    readonlyRootFilesystem = true
    privileged             = false
    linuxParameters        = { capabilities = { drop = ["ALL"] }, initProcessEnabled = true }
    portMappings           = [{ containerPort = 8000, protocol = "tcp" }]
    environment = [
      { name = "PROPENSAO_LIMITE_POR_MINUTO", value = "60" },
      { name = "LOG_JSON", value = "1" },
    ]
    secrets     = [{ name = "PROPENSAO_CHAVES_SHA256", valueFrom = aws_secretsmanager_secret.chaves.arn }]
    mountPoints = [{ sourceVolume = "tmp", containerPath = "/tmp", readOnly = false }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.api.name
        awslogs-region        = var.regiao
        awslogs-stream-prefix = "api"
      }
    }
  }])
  volume {
    name = "tmp"
  }
}

resource "aws_ecs_service" "api" {
  name                   = local.nome
  cluster                = aws_ecs_cluster.principal.id
  task_definition        = aws_ecs_task_definition.api.arn
  desired_count          = var.tarefas
  launch_type            = "FARGATE"
  enable_execute_command = false
  propagate_tags         = "SERVICE"

  network_configuration {
    subnets          = aws_subnet.publica[*].id
    security_groups  = [aws_security_group.api.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  # A imagem em uso é trocada pelo workflow de deploy, que registra uma
  # definição de tarefa nova. Sem isto, o próximo `tofu apply` voltaria a API
  # para a imagem do primeiro deploy.
  lifecycle {
    ignore_changes = [task_definition]
  }
}
