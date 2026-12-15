resource "azurerm_resource_group" "orders" {
  name     = "rg-${var.archive_name}"
  location = var.azure_location
  tags     = local.tags
}

resource "azurerm_storage_account" "orders" {
  name                              = var.archive_name
  resource_group_name               = azurerm_resource_group.orders.name
  location                          = azurerm_resource_group.orders.location
  account_kind                      = "StorageV2"
  account_tier                      = "Standard"
  account_replication_type          = "ZRS"
  https_traffic_only_enabled        = true
  min_tls_version                   = "TLS1_2"
  allow_nested_items_to_be_public   = false
  shared_access_key_enabled         = false
  public_network_access_enabled     = false
  infrastructure_encryption_enabled = true
  tags                              = local.tags

  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_storage_container" "orders" {
  name                  = "orders"
  storage_account_id    = azurerm_storage_account.orders.id
  container_access_type = "private"

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_storage_management_policy" "orders" {
  storage_account_id = azurerm_storage_account.orders.id
  rule {
    name    = "expirePreviousVersions"
    enabled = true
    filters {
      blob_types   = ["blockBlob"]
      prefix_match = ["orders/"]
    }
    actions {
      version {
        delete_after_days_since_creation = var.previous_version_days
      }
    }
  }
}
