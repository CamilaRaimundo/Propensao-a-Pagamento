# Papéis com o mínimo de permissão.
#
# * execução: o que o ECS precisa para subir a tarefa (puxar a imagem deste
#   repositório, escrever neste grupo de logs, ler este segredo);
# * tarefa: o que a API precisa em execução. Nada: ela não chama serviço AWS;
# * deploy: o que o GitHub Actions precisa, assumido por OIDC, sem chave fixa,
#   e só a partir do ambiente protegido do repositório certo.

data "aws_iam_policy_document" "assumir_pelo_ecs" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.atual.account_id]
    }
  }
}

resource "aws_iam_role" "execucao" {
  name               = "${local.nome}-execucao"
  assume_role_policy = data.aws_iam_policy_document.assumir_pelo_ecs.json
}

data "aws_iam_policy_document" "execucao" {
  statement {
    sid       = "TokenDoEcr"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid       = "ImagemDesteRepositorio"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    resources = [aws_ecr_repository.api.arn]
  }
  statement {
    sid       = "LogsDesteGrupo"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
  statement {
    sid       = "SegredoDasChaves"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.chaves.arn]
  }
  statement {
    sid       = "DecifrarComAChaveDoProjeto"
    actions   = ["kms:Decrypt"]
    resources = [aws_kms_key.propensao.arn]
  }
}

resource "aws_iam_role_policy" "execucao" {
  name   = "minimo-para-subir-a-tarefa"
  role   = aws_iam_role.execucao.id
  policy = data.aws_iam_policy_document.execucao.json
}

resource "aws_iam_role" "tarefa" {
  name               = "${local.nome}-tarefa"
  assume_role_policy = data.aws_iam_policy_document.assumir_pelo_ecs.json
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "assumir_pelo_github" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    # Só o ambiente protegido (com aprovação) do repositório certo assume o
    # papel. Branch qualquer, fork ou pull request não.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.repositorio_github}:environment:${var.ambiente}"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name                 = "${local.nome}-deploy-github"
  assume_role_policy   = data.aws_iam_policy_document.assumir_pelo_github.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "deploy" {
  statement {
    sid       = "TokenDoEcr"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid = "EnviarImagemParaEsteRepositorio"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
      "ecr:DescribeImages",
      "ecr:DescribeImageScanFindings",
    ]
    resources = [aws_ecr_repository.api.arn]
  }
  statement {
    sid       = "AtualizarEsteServico"
    actions   = ["ecs:UpdateService", "ecs:DescribeServices"]
    resources = [aws_ecs_service.api.id]
  }
  statement {
    sid       = "RegistrarDefinicaoDeTarefa"
    actions   = ["ecs:RegisterTaskDefinition", "ecs:DescribeTaskDefinition"]
    resources = ["*"]
  }
  statement {
    sid       = "PassarSoOsPapeisDaApi"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.execucao.arn, aws_iam_role.tarefa.arn]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "deploy" {
  name   = "deploy-da-api"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}
