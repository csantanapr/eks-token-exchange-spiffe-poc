# Amazon Cognito is the identity provider the user signs in to. It issues the
# ID token (step 1 of the flow). It does not issue or redeem an ID-JAG.

resource "random_id" "domain" {
  byte_length = 4
}

resource "aws_cognito_user_pool" "this" {
  name = var.name

  admin_create_user_config {
    allow_admin_create_user_only = true
  }
}

resource "aws_cognito_user_pool_domain" "this" {
  domain                = "${var.name}-${random_id.domain.hex}"
  user_pool_id          = aws_cognito_user_pool.this.id
  managed_login_version = 2
}

resource "aws_cognito_managed_login_branding" "app" {
  user_pool_id                = aws_cognito_user_pool.this.id
  client_id                   = aws_cognito_user_pool_client.app.id
  use_cognito_provided_values = true
}

# The agent application. A public client: authorization code flow with PKCE.
# The redirect is a loopback address (RFC 8252) that scripts/sign_in.py listens on.
resource "aws_cognito_user_pool_client" "app" {
  name            = "${var.name}-agent-app"
  user_pool_id    = aws_cognito_user_pool.this.id
  generate_secret = false

  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH"]
  callback_urls                        = ["http://localhost:8765/callback"]
}
