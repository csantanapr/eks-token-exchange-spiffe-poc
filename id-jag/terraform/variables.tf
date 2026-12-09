variable "region" {
  description = "AWS Region."
  type        = string
  default     = "us-west-2"
}

variable "name" {
  description = "Name prefix for every resource, and the EKS cluster name."
  type        = string
  default     = "idjag-poc"
}

variable "kubernetes_version" {
  description = "EKS Kubernetes version (EKS Auto Mode)."
  type        = string
  default     = "1.34"
}

variable "tags" {
  description = "Tags on every resource, in addition to sample = <name>. Change or remove auto-delete as your account requires."
  type        = map(string)
  default     = { "auto-delete" = "no" }
}
