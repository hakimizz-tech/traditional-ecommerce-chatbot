resource "aws_elasticache_subnet_group" "this" {
  name       = "${var.name_prefix}-valkey-subnets"
  subnet_ids = var.subnet_ids
  tags       = var.tags
}

resource "aws_security_group" "this" {
  name        = "${var.name_prefix}-valkey-sg"
  description = "Security group for Valkey session and cache replication groups"
  vpc_id      = var.vpc_id
  tags        = var.tags
}

resource "aws_elasticache_parameter_group" "sessions" {
  name   = "${var.name_prefix}-valkey-sessions"
  family = var.parameter_group_family

  parameter {
    name  = "maxmemory-policy"
    value = "noeviction"
  }

  tags = var.tags
}

resource "aws_elasticache_parameter_group" "cache" {
  name   = "${var.name_prefix}-valkey-cache"
  family = var.parameter_group_family

  parameter {
    name  = "maxmemory-policy"
    value = "volatile-lru"
  }

  tags = var.tags
}

resource "aws_elasticache_replication_group" "sessions" {
  replication_group_id       = "${var.name_prefix}-sessions"
  description                = "Valkey session, token, rate-limit, and idempotency store"
  engine                     = "valkey"
  engine_version             = var.engine_version
  node_type                  = var.node_type
  port                       = var.port
  parameter_group_name       = aws_elasticache_parameter_group.sessions.name
  subnet_group_name          = aws_elasticache_subnet_group.this.name
  security_group_ids         = [aws_security_group.this.id]
  num_cache_clusters         = var.num_cache_clusters
  automatic_failover_enabled = var.num_cache_clusters > 1
  multi_az_enabled           = var.num_cache_clusters > 1
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  snapshot_retention_limit   = var.snapshot_retention_limit
  auto_minor_version_upgrade = true
  tags                       = var.tags
}

resource "aws_elasticache_replication_group" "cache" {
  replication_group_id       = "${var.name_prefix}-cache"
  description                = "Valkey evictable catalog, stock band, and tracking cache"
  engine                     = "valkey"
  engine_version             = var.engine_version
  node_type                  = var.node_type
  port                       = var.port
  parameter_group_name       = aws_elasticache_parameter_group.cache.name
  subnet_group_name          = aws_elasticache_subnet_group.this.name
  security_group_ids         = [aws_security_group.this.id]
  num_cache_clusters         = var.num_cache_clusters
  automatic_failover_enabled = var.num_cache_clusters > 1
  multi_az_enabled           = var.num_cache_clusters > 1
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  snapshot_retention_limit   = 0
  auto_minor_version_upgrade = true
  tags                       = var.tags
}
