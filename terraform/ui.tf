# HTTPS address for the chat UI: CloudFront in front of an ALB that only
# CloudFront can reach. The agent pods join the target group through a
# TargetGroupBinding (k8s/agent.yaml).
module "ui_cdn" {
  source                    = "./modules/cloudfront-alb"
  name                      = "${var.name}-ui"
  vpc_id                    = module.vpc.vpc_id
  public_subnet_ids         = module.vpc.public_subnets
  target_port               = 8000
  cluster_security_group_id = module.eks.cluster_primary_security_group_id
}
