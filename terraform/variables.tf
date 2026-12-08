variable "region" {
  description = "AWS Region. EKS workload identity (IAM for agents, preview) is available in all commercial Regions except me-south-1 and me-central-1."
  type        = string
  default     = "us-west-2"
}

variable "name" {
  description = "Name prefix for every resource, and the EKS cluster name."
  type        = string
  default     = "token-exchange-poc"
}

variable "kubernetes_version" {
  description = "EKS Kubernetes version (EKS Auto Mode)."
  type        = string
  default     = "1.34"
}

variable "model_id" {
  description = "Amazon Bedrock model or inference profile the agent uses."
  type        = string
  default     = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
}

variable "tags" {
  description = "Tags on every resource, in addition to sample = <name>. Change or remove auto-delete as your account requires."
  type        = map(string)
  default     = { "auto-delete" = "no" }
}
