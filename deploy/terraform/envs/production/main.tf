locals {
  tags = {
    Project     = "ecommerce-chatbot"
    Environment = var.app_env
    ManagedBy   = "terraform"
  }

  shared_env = {
    APP_ENV                           = var.app_env
    LOG_LEVEL                         = var.log_level
    PORT                              = "8000"
    ACTIVE_FLOW_VERSION               = var.active_flow_version
    FLOWS_DIR                         = "/app/flows"
    VALKEY_SESSION_URL                = module.valkey.session_url
    VALKEY_CACHE_URL                  = module.valkey.cache_url
    VALKEY_MAX_CONNECTIONS            = "50"
    DB_POOL_SIZE                      = "10"
    DB_MAX_OVERFLOW                   = "10"
    COURIER_QUEUE_URL                 = module.sqs.courier_queue_url
    COURIER_DLQ_URL                   = module.sqs.courier_dlq_url
    EVENTS_QUEUE_URL                  = module.sqs.events_queue_url
    EVENTS_DLQ_URL                    = module.sqs.events_dlq_url
    CATALOG_API_URL                   = var.catalog_api_url
    INVENTORY_API_URL                 = var.inventory_api_url
    OMS_API_URL                       = var.oms_api_url
    COURIER_API_URL                   = var.courier_api_url
    SMS_GATEWAY_URL                   = var.sms_gateway_url
    TICKETING_API_URL                 = var.ticketing_api_url
    JWKS_URL                          = var.jwks_url
    REQUEST_DEADLINE_MS               = "1200"
    INTEGRATION_TIMEOUT_MS            = "450"
    INTEGRATION_BACKOFF_MS            = "50"
    INTEGRATION_RETRY_TIMEOUT_MS      = "500"
    CIRCUIT_BREAKER_FAILURE_THRESHOLD = "5"
    CIRCUIT_BREAKER_RESET_SECONDS     = "30"
    SESSION_TTL_SECONDS               = "1800"
    ACTION_TOKEN_TTL_SECONDS          = "1800"
    GUEST_AUTH_SCOPE_TTL_SECONDS      = "900"
    IDEMPOTENCY_TTL_SECONDS           = "120"
    CATALOG_CACHE_TTL_SECONDS         = "3600"
    STOCK_CACHE_TTL_SECONDS           = "45"
    TRACKING_CACHE_TTL_SECONDS        = "180"
    WEBHOOK_MAX_AGE_SECONDS           = "300"
    OTP_MAX_ATTEMPTS                  = "3"
    OTP_TTL_SECONDS                   = "900"
    OTP_RATE_LIMIT_PER_PHONE_HOUR     = "5"
    OTP_RATE_LIMIT_PER_IP_HOUR        = "20"
    SMS_DAILY_CAP                     = "1000"
    CATALOG_MAX_PAGE_SIZE             = "20"
    RATE_LIMIT_PER_SESSION_PER_MIN    = "60"
  }

  shared_env_list = [for k, v in local.shared_env : { name = k, value = tostring(v) }]
  secrets_list    = [for k, v in var.secrets : { name = k, valueFrom = v }]
}

module "sqs" {
  source      = "../../modules/sqs"
  name_prefix = var.name_prefix
  tags        = local.tags
}

module "valkey" {
  source                 = "../../modules/valkey"
  name_prefix            = var.name_prefix
  vpc_id                 = var.vpc_id
  subnet_ids             = var.private_subnet_ids
  engine_version         = var.valkey_engine_version
  parameter_group_family = var.valkey_parameter_group_family
  node_type              = var.valkey_node_type
  num_cache_clusters     = var.valkey_num_clusters
  tags                   = local.tags
}

module "rds" {
  source                  = "../../modules/rds"
  name_prefix             = var.name_prefix
  vpc_id                  = var.vpc_id
  subnet_ids              = var.private_subnet_ids
  engine_version          = var.rds_engine_version
  instance_class          = var.rds_instance_class
  allocated_storage       = var.rds_allocated_storage
  max_allocated_storage   = var.rds_max_allocated_storage
  multi_az                = var.rds_multi_az
  backup_retention_period = var.rds_backup_retention_period
  deletion_protection     = var.rds_deletion_protection
  skip_final_snapshot     = var.rds_skip_final_snapshot
  tags                    = local.tags
}

module "alb" {
  source                  = "../../modules/alb"
  name_prefix             = var.name_prefix
  vpc_id                  = var.vpc_id
  public_subnet_ids       = var.public_subnet_ids
  certificate_arn         = var.alb_certificate_arn
  deletion_protection     = var.alb_deletion_protection
  ingress_cidr_blocks     = var.alb_ingress_cidr_blocks
  ingress_prefix_list_ids = var.alb_ingress_prefix_list_ids
  tags                    = local.tags
}

module "cdn" {
  source = "../../modules/cdn"

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  name_prefix                = var.name_prefix
  alb_dns_name               = module.alb.alb_dns_name
  aliases                    = var.cloudfront_aliases
  cloudfront_certificate_arn = var.cloudfront_certificate_arn
  waf_rate_limit             = var.waf_rate_limit
  tags                       = local.tags
}

resource "aws_ecs_cluster" "this" {
  name = "${var.name_prefix}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }

  tags = local.tags
}

resource "aws_iam_role" "ecs_execution" {
  name = "${var.name_prefix}-ecs-exec-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
        Action    = "sts:AssumeRole"
      }
    ]
  })

  tags = local.tags
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "ecs_execution_secrets" {
  count = length(var.secrets) > 0 ? 1 : 0
  name  = "${var.name_prefix}-ecs-exec-secrets"
  role  = aws_iam_role.ecs_execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = values(var.secrets)
      }
    ]
  })
}

resource "aws_iam_role" "ecs_task" {
  name = "${var.name_prefix}-ecs-task-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
        Action    = "sts:AssumeRole"
      }
    ]
  })

  tags = local.tags
}

resource "aws_iam_role_policy" "ecs_task_sqs" {
  name = "${var.name_prefix}-ecs-task-sqs"
  role = aws_iam_role.ecs_task.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage",
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:ChangeMessageVisibility",
          "sqs:GetQueueAttributes"
        ]
        Resource = [
          module.sqs.courier_queue_arn,
          module.sqs.courier_dlq_arn,
          module.sqs.events_queue_arn,
          module.sqs.events_dlq_arn
        ]
      }
    ]
  })
}

module "web" {
  source                = "../../modules/ecs_service"
  name_prefix           = var.name_prefix
  service_name          = "web"
  container_name        = "web"
  aws_region            = var.aws_region
  vpc_id                = var.vpc_id
  private_subnet_ids    = var.private_subnet_ids
  cluster_arn           = aws_ecs_cluster.this.arn
  cluster_name          = aws_ecs_cluster.this.name
  image_uri             = var.image_uri
  command               = ["uvicorn", "chatbot.entrypoints.web:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "25"]
  cpu                   = var.web_cpu
  memory                = var.web_memory
  desired_count         = var.web_desired_count
  stop_timeout          = 30
  execution_role_arn    = aws_iam_role.ecs_execution.arn
  task_role_arn         = aws_iam_role.ecs_task.arn
  environment           = local.shared_env_list
  secrets               = local.secrets_list
  enable_load_balancer  = true
  target_group_arn      = module.alb.target_group_arn
  alb_security_group_id = module.alb.security_group_id
  container_port        = 8000
  health_check_command  = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)\""]
  log_retention_days    = var.log_retention_days
  enable_autoscaling    = true
  min_capacity          = var.web_min_capacity
  max_capacity          = var.web_max_capacity
  tags                  = local.tags
}

module "worker" {
  source             = "../../modules/ecs_service"
  name_prefix        = var.name_prefix
  service_name       = "worker"
  container_name     = "worker"
  aws_region         = var.aws_region
  vpc_id             = var.vpc_id
  private_subnet_ids = var.private_subnet_ids
  cluster_arn        = aws_ecs_cluster.this.arn
  cluster_name       = aws_ecs_cluster.this.name
  image_uri          = var.image_uri
  command            = ["python", "-m", "chatbot.entrypoints.worker"]
  cpu                = var.worker_cpu
  memory             = var.worker_memory
  desired_count      = var.worker_desired_count
  stop_timeout       = 60
  execution_role_arn = aws_iam_role.ecs_execution.arn
  task_role_arn      = aws_iam_role.ecs_task.arn
  environment        = local.shared_env_list
  secrets            = local.secrets_list
  log_retention_days = var.log_retention_days
  enable_autoscaling = true
  min_capacity       = var.worker_min_capacity
  max_capacity       = var.worker_max_capacity
  tags               = local.tags
}

resource "aws_cloudwatch_log_group" "poller" {
  name              = "/ecs/${var.name_prefix}-poller"
  retention_in_days = var.log_retention_days
  tags              = local.tags
}

resource "aws_security_group" "poller" {
  name        = "${var.name_prefix}-poller-sg"
  description = "Security group for scheduled courier reconciliation poller"
  vpc_id      = var.vpc_id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = local.tags
}

resource "aws_ecs_task_definition" "poller" {
  family                   = "${var.name_prefix}-poller"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = tostring(var.poller_cpu)
  memory                   = tostring(var.poller_memory)
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name        = "poller"
      image       = var.image_uri
      essential   = true
      command     = ["python", "-m", "chatbot.entrypoints.poller"]
      stopTimeout = 30
      environment = local.shared_env_list
      secrets     = local.secrets_list
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.poller.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "poller"
        }
      }
    }
  ])

  tags = local.tags
}

resource "aws_iam_role" "poller_events" {
  name = "${var.name_prefix}-poller-events-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sts:AssumeRole"
      }
    ]
  })

  tags = local.tags
}

resource "aws_iam_role_policy" "poller_events" {
  name = "${var.name_prefix}-poller-events-policy"
  role = aws_iam_role.poller_events.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["ecs:RunTask"]
        Resource = [aws_ecs_task_definition.poller.arn]
      },
      {
        Effect = "Allow"
        Action = ["iam:PassRole"]
        Resource = [
          aws_iam_role.ecs_execution.arn,
          aws_iam_role.ecs_task.arn
        ]
      }
    ]
  })
}

resource "aws_cloudwatch_event_rule" "poller" {
  name                = "${var.name_prefix}-poller-schedule"
  schedule_expression = var.poller_schedule_expression
  tags                = local.tags
}

resource "aws_cloudwatch_event_target" "poller" {
  rule     = aws_cloudwatch_event_rule.poller.name
  arn      = aws_ecs_cluster.this.arn
  role_arn = aws_iam_role.poller_events.arn

  ecs_target {
    launch_type         = "FARGATE"
    task_count          = 1
    task_definition_arn = aws_ecs_task_definition.poller.arn

    network_configuration {
      subnets          = var.private_subnet_ids
      security_groups  = [aws_security_group.poller.id]
      assign_public_ip = false
    }
  }
}

resource "aws_vpc_security_group_ingress_rule" "valkey_from_web" {
  security_group_id            = module.valkey.security_group_id
  referenced_security_group_id = module.web.security_group_id
  from_port                    = module.valkey.port
  to_port                      = module.valkey.port
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "valkey_from_worker" {
  security_group_id            = module.valkey.security_group_id
  referenced_security_group_id = module.worker.security_group_id
  from_port                    = module.valkey.port
  to_port                      = module.valkey.port
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "valkey_from_poller" {
  security_group_id            = module.valkey.security_group_id
  referenced_security_group_id = aws_security_group.poller.id
  from_port                    = module.valkey.port
  to_port                      = module.valkey.port
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_web" {
  security_group_id            = module.rds.security_group_id
  referenced_security_group_id = module.web.security_group_id
  from_port                    = module.rds.port
  to_port                      = module.rds.port
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_worker" {
  security_group_id            = module.rds.security_group_id
  referenced_security_group_id = module.worker.security_group_id
  from_port                    = module.rds.port
  to_port                      = module.rds.port
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_poller" {
  security_group_id            = module.rds.security_group_id
  referenced_security_group_id = aws_security_group.poller.id
  from_port                    = module.rds.port
  to_port                      = module.rds.port
  ip_protocol                  = "tcp"
}
