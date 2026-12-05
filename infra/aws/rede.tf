# Rede em duas zonas de disponibilidade.
#
# As tarefas ficam em sub-rede pública com IP público, mas o grupo de
# segurança só aceita tráfego vindo do balanceador. A alternativa (sub-rede
# privada) exige NAT Gateway ou endpoints de interface para ECR, logs e
# segredos, que custam mais que a API inteira neste porte. Decisão registrada
# no ADR do diretório infra; muda quando o projeto crescer.

data "aws_availability_zones" "disponiveis" {
  state = "available"
}

locals {
  zonas = slice(data.aws_availability_zones.disponiveis.names, 0, 2)
  nome  = "propensao-${var.ambiente}"
}

resource "aws_vpc" "principal" {
  cidr_block           = var.cidr_vpc
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = local.nome }
}

resource "aws_internet_gateway" "saida" {
  vpc_id = aws_vpc.principal.id
}

resource "aws_subnet" "publica" {
  count                   = 2
  vpc_id                  = aws_vpc.principal.id
  cidr_block              = cidrsubnet(var.cidr_vpc, 8, count.index)
  availability_zone       = local.zonas[count.index]
  map_public_ip_on_launch = false
  tags                    = { Name = "${local.nome}-publica-${count.index}" }
}

resource "aws_route_table" "publica" {
  vpc_id = aws_vpc.principal.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.saida.id
  }
}

resource "aws_route_table_association" "publica" {
  count          = 2
  subnet_id      = aws_subnet.publica[count.index].id
  route_table_id = aws_route_table.publica.id
}

# A AWS aceita só ASCII na descrição de grupo e de regra de segurança, por
# isso essas descrições vão sem acento.
resource "aws_security_group" "balanceador" {
  name        = "${local.nome}-alb"
  description = "Entrada HTTPS publica no balanceador"
  vpc_id      = aws_vpc.principal.id
}

resource "aws_vpc_security_group_ingress_rule" "balanceador_https" {
  security_group_id = aws_security_group.balanceador.id
  description       = "HTTPS da internet"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_ingress_rule" "balanceador_http_redireciona" {
  security_group_id = aws_security_group.balanceador.id
  description       = "HTTP apenas para redirecionar a HTTPS"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "balanceador_para_api" {
  security_group_id            = aws_security_group.balanceador.id
  description                  = "Do balanceador apenas para a porta da API"
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
  referenced_security_group_id = aws_security_group.api.id
}

resource "aws_security_group" "api" {
  name        = "${local.nome}-api"
  description = "Tarefas da API, entrada apenas do balanceador"
  vpc_id      = aws_vpc.principal.id
}

resource "aws_vpc_security_group_ingress_rule" "api_do_balanceador" {
  security_group_id            = aws_security_group.api.id
  description                  = "Porta da API, apenas a partir do balanceador"
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
  referenced_security_group_id = aws_security_group.balanceador.id
}

# Risco aceito (ADR 0001): a saída 443 vai para a internet porque ECR, logs e
# segredos são serviços públicos da AWS e os endpoints privados custariam mais
# que a API. Compensação: só porta 443, nenhuma entrada fora do balanceador,
# contêiner sem root, sem shell e com disco só leitura.
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "api_https" {
  security_group_id = aws_security_group.api.id
  description       = "HTTPS de saida para ECR, CloudWatch e Secrets Manager"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

# Registro de fluxo da VPC: quem tentou falar com quem, aceito ou recusado.
# Serve para investigar incidente; fica 30 dias, cifrado com a chave do projeto.
resource "aws_cloudwatch_log_group" "fluxo" {
  name              = "/vpc/${local.nome}/fluxo"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.propensao.arn
}

data "aws_iam_policy_document" "assumir_pelo_flow_logs" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["vpc-flow-logs.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.atual.account_id]
    }
  }
}

resource "aws_iam_role" "fluxo" {
  name               = "${local.nome}-fluxo-vpc"
  assume_role_policy = data.aws_iam_policy_document.assumir_pelo_flow_logs.json
}

data "aws_iam_policy_document" "fluxo" {
  statement {
    sid       = "EscreverNoGrupoDeFluxo"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = ["${aws_cloudwatch_log_group.fluxo.arn}:*"]
  }
}

resource "aws_iam_role_policy" "fluxo" {
  name   = "escrever-fluxo-da-vpc"
  role   = aws_iam_role.fluxo.id
  policy = data.aws_iam_policy_document.fluxo.json
}

resource "aws_flow_log" "vpc" {
  vpc_id          = aws_vpc.principal.id
  traffic_type    = "ALL"
  log_destination = aws_cloudwatch_log_group.fluxo.arn
  iam_role_arn    = aws_iam_role.fluxo.arn
}
