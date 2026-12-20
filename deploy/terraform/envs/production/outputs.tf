output "cluster_name" {
  value = aws_ecs_cluster.this.name
}

output "cdn_domain_name" {
  value = module.cdn.domain_name
}

output "alb_dns_name" {
  value = module.alb.alb_dns_name
}

output "valkey_session_url" {
  value = module.valkey.session_url
}

output "valkey_cache_url" {
  value = module.valkey.cache_url
}

output "rds_endpoint" {
  value = module.rds.endpoint
}

output "rds_master_user_secret_arn" {
  value = module.rds.master_user_secret_arn
}

output "courier_queue_url" {
  value = module.sqs.courier_queue_url
}

output "events_queue_url" {
  value = module.sqs.events_queue_url
}

output "web_task_definition_arn" {
  value = module.web.task_definition_arn
}

output "worker_task_definition_arn" {
  value = module.worker.task_definition_arn
}

output "poller_task_definition_arn" {
  value = aws_ecs_task_definition.poller.arn
}
