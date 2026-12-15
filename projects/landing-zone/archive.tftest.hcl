mock_provider "aws" {
  mock_resource "aws_s3_bucket" {
    defaults = {
      id  = "exampleorders"
      arn = "arn:aws:s3:::exampleorders"
    }
  }
}
mock_provider "azurerm" {
  mock_resource "azurerm_storage_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-exampleorders/providers/Microsoft.Storage/storageAccounts/exampleorders"
    }
  }
}

variables {
  archive_name          = "exampleorders"
  previous_version_days = 45
}

run "private_archives" {
  command = apply

  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.orders.block_public_acls,
      aws_s3_bucket_public_access_block.orders.ignore_public_acls,
      aws_s3_bucket_public_access_block.orders.block_public_policy,
      aws_s3_bucket_public_access_block.orders.restrict_public_buckets,
      aws_s3_bucket_ownership_controls.orders.rule[0].object_ownership == "BucketOwnerEnforced",
      !azurerm_storage_account.orders.allow_nested_items_to_be_public,
      !azurerm_storage_account.orders.shared_access_key_enabled,
      !azurerm_storage_account.orders.public_network_access_enabled,
      azurerm_storage_container.orders.container_access_type == "private"
    ])
    error_message = "Public access, ACLs or shared keys weakened the archive baseline."
  }

  assert {
    condition = alltrue([
      one(one(aws_s3_bucket_server_side_encryption_configuration.orders.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256",
      jsondecode(aws_s3_bucket_policy.transport.policy).Statement[0].Effect == "Deny",
      jsondecode(aws_s3_bucket_policy.transport.policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false",
      azurerm_storage_account.orders.https_traffic_only_enabled,
      azurerm_storage_account.orders.min_tls_version == "TLS1_2",
      azurerm_storage_account.orders.infrastructure_encryption_enabled
    ])
    error_message = "Encryption defaults or transport safeguards changed."
  }

  assert {
    condition = alltrue([
      !aws_s3_bucket.orders.force_destroy,
      aws_s3_bucket_versioning.orders.versioning_configuration[0].status == "Enabled",
      aws_s3_bucket_lifecycle_configuration.orders.rule[0].noncurrent_version_expiration[0].noncurrent_days == 45,
      aws_s3_bucket_lifecycle_configuration.orders.rule[0].abort_incomplete_multipart_upload[0].days_after_initiation == 7,
      length(aws_s3_bucket_lifecycle_configuration.orders.rule[0].expiration) == 0,
      azurerm_storage_account.orders.blob_properties[0].versioning_enabled,
      azurerm_storage_account.orders.account_replication_type == "ZRS",
      azurerm_storage_management_policy.orders.rule[0].actions[0].version[0].delete_after_days_since_creation == 45,
      length(azurerm_storage_management_policy.orders.rule[0].actions[0].base_blob) == 0
    ])
    error_message = "Preserve current orders and bound old version storage."
  }
}

run "reject_short_window" {
  command = plan
  variables { previous_version_days = 29 }
  expect_failures = [var.previous_version_days]
}

run "reject_incompatible_name" {
  command = plan
  variables { archive_name = "valid-in-s3-only" }
  expect_failures = [var.archive_name]
}
