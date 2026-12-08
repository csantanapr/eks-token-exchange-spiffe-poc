# AWS side of the three workloads: the orders table, image repositories, and
# the Pod Identity roles and associations.

data "aws_caller_identity" "current" {}

locals {
  namespace    = "token-exchange"
  trust_domain = "${var.name}.agents.internal"
  # SPIFFE IDs the workload identity template renders for this namespace.
  spiffe_prefix = "spiffe://${local.trust_domain}/${var.region}/eks/${module.eks.cluster_name}/ns/${local.namespace}/sa/"
}

resource "aws_dynamodb_table" "orders" {
  name         = "${var.name}-orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "order_id"

  attribute {
    name = "order_id"
    type = "S"
  }
}

resource "aws_dynamodb_table_item" "order" {
  for_each   = { "ORD-1001" = "Wireless Mouse", "ORD-1002" = "USB-C Hub" }
  table_name = aws_dynamodb_table.orders.name
  hash_key   = "order_id"
  item = jsonencode({
    order_id = { S = each.key }
    item     = { S = each.value }
    status   = { S = "delivered" }
  })
}

resource "aws_ecr_repository" "image" {
  for_each     = toset(["agent", "mcp-server"])
  name         = "${var.name}/${each.key}"
  force_delete = true
}

data "aws_iam_policy_document" "pod_trust" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }
  }
}

# Agent pods: get a JWT-SVID for their own identity, read the app secrets,
# call Bedrock. No data access: the MCP server owns that.
resource "aws_iam_role" "agent" {
  name               = "${var.name}-agent"
  assume_role_policy = data.aws_iam_policy_document.pod_trust.json
}

resource "aws_iam_role_policy" "agent" {
  name = "agent"
  role = aws_iam_role.agent.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = "sts:GetWebIdentityToken", Resource = "*",
      Condition = { StringLike = { "aws:OriginIdentity/Subject" = "${local.spiffe_prefix}*" } } },
      # sts:GetTrustBundles supports no resource-level permissions.
      { Effect = "Allow", Action = "sts:GetTrustBundles", Resource = "*" },
      { Effect = "Allow", Action = "secretsmanager:GetSecretValue",
      Resource = "arn:aws:secretsmanager:${var.region}:${data.aws_caller_identity.current.account_id}:secret:${var.name}/*" },
      { Effect = "Allow", Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
      Resource = ["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:*:${data.aws_caller_identity.current.account_id}:inference-profile/*"] },
    ]
  })
}

# customer-agent is the allowed agent; other-agent runs the same image under
# another identity to show the gateway refusing it.
resource "aws_eks_pod_identity_association" "agent" {
  for_each        = toset(["customer-agent", "other-agent"])
  cluster_name    = module.eks.cluster_name
  namespace       = local.namespace
  service_account = each.key
  role_arn        = aws_iam_role.agent.arn
}

resource "aws_iam_role" "mcp" {
  name               = "${var.name}-mcp-server"
  assume_role_policy = data.aws_iam_policy_document.pod_trust.json
}

resource "aws_iam_role_policy" "mcp" {
  name = "orders"
  role = aws_iam_role.mcp.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "dynamodb:GetItem", Resource = aws_dynamodb_table.orders.arn }]
  })
}

resource "aws_eks_pod_identity_association" "mcp" {
  cluster_name    = module.eks.cluster_name
  namespace       = local.namespace
  service_account = "mcp-server"
  role_arn        = aws_iam_role.mcp.arn
}
