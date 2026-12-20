variable "aws_region" {
  type    = string
  default = "af-south-1"
}

variable "name_prefix" {
  type    = string
  default = "chatbot-prod"
}

variable "app_env" {
  type    = string
  default = "production"
}

variable "log_level" {
  type    = string
  default = "INFO"
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "image_uri" {
  type = string
}

variable "active_flow_version" {
  type    = string
  default = "2026.12.1"
}

variable "alb_certificate_arn" {
  type = string
}

variable "alb_deletion_protection" {
  type    = bool
  default = true
}

variable "alb_ingress_cidr_blocks" {
  type    = list(string)
  default = ["0.0.0.0/0"]
}

variable "alb_ingress_prefix_list_ids" {
  type    = list(string)
  default = []
}

variable "cloudfront_aliases" {
  type    = list(string)
  default = []
}

variable "cloudfront_certificate_arn" {
  type    = string
  default = null
}

variable "waf_rate_limit" {
  type    = number
  default = 2000
}

variable "catalog_api_url" {
  type = string
}

variable "inventory_api_url" {
  type = string
}

variable "oms_api_url" {
  type = string
}

variable "courier_api_url" {
  type = string
}

variable "sms_gateway_url" {
  type = string
}

variable "ticketing_api_url" {
  type = string
}

variable "jwks_url" {
  type    = string
  default = ""
}

variable "secrets" {
  type    = map(string)
  default = {}
}

variable "poller_schedule_expression" {
  type    = string
  default = "rate(15 minutes)"
}

variable "log_retention_days" {
  type    = number
  default = 90
}

variable "valkey_node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "valkey_num_clusters" {
  type    = number
  default = 2
}

variable "valkey_engine_version" {
  type    = string
  default = "8.0"
}

variable "valkey_parameter_group_family" {
  type    = string
  default = "valkey8"
}

variable "rds_instance_class" {
  type    = string
  default = "db.t4g.small"
}

variable "rds_allocated_storage" {
  type    = number
  default = 20
}

variable "rds_max_allocated_storage" {
  type    = number
  default = 100
}

variable "rds_engine_version" {
  type    = string
  default = "17"
}

variable "rds_multi_az" {
  type    = bool
  default = true
}

variable "rds_backup_retention_period" {
  type    = number
  default = 14
}

variable "rds_deletion_protection" {
  type    = bool
  default = true
}

variable "rds_skip_final_snapshot" {
  type    = bool
  default = false
}

variable "web_cpu" {
  type    = number
  default = 512
}

variable "web_memory" {
  type    = number
  default = 1024
}

variable "web_desired_count" {
  type    = number
  default = 2
}

variable "web_min_capacity" {
  type    = number
  default = 2
}

variable "web_max_capacity" {
  type    = number
  default = 10
}

variable "worker_cpu" {
  type    = number
  default = 512
}

variable "worker_memory" {
  type    = number
  default = 1024
}

variable "worker_desired_count" {
  type    = number
  default = 2
}

variable "worker_min_capacity" {
  type    = number
  default = 1
}

variable "worker_max_capacity" {
  type    = number
  default = 8
}

variable "poller_cpu" {
  type    = number
  default = 256
}

variable "poller_memory" {
  type    = number
  default = 512
}
