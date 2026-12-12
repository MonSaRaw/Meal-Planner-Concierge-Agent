output "service_account_email" {
  description = "Least-privilege service account email assigned to the agent runtime."
  value       = google_service_account.agent_runtime.email
}

output "secret_manager_secret_id" {
  description = "Secret Manager resource ID for storing GEMINI_API_KEY."
  value       = google_secret_manager_secret.gemini_api_key.id
}

output "cloud_run_service_url" {
  description = "Deployed Cloud Run service URL for the Meal Planner Concierge Agent."
  value       = google_cloud_run_v2_service.agent_service.uri
}
