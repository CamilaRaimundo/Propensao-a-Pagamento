# Infraestrutura da API de score (Propensão a Pagamento) na AWS.
#
# O estado fica num bucket S3 com trava nativa (use_lockfile), configurado no
# `tofu init -backend-config=...` para nenhum nome de conta ficar no código.
# A criptografia do estado no cliente (recurso do OpenTofu) é ligada pela
# variável de ambiente TF_ENCRYPTION no pipeline de deploy, com chave KMS.

terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.74"
    }
  }

  backend "s3" {}
}

provider "aws" {
  region = var.regiao

  default_tags {
    tags = {
      projeto    = "portfolio-dados"
      componente = "propensao-api"
      ambiente   = var.ambiente
      gerenciado = "opentofu"
    }
  }
}
