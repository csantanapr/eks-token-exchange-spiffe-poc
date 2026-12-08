# Amazon Cognito: user pool (Essentials plan, needed for token exchange),
# Managed Login, the MCP gateway's resource server, the chat UI's app client,
# and the pre token generation trigger.

resource "random_id" "domain" {
  byte_length = 4
}

resource "aws_cognito_user_pool" "this" {
  name           = var.name
  user_pool_tier = "ESSENTIALS"

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  lambda_config {
    pre_token_generation_config {
      lambda_arn     = aws_lambda_function.pre_token.arn
      lambda_version = "V2_0"
    }
  }
}

# Managed Login (v2). The token endpoint's token exchange grant needs it; the
# chat UI's sign-in page is served from it.
resource "aws_cognito_user_pool_domain" "this" {
  domain                = "${var.name}-${random_id.domain.hex}"
  user_pool_id          = aws_cognito_user_pool.this.id
  managed_login_version = 2
}

resource "aws_cognito_managed_login_branding" "web" {
  user_pool_id                = aws_cognito_user_pool.this.id
  client_id                   = aws_cognito_user_pool_client.web.id
  use_cognito_provided_values = true
}

# The audience of every delegated token. Its scope is what the agent narrows to.
resource "aws_cognito_resource_server" "mcp" {
  user_pool_id = aws_cognito_user_pool.this.id
  identifier   = "mcp-gateway"
  name         = "MCP gateway"

  scope {
    scope_name        = "tools.call"
    scope_description = "Call MCP tools through agentgateway"
  }
}

# Chat UI client: authorization code flow through Managed Login. The sign-in
# token must already carry mcp-gateway/tools.call, because token exchange can
# only keep scopes the user's token has.
resource "aws_cognito_user_pool_client" "web" {
  name            = "${var.name}-web"
  user_pool_id    = aws_cognito_user_pool.this.id
  generate_secret = true

  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile", "mcp-gateway/tools.call"]
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_SRP_AUTH"]

  callback_urls = [
    "${module.ui_cdn.url}/auth/oauth/aws-cognito/callback",
    # Used by scripts/sign-in.py, which the smoke test uses to get a user token.
    "http://localhost:8765/callback",
  ]
  logout_urls = ["${module.ui_cdn.url}/"]

  depends_on = [aws_cognito_resource_server.mcp]
}

resource "aws_cognito_user_group" "support" {
  user_pool_id = aws_cognito_user_pool.this.id
  name         = "support"
  description  = "May start returns (initiate_return)"
}

# ---- Pre token generation trigger -------------------------------------------
# An exchanged token has no cognito:groups claim. This trigger adds the user's
# groups as `groups` on exchanged tokens, so per-tool rules keep working.

data "archive_file" "pre_token" {
  type        = "zip"
  source_file = "${path.module}/lambda/pre_token_exchange.py"
  output_path = "${path.module}/.terraform/pre_token_exchange.zip"
}

resource "aws_iam_role" "pre_token" {
  name = "${var.name}-pre-token"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole",
    Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "pre_token" {
  name = "pre-token"
  role = aws_iam_role.pre_token.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "cognito-idp:AdminListGroupsForUser",
      Resource = "arn:aws:cognito-idp:${var.region}:${data.aws_caller_identity.current.account_id}:userpool/*" },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"],
      Resource = "${aws_cloudwatch_log_group.pre_token.arn}:*" },
    ]
  })
}

# Created here (not by Lambda on first run) so it is tagged and destroyed with the stack.
resource "aws_cloudwatch_log_group" "pre_token" {
  name              = "/aws/lambda/${var.name}-pre-token"
  retention_in_days = 1
}

resource "aws_lambda_function" "pre_token" {
  function_name    = "${var.name}-pre-token"
  role             = aws_iam_role.pre_token.arn
  runtime          = "python3.12"
  handler          = "pre_token_exchange.handler"
  filename         = data.archive_file.pre_token.output_path
  source_code_hash = data.archive_file.pre_token.output_base64sha256
  timeout          = 5
  depends_on       = [aws_cloudwatch_log_group.pre_token]
}

resource "aws_lambda_permission" "cognito" {
  statement_id  = "AllowCognito"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.pre_token.function_name
  principal     = "cognito-idp.amazonaws.com"
  source_arn    = aws_cognito_user_pool.this.arn
}

# Chat UI secrets, read by the agent pod at start (agent/entrypoint.py).
resource "random_password" "chainlit" {
  length  = 48
  special = false
}

resource "aws_secretsmanager_secret" "web" {
  name                    = "${var.name}/web-client"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "web" {
  secret_id = aws_secretsmanager_secret.web.id
  secret_string = jsonencode({
    OAUTH_COGNITO_CLIENT_ID     = aws_cognito_user_pool_client.web.id
    OAUTH_COGNITO_CLIENT_SECRET = aws_cognito_user_pool_client.web.client_secret
    CHAINLIT_AUTH_SECRET        = random_password.chainlit.result
  })
}
