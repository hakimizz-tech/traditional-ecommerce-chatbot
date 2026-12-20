output "security_group_id" {
  value = aws_security_group.this.id
}

output "port" {
  value = var.port
}

output "session_endpoint" {
  value = aws_elasticache_replication_group.sessions.primary_endpoint_address
}

output "cache_endpoint" {
  value = aws_elasticache_replication_group.cache.primary_endpoint_address
}

output "session_url" {
  value = "rediss://${aws_elasticache_replication_group.sessions.primary_endpoint_address}:${var.port}/0"
}

output "cache_url" {
  value = "rediss://${aws_elasticache_replication_group.cache.primary_endpoint_address}:${var.port}/0"
}
