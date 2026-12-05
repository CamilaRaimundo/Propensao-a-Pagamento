# Balanceador com TLS 1.2 e 1.3 apenas e HTTP só para redirecionar.

# Público de propósito: é a porta de entrada da API. A exposição fica só nas
# portas 443 e 80 (que apenas redireciona).
#trivy:ignore:AWS-0053
resource "aws_lb" "api" {
  name                       = local.nome
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.balanceador.id]
  subnets                    = aws_subnet.publica[*].id
  drop_invalid_header_fields = true
  enable_deletion_protection = var.ambiente == "producao"
}

resource "aws_lb_target_group" "api" {
  name                 = local.nome
  port                 = 8000
  protocol             = "HTTP"
  target_type          = "ip"
  vpc_id               = aws_vpc.principal.id
  deregistration_delay = 20
  health_check {
    path                = "/ready"
    matcher             = "200"
    interval            = 15
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.api.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificado_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}

resource "aws_lb_listener" "http_redireciona" {
  load_balancer_arn = aws_lb.api.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type = "redirect"
    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }
}

# /metrics é para a rede interna: o balanceador responde 404 para quem vem de
# fora, antes de a requisição chegar à API.
resource "aws_lb_listener_rule" "bloqueia_metricas" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 10
  condition {
    path_pattern {
      values = ["/metrics", "/metrics/*"]
    }
  }
  action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      message_body = "não encontrado"
      status_code  = "404"
    }
  }
}
