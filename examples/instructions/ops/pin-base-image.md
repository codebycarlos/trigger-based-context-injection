---
description: Pin the base image instead of using latest
paths:
  - '**/Dockerfile'
added:
  - '^\s*FROM\s+(--platform=\S+\s+)?\S+:latest(\s|$)'
match:
  - 'Dockerfile: FROM python:latest'
  - 'services/api/Dockerfile: FROM --platform=linux/amd64 node:latest AS build'
skip:
  - 'Dockerfile: FROM python:3.12-slim'
  - 'Dockerfile: # FROM python:latest'
---
`latest` points to a different image over time, so the same Dockerfile can build differently next
week. Name a version, such as `python:3.12-slim`.
