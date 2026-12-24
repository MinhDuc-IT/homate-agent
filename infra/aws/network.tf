locals {
  name              = "${var.project_name}-${var.environment}"
  availability_zone = var.availability_zone != null ? var.availability_zone : data.aws_availability_zones.available.names[0]
}

data "aws_availability_zones" "available" {
  state = "available"
  filter {
    name   = "zone-type"
    values = ["availability-zone"]
  }
}

resource "aws_vpc" "hub" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = local.name }
}

resource "aws_subnet" "hub" {
  vpc_id                  = aws_vpc.hub.id
  cidr_block              = var.subnet_cidr
  availability_zone       = local.availability_zone
  map_public_ip_on_launch = false
  tags                    = { Name = "${local.name}-public" }
}

resource "aws_internet_gateway" "hub" {
  vpc_id = aws_vpc.hub.id
  tags   = { Name = local.name }
}

resource "aws_route_table" "hub" {
  vpc_id = aws_vpc.hub.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.hub.id
  }
  tags = { Name = "${local.name}-public" }
}

resource "aws_route_table_association" "hub" {
  subnet_id      = aws_subnet.hub.id
  route_table_id = aws_route_table.hub.id
}

resource "aws_security_group" "hub" {
  name_prefix = "${local.name}-"
  description = "Public HTTP/HTTPS; optional restricted SSH. Internal APIs stay in Docker."
  vpc_id      = aws_vpc.hub.id
  tags        = { Name = local.name }
}

resource "aws_vpc_security_group_ingress_rule" "web" {
  for_each          = toset(["80", "443"])
  security_group_id = aws_security_group.hub.id
  description       = each.key == "80" ? "ACME challenge and HTTPS redirect" : "HomeMate HTTPS and WSS"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = tonumber(each.key)
  to_port           = tonumber(each.key)
}

resource "aws_vpc_security_group_ingress_rule" "ssh" {
  for_each          = var.admin_ssh_cidrs
  security_group_id = aws_security_group.hub.id
  description       = "Administrator SSH"
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

resource "aws_vpc_security_group_egress_rule" "outbound" {
  security_group_id = aws_security_group.hub.id
  description       = "OS updates, ECR, SSM, ACME and configured AI providers"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}
