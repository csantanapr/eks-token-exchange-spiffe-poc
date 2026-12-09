# VPC and EKS Auto Mode cluster. The cluster runs Athenz, agentgateway and the
# MCP server; nothing here is specific to ID-JAG.

data "aws_availability_zones" "available" {
  state = "available"
}

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "6.6.1"

  name            = var.name
  cidr            = "10.0.0.0/16"
  azs             = slice(data.aws_availability_zones.available.names, 0, 2)
  private_subnets = ["10.0.0.0/19", "10.0.32.0/19"]
  public_subnets  = ["10.0.64.0/24", "10.0.65.0/24"]

  enable_nat_gateway = true
  single_nat_gateway = true

  public_subnet_tags  = { "kubernetes.io/role/elb" = "1" }
  private_subnet_tags = { "kubernetes.io/role/internal-elb" = "1" }
}

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "21.24.0"

  name                                     = var.name
  kubernetes_version                       = var.kubernetes_version
  endpoint_public_access                   = true
  enable_cluster_creator_admin_permissions = true

  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets

  compute_config = {
    enabled    = true
    node_pools = ["general-purpose", "system"]
  }
}

# EKS creates this security group itself and cannot tag it at creation, so it is
# tagged right after the cluster exists (like the other resources: sample and auto-delete).
resource "aws_ec2_tag" "cluster_security_group" {
  for_each    = merge(var.tags, { sample = var.name })
  resource_id = module.eks.cluster_primary_security_group_id
  key         = each.key
  value       = each.value
}
