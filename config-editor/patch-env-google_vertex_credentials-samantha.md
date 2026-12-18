---
edit_id: patch-google_vertex_credentials
filename: .env
---

# This is the only way that works with Hermes, despite the guide at
# https://hermes-agent.nousresearch.com/docs/guides/google-vertex says to use
# VERTEX_CREDENTIALS_PATH first, and only GOOGLE_APPLICATION_CREDENTIALS as
# alternative
GOOGLE_APPLICATION_CREDENTIALS=/opt/data/hermes-samantha-gemini-prod-key.json
