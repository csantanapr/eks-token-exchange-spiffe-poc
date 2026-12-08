# deploy.sh writes these to .build/outputs.json for the Kubernetes manifests.
output "region" { value = var.region }
output "cluster_name" { value = module.eks.cluster_name }
output "ui_url" { value = module.ui_cdn.url }
output "ui_target_group_arn" { value = module.ui_cdn.target_group_arn }
output "user_pool_id" { value = aws_cognito_user_pool.this.id }
output "web_client_id" { value = aws_cognito_user_pool_client.web.id }
output "cognito_domain" { value = "${aws_cognito_user_pool_domain.this.domain}.auth.${var.region}.amazoncognito.com" }
output "cognito_issuer" { value = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.this.id}" }
output "orders_table" { value = aws_dynamodb_table.orders.name }
output "agent_repo" { value = aws_ecr_repository.image["agent"].repository_url }
output "mcp_repo" { value = aws_ecr_repository.image["mcp-server"].repository_url }
output "trust_domain" { value = local.trust_domain }
output "namespace" { value = local.namespace }
output "model_id" { value = var.model_id }
output "web_secret_id" { value = aws_secretsmanager_secret.web.name }
output "name" { value = var.name }
