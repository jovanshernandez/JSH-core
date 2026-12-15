# Order archive · AWS and Azure

**Can two platform teams protect the same kind of order record without managing two sets of retention settings?** This Terraform example gives them a shared name, ownership tags and cleanup threshold. The tests check both cloud configurations together, while each provider keeps its own storage model.

[Shared settings](main.tf) · [S3 controls](aws.tf) · [Blob controls](azure.tf) · [Contract tests](archive.tftest.hcl)

## Run a design review

From this directory, use Terraform 1.9 or newer in the 1.x series. Initialization downloads the locked providers. The tests use local mock providers. No cloud account, subscription, credentials or real order records are needed.

```sh
terraform fmt -check -recursive
terraform init -backend=false -input=false -lockfile=readonly
terraform validate
terraform test
```

Expect three passing runs. The first uses a 45-day threshold to check that both providers receive the requested value. The other two confirm that Terraform rejects a 29-day threshold and an incompatible name. For a regression exercise, change `block_public_policy` to `false` in a disposable copy, repeat the mock test and observe the public access assertion fail.

## What the design protects

| Decision | Amazon S3 | Azure Blob Storage |
| --- | --- | --- |
| Who can read orders? | Block all four public access paths, disable ACLs and rely on IAM | Private container, disabled anonymous access, shared keys and public networking |
| How is data protected? | Default SSE-S3 encryption and a bucket policy that denies plaintext transport | Infrastructure encryption, HTTPS only and TLS 1.2 minimum |
| What if an order is overwritten? | Bucket versioning, no forced emptying during destruction | Zone-redundant storage, blob versioning and seven-day blob soft delete |
| What limits storage growth? | Expire noncurrent versions after 90 days by default | Remove previous block blob versions in the orders container based on creation age |

**The same threshold yields different recovery windows.** A year-old order overwritten today starts its [S3 noncurrent age](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intro-lifecycle-rules.html) today. On [Azure, creation age](https://learn.microsoft.com/en-us/azure/storage/blobs/lifecycle-management-policy-structure) can already exceed the threshold. Confirm the required window after overwrite with the data owner before choosing a policy. Both examples leave current objects out of lifecycle deletion.

## Production decisions

- **Operations and security.** The root module describes both stores together. A real apply would target both clouds. Split environments and state by ownership, use short-lived identities and add scoped writer and recovery roles. The S3 public service endpoint remains reachable over HTTPS. Azure needs private connectivity and DNS before clients can read blobs.
- **Reliability.** The two stores are independent. No replication, order writer, restore automation or regulatory retention lock is provided. Test a restore against synthetic records and compare checksums. Review the [recovery drill](../recovery/) for a separate application-level exercise.
- **Performance, cost and sustainability.** Measure retrieval latency at peak demand, stored bytes per order and stale versions before changing the threshold. Budget for both stores, requests, retained versions, data transfer and Azure redundancy. Agree on a current-record deletion policy to control long-term growth.
- **Validation limits.** Mock tests check Terraform configuration. Live permissions, private endpoints, global name availability, regional feature support, runtime behavior and cost remain unverified. Terraform blocks planned destruction of the Azure account and container while their lifecycle rules remain in configuration.

## Cleanup

The mock suite creates no cloud resources. It runs in memory and discards the test state. In a separately approved sandbox, verify the account, data owner, retention obligations and a tested restore before planning removal. S3 aborts unfinished multipart uploads after seven days. Current objects and their historical versions still need an explicit retention decision. Have a second engineer review the destruction plan, including the Azure resource group and any resources other teams have added. Never drop a protection rule as a routine test step.
