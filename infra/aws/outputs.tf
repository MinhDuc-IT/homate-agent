output "instance_id" {
  value = aws_instance.hub.id
}

output "public_ip" {
  description = "Create a DNS A record pointing your HomeMate subdomain to this Elastic IP."
  value       = aws_eip.hub.public_ip
}

output "data_volume_id" {
  description = "Persistent encrypted application/Docker volume. Snapshot before replacement or teardown."
  value       = aws_ebs_volume.data.id
}

output "image_registry" {
  description = "Copy this into IMAGE_REGISTRY in .env.production."
  value       = trimsuffix(aws_ecr_repository.service["backend"].repository_url, "/backend")
}

output "registry_host" {
  description = "ECR hostname for docker login (without the repository namespace)."
  value       = split("/", aws_ecr_repository.service["backend"].repository_url)[0]
}

output "availability_zone" {
  value = local.availability_zone
}

output "repository_urls" {
  value = { for name, repository in aws_ecr_repository.service : name => repository.repository_url }
}

output "ssm_command" {
  description = "Requires the Session Manager plugin locally; AWS Console Session Manager also works."
  value       = "aws ssm start-session --region ${var.aws_region} --target ${aws_instance.hub.id}"
}

output "aws_region" {
  value = var.aws_region
}

output "budget_enabled" {
  value = var.budget_email != null
}
