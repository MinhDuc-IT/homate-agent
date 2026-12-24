# Native mock provider: no credentials, AWS API calls, or resources are needed.
mock_provider "aws" {
  override_during = plan
  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-southeast-2a", "ap-southeast-2b"] }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_ami" {
    defaults = { id = "ami-0123456789abcdef0" }
  }
  mock_data "aws_ec2_instance_type" {
    defaults = { supported_architectures = ["x86_64"], hypervisor = "nitro" }
  }
  mock_resource "aws_ebs_volume" {
    defaults = { id = "vol-0123456789abcdef0" }
  }
  mock_resource "aws_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:ap-southeast-2:123456789012:repository/homate/test"
      repository_url = "123456789012.dkr.ecr.ap-southeast-2.amazonaws.com/homate/test"
    }
  }
}

run "default_hub" {
  command = plan

  assert {
    condition     = var.aws_region == "ap-southeast-2" && aws_instance.hub.instance_type == "m7i-flex.large"
    error_message = "Default hub must use the agreed region and instance size."
  }
  assert {
    condition     = aws_ebs_volume.data.size == 80 && aws_ebs_volume.data.encrypted && one(aws_instance.hub.root_block_device).encrypted
    error_message = "Application data must be on an encrypted, separate 80 GiB volume."
  }
  assert {
    condition     = one(aws_instance.hub.root_block_device).volume_size == 20 && one(aws_instance.hub.root_block_device).delete_on_termination
    error_message = "Only the operating-system disk is disposable."
  }
  assert {
    condition     = aws_volume_attachment.data.stop_instance_before_detaching && !aws_volume_attachment.data.force_detach
    error_message = "Do not detach a live data volume by force."
  }
  assert {
    condition     = one(aws_instance.hub.metadata_options).http_tokens == "required" && one(aws_instance.hub.metadata_options).http_put_response_hop_limit == 1
    error_message = "Require IMDSv2 and do not expose host IAM credentials to bridged containers."
  }
  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.ssh) == 0 && toset([for rule in aws_vpc_security_group_ingress_rule.web : rule.from_port]) == toset([80, 443])
    error_message = "Only HTTP/HTTPS are public by default; use SSM for management."
  }
  assert {
    condition     = alltrue([for repo in aws_ecr_repository.service : repo.image_tag_mutability == "IMMUTABLE" && !repo.force_delete]) && length(aws_ecr_repository.service) == 6
    error_message = "Keep six immutable image repositories; never force-delete them."
  }
  assert {
    condition     = alltrue([for policy in aws_ecr_lifecycle_policy.service : jsondecode(policy.policy).rules[0].selection.tagStatus == "untagged"])
    error_message = "Image cleanup must preserve release tags."
  }
  assert {
    condition = toset(jsondecode(aws_iam_role_policy.pull_images.policy).Statement[1].Action) == toset([
      "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"
    ]) && !contains(jsondecode(aws_iam_role_policy.pull_images.policy).Statement[1].Resource, "*")
    error_message = "The instance role may pull these repositories, not push or administer them."
  }
  assert {
    condition     = length(aws_budgets_budget.demo) == 0
    error_message = "Do not create an unusable email budget when no recipient is configured."
  }
}

run "bootstrap_fits_ec2_user_data" {
  command = plan
  assert {
    condition = length(templatefile("${path.module}/templates/bootstrap.sh.tftpl", {
      mount_script = base64encode(templatefile("${path.module}/templates/mount-data.sh.tftpl", {
        volume_id = "vol-0123456789abcdef0"
      }))
    })) <= 16384
    error_message = "Rendered bootstrap must fit the EC2 user-data limit."
  }
}

run "optional_budget" {
  command = plan
  variables {
    budget_email       = "owner@example.com"
    monthly_budget_usd = 50
  }
  assert {
    condition     = aws_budgets_budget.demo[0].limit_amount == "50" && length(aws_budgets_budget.demo[0].notification) == 2
    error_message = "Create the requested account-wide 80%/100% alerts."
  }
}

run "restricted_ssh" {
  command = plan
  variables {
    ssh_key_name    = "existing-key"
    admin_ssh_cidrs = ["192.0.2.1/32"]
  }
  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.ssh) == 1 && aws_vpc_security_group_ingress_rule.ssh["192.0.2.1/32"].from_port == 22
    error_message = "Optional SSH must be restricted to the configured administrator CIDR."
  }
}

run "reject_public_ssh" {
  command = plan
  variables {
    ssh_key_name    = "existing-key"
    admin_ssh_cidrs = ["0.0.0.0/0"]
  }
  expect_failures = [var.admin_ssh_cidrs]
}

run "reject_key_without_cidr" {
  command = plan
  variables {
    ssh_key_name = "existing-key"
  }
  expect_failures = [aws_instance.hub]
}

run "reject_arm_image_mismatch" {
  command = plan
  override_data {
    target = data.aws_ec2_instance_type.hub
    values = { supported_architectures = ["arm64"], hypervisor = "nitro" }
  }
  expect_failures = [aws_instance.hub]
}

run "reject_non_nvme_instance" {
  command = plan
  override_data {
    target = data.aws_ec2_instance_type.hub
    values = { supported_architectures = ["x86_64"], hypervisor = "xen" }
  }
  expect_failures = [aws_instance.hub]
}
