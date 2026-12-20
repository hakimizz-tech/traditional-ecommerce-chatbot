variable "name_prefix" {
  type = string
}

variable "service_name" {
  type = string
}

variable "container_name" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "cluster_arn" {
  type = string
}

variable "cluster_name" {
  type = string
}

variable "image_uri" {
  type = string
}

variable "command" {
  type    = list(string)
  default = null
}

variable "cpu" {
  type    = number
  default = 512
}

variable "memory" {
  type    = number
  default = 1024
}

variable "desired_count" {
  type    = number
  default = 2
}

variable "stop_timeout" {
  type    = number
  default = 30
}

variable "execution_role_arn" {
  type = string
}

variable "task_role_arn" {
  type = string
}

variable "environment" {
  type = list(object({
    name  = string
    value = string
  }))
  default = []
}

variable "secrets" {
  type = list(object({
    name      = string
    valueFrom = string
  }))
  default = []
}

variable "enable_load_balancer" {
  type    = bool
  default = false
}

variable "target_group_arn" {
  type    = string
  default = null
}

variable "alb_security_group_id" {
  type    = string
  default = null
}

variable "container_port" {
  type    = number
  default = 8000
}

variable "health_check_command" {
  type    = list(string)
  default = null
}

variable "health_check_grace_period_seconds" {
  type    = number
  default = 30
}

variable "log_retention_days" {
  type    = number
  default = 90
}

variable "enable_autoscaling" {
  type    = bool
  default = true
}

variable "min_capacity" {
  type    = number
  default = 1
}

variable "max_capacity" {
  type    = number
  default = 8
}

variable "autoscaling_cpu_target" {
  type    = number
  default = 65
}

variable "tags" {
  type    = map(string)
  default = {}
}
