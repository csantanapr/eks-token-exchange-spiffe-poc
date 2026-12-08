terraform {
  required_version = ">= 1.9"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "6.52.0" }
    archive = { source = "hashicorp/archive", version = "2.7.1" }
    random  = { source = "hashicorp/random", version = "3.7.2" }
  }
}

provider "aws" {
  region = var.region
  # Every resource this sample creates carries these tags.
  default_tags {
    tags = merge(var.tags, { sample = var.name })
  }
}
