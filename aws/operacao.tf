# Alerta de erro, de saúde e de custo.

resource "aws_sns_topic" "alertas" {
  name              = "${local.nome}-alertas"
  kms_master_key_id = aws_kms_key.propensao.arn
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alertas.arn
  protocol  = "email"
  endpoint  = var.email_de_alerta
}

# Mais de 5% de 5xx em 5 minutos, por dois períodos seguidos. É o SLO de
# disponibilidade (99,5%) visto do balanceador, como segunda linha além do
# Prometheus.
resource "aws_cloudwatch_metric_alarm" "erros_5xx" {
  alarm_name          = "${local.nome}-erros-5xx"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  threshold           = 5
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alertas.arn]

  metric_query {
    id          = "taxa"
    expression  = "100 * erros / MAX([erros, total])"
    label       = "Percentual de 5xx"
    return_data = true
  }
  metric_query {
    id = "erros"
    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HTTPCode_Target_5XX_Count"
      period      = 300
      stat        = "Sum"
      dimensions  = { LoadBalancer = aws_lb.api.arn_suffix }
    }
  }
  metric_query {
    id = "total"
    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "RequestCount"
      period      = 300
      stat        = "Sum"
      dimensions  = { LoadBalancer = aws_lb.api.arn_suffix }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "sem_tarefa_saudavel" {
  alarm_name          = "${local.nome}-sem-tarefa-saudavel"
  comparison_operator = "LessThanThreshold"
  evaluation_periods  = 2
  threshold           = 1
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  period              = 60
  statistic           = "Minimum"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alertas.arn]
  dimensions = {
    LoadBalancer = aws_lb.api.arn_suffix
    TargetGroup  = aws_lb_target_group.api.arn_suffix
  }
}

resource "aws_budgets_budget" "mensal" {
  name         = "${local.nome}-mensal"
  budget_type  = "COST"
  limit_amount = tostring(var.orcamento_mensal_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "TagKeyValue"
    values = ["user:componente$propensao-api"]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.email_de_alerta]
  }
}

output "url_da_api" {
  description = "Endereço do balanceador (apontar o DNS do domínio para ele)."
  value       = aws_lb.api.dns_name
}

output "repositorio_ecr" {
  value = aws_ecr_repository.api.repository_url
}

output "papel_de_deploy" {
  description = "ARN que o GitHub Actions assume por OIDC."
  value       = aws_iam_role.deploy.arn
}
