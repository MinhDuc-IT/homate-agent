data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
  dynamic "filter" {
    for_each = var.ami_id == null ? [] : [var.ami_id]
    content {
      name   = "image-id"
      values = [filter.value]
    }
  }
}

data "aws_ec2_instance_type" "hub" {
  instance_type = var.instance_type
}

resource "aws_ebs_volume" "data" {
  availability_zone = local.availability_zone
  type              = "gp3"
  size              = var.data_volume_gb
  encrypted         = true
  tags              = { Name = "${local.name}-data" }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_instance" "hub" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.hub.id
  vpc_security_group_ids = [aws_security_group.hub.id]
  # The subnet disables automatic public IPs; aws_eip.hub owns the public IP.
  # Explicit false here causes a replacement diff after the EIP is attached.
  iam_instance_profile        = aws_iam_instance_profile.hub.name
  key_name                    = var.ssh_key_name
  user_data_replace_on_change = true
  user_data = templatefile("${path.module}/templates/bootstrap.sh.tftpl", {
    mount_script = base64encode(templatefile("${path.module}/templates/mount-data.sh.tftpl", {
      volume_id = aws_ebs_volume.data.id
    }))
  })

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gb
    encrypted             = true
    delete_on_termination = true
  }
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }

  depends_on = [aws_route_table_association.hub, aws_iam_role_policy_attachment.ssm]
  tags       = { Name = local.name }

  lifecycle {
    # A newly published Ubuntu image must not replace a running hub implicitly.
    # Use an explicit -replace=aws_instance.hub during a maintenance window.
    ignore_changes = [ami]
    precondition {
      condition     = contains(data.aws_ec2_instance_type.hub.supported_architectures, "x86_64") && data.aws_ec2_instance_type.hub.hypervisor == "nitro"
      error_message = "Choose a Nitro-based x86_64 instance; these images and disk identification require it."
    }
    precondition {
      condition     = (var.ssh_key_name == null) == (length(var.admin_ssh_cidrs) == 0)
      error_message = "Provide both ssh_key_name and admin_ssh_cidrs, or leave both unset and use SSM."
    }
  }
}

resource "aws_volume_attachment" "data" {
  device_name                    = "/dev/sdf"
  volume_id                      = aws_ebs_volume.data.id
  instance_id                    = aws_instance.hub.id
  stop_instance_before_detaching = true
  force_detach                   = false
}

resource "aws_eip" "hub" {
  domain     = "vpc"
  instance   = aws_instance.hub.id
  depends_on = [aws_internet_gateway.hub]
  tags       = { Name = local.name }
}
