---
edit_id: patch-google-vertex-models
filename: config.yaml
---

model:
  default: google/gemini-3-flash-preview
  provider: vertex
model_aliases:
  flash:
    model: google/gemini-3-flash-preview
    provider: vertex
  flash-35:
    model: google/gemini-3.5-flash
    provider: vertex
  lite:
    model: google/gemini-3.1-flash-lite
    provider: vertex
  pro:
    model: google/gemini-3.1-pro-preview
    provider: vertex
