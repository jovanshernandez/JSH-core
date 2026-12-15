variable "archive_name" {
  description = "Globally unique shared name for both the bucket and the storage account."
  type        = string
  nullable    = false
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{2,23}$", var.archive_name))
    error_message = "Use 3–24 lowercase letters and digits, starting with a letter."
  }
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "azure_location" {
  type    = string
  default = "eastus"
}

variable "previous_version_days" {
  description = "Cleanup threshold for previous versions only. The two providers use different age clocks."
  type        = number
  default     = 90
  nullable    = false
  validation {
    condition     = floor(var.previous_version_days) == var.previous_version_days && var.previous_version_days >= 30 && var.previous_version_days <= 365
    error_message = "Choose a whole number of days from 30 to 365."
  }
}

locals {
  tags = {
    service    = "orders"
    owner      = "platform"
    managed_by = "terraform"
  }
}

output "archive" {
  value = {
    s3   = "s3://${aws_s3_bucket.orders.bucket}/"
    blob = "https://${azurerm_storage_account.orders.name}.blob.core.windows.net/${azurerm_storage_container.orders.name}/"
  }
}
