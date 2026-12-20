variable "name_prefix" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "engine_version" {
  type    = string
  default = "8.0"
}

variable "parameter_group_family" {
  type    = string
  default = "valkey8"
}

variable "node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "num_cache_clusters" {
  type    = number
  default = 2
}

variable "port" {
  type    = number
  default = 6379
}

variable "snapshot_retention_limit" {
  type    = number
  default = 7
}

variable "tags" {
  type    = map(string)
  default = {}
}
