variable "project_id" {
  description = "Google Cloud project ID for deploying the Meal Planner Concierge Agent."
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run, Vertex AI, and Secret Manager."
  type        = string
  default     = "us-central1"
}

variable "firestore_location" {
  description = "Location ID for the Firestore Native database."
  type        = string
  default     = "nam5"
}

variable "service_name" {
  description = "Cloud Run service name for the agent runtime."
  type        = string
  default     = "meal-planner-concierge-agent"
}

variable "container_image" {
  description = "Container image URI built for the ADK agent service."
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}
