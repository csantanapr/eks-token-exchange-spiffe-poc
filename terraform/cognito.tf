# Amazon Cognito: user pool (Essentials plan, needed for token exchange),
# Managed Login, the MCP gateway's resource server and the chat UI's app client.

resource "random_id" "domain" {
  byte_length = 4
}

resource "aws_cognito_user_pool" "this" {
  name           = var.name
  user_pool_tier = "ESSENTIALS"

  admin_create_user_config {
    allow_admin_create_user_only = true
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
