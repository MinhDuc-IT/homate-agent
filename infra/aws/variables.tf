variable "aws_region" {
  description = "AWS region for the single-host hub."
  type        = string
  default     = "ap-southeast-2"
}

variable "aws_account_id" {
  description = "Optional expected account ID to guard against deploying into the wrong account."
  type        = string
  default     = null
  validation {
    condition     = var.aws_account_id == null ? true : can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "aws_account_id must contain 12 digits."
  }
}

variable "project_name" {
  description = "Resource/ECR namespace; use a different name for an independent deployment in the same account/region."
  type        = string
  default     = "homate"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.project_name))
    error_message = "Use 3-25 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "environment" {
  type    = string
  default = "demo"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,14}$", var.environment))
    error_message = "environment must be a short lowercase name."
  }
}

variable "instance_type" {
  description = "A Nitro-based x86_64 instance type; hardware compatibility is checked before creation."
  type        = string
  default     = "m7i-flex.large"
}

variable "ami_id" {
  description = "Optional specific official Ubuntu 24.04 amd64 AMI. Existing instances retain their AMI until explicitly replaced."
  type        = string
  default     = null
  validation {
    condition     = var.ami_id == null ? true : can(regex("^ami-([0-9a-f]{8}|[0-9a-f]{17})$", var.ami_id))
    error_message = "ami_id must be an AWS AMI ID."
  }
}

variable "availability_zone" {
  description = "Optional AZ; the instance, subnet and persistent volume must remain in the same AZ."
  type        = string
  default     = null
}

variable "vpc_cidr" {
  type    = string
  default = "10.42.0.0/16"
  validation {
    condition     = can(cidrnetmask(var.vpc_cidr))
    error_message = "vpc_cidr must be an IPv4 CIDR."
  }
}

variable "subnet_cidr" {
  type    = string
  default = "10.42.1.0/24"
  validation {
    condition     = can(cidrnetmask(var.subnet_cidr))
    error_message = "subnet_cidr must be an IPv4 CIDR inside vpc_cidr."
  }
}

variable "root_volume_gb" {
  description = "Disposable operating-system disk; application and Docker data use the separate data volume."
  type        = number
  default     = 20
  validation {
    condition     = var.root_volume_gb >= 16 && floor(var.root_volume_gb) == var.root_volume_gb
    error_message = "root_volume_gb must be an integer of at least 16 GiB."
  }
}

variable "data_volume_gb" {
  description = "Persistent encrypted gp3 data volume. Grow only; shrinking requires migration to another volume."
  type        = number
  default     = 80
  validation {
    condition     = var.data_volume_gb >= 40 && floor(var.data_volume_gb) == var.data_volume_gb
    error_message = "data_volume_gb must be an integer of at least 40 GiB."
  }
}

variable "ssh_key_name" {
  description = "Optional existing EC2 key pair in this region. No private key is created or stored by Terraform."
  type        = string
  default     = null
}

variable "admin_ssh_cidrs" {
  description = "Optional administrator IPv4 CIDRs (/24 or narrower); empty means SSH is closed. Use SSM by default."
  type        = set(string)
  default     = []
  validation {
    condition = alltrue([for cidr in var.admin_ssh_cidrs :
      can(cidrnetmask(cidr)) && try(tonumber(split("/", cidr)[1]) >= 24, false)
    ])
    error_message = "SSH CIDRs must be valid IPv4 networks /24 or narrower; prefer your public IP /32."
  }
}

variable "budget_email" {
  description = "Optional recipient of account-wide monthly budget alerts; null skips budget creation."
  type        = string
  default     = null
  validation {
    condition     = var.budget_email == null ? true : can(regex("^[^ @]+@[^ @]+\\.[^ @]+$", var.budget_email))
    error_message = "budget_email must be an email address."
  }
}

variable "monthly_budget_usd" {
  description = "Alert threshold, not a spending cap or cost estimate. Used only when budget_email is set."
  type        = number
  default     = 50
  validation {
    condition     = var.monthly_budget_usd >= 1
    error_message = "monthly_budget_usd must be at least 1 USD."
  }
}

variable "tags" {
  type    = map(string)
  default = {}
}
