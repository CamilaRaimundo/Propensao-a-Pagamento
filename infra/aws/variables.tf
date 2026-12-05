variable "ambiente" {
  description = "Ambiente do deploy. Uma conta AWS por ambiente."
  type        = string
  validation {
    condition     = contains(["homologacao", "producao"], var.ambiente)
    error_message = "ambiente precisa ser homologacao ou producao."
  }
}

variable "regiao" {
  description = "Região AWS. São Paulo por padrão: dado de cliente brasileiro fica no Brasil."
  type        = string
  default     = "sa-east-1"
}

variable "imagem_digest" {
  description = "Digest da imagem da API no ECR (sha256:...). Deploy por digest, nunca por tag."
  type        = string
  validation {
    condition     = can(regex("^sha256:[a-f0-9]{64}$", var.imagem_digest))
    error_message = "imagem_digest precisa ser um digest sha256 completo."
  }
}

variable "certificado_arn" {
  description = "ARN do certificado do ACM para o domínio da API."
  type        = string
  validation {
    condition     = can(regex("^arn:aws:acm:", var.certificado_arn))
    error_message = "certificado_arn precisa ser um ARN do ACM."
  }
}

variable "repositorio_github" {
  description = "Repositório que pode fazer deploy pelo OIDC, no formato dono/nome."
  type        = string
  default     = "CamilaRaimundo/portfolio-dados"
  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.repositorio_github))
    error_message = "repositorio_github precisa ser dono/nome."
  }
}

variable "cidr_vpc" {
  description = "Faixa de endereços da VPC."
  type        = string
  default     = "10.40.0.0/16"
}

variable "tarefas" {
  description = "Quantidade de tarefas da API. Duas, em zonas diferentes, para sobreviver à queda de uma."
  type        = number
  default     = 2
  validation {
    condition     = var.tarefas >= 2 && var.tarefas <= 10
    error_message = "use de 2 a 10 tarefas."
  }
}

variable "email_de_alerta" {
  description = "E-mail que recebe o alerta de orçamento e de erro."
  type        = string
  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.email_de_alerta))
    error_message = "e-mail inválido."
  }
}

variable "orcamento_mensal_usd" {
  description = "Teto de gasto mensal em dólares. O alerta sai em 80% do valor previsto."
  type        = number
  default     = 30
}
