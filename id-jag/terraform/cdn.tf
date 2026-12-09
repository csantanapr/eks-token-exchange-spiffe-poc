# The public HTTPS address of the Athenz issuer. CloudFront -> ALB -> a small
# nginx that serves only the OpenID metadata and the signing keys (k8s/zts-public.yaml).
# The token endpoint is not published.
module "issuer_cdn" {
  source                    = "../../terraform/modules/cloudfront-alb"
  name                      = "${var.name}-issuer"
  vpc_id                    = module.vpc.vpc_id
  public_subnet_ids         = module.vpc.public_subnets
  target_port               = 8080
  cluster_security_group_id = module.eks.cluster_primary_security_group_id
}
