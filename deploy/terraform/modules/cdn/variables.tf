variable "name_prefix" {
  type = string
}

variable "alb_dns_name" {
  type = string
}

variable "aliases" {
  type    = list(string)
  default = []
}

variable "cloudfront_certificate_arn" {
  type    = string
  default = null
}

variable "price_class" {
  type    = string
  default = "PriceClass_All"
}

variable "waf_rate_limit" {
  type    = number
  default = 2000
}

variable "static_path_pattern" {
  type    = string
  default = "/assets/*"
}

variable "tags" {
  type    = map(string)
  default = {}
}
