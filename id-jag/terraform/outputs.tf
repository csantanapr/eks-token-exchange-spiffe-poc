# deploy.sh writes these to .build/outputs.json for the scripts and manifests.
output "region" { value = var.region }
output "cluster_name" { value = module.eks.cluster_name }
output "issuer_url" { value = module.issuer_cdn.url }
output "issuer_target_group_arn" { value = module.issuer_cdn.target_group_arn }
output "user_pool_id" { value = aws_cognito_user_pool.this.id }
output "app_client_id" { value = aws_cognito_user_pool_client.app.id }
output "cognito_domain" { value = "${aws_cognito_user_pool_domain.this.domain}.auth.${var.region}.amazoncognito.com" }
output "cognito_issuer" { value = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.this.id}" }
output "name" { value = var.name }
