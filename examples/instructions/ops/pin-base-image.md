---
description: Pin the base image
paths:
  - '**/Dockerfile'
added:
  - '^FROM\s+\S+:latest\b'
match:
  - 'Dockerfile: FROM python:latest'
  - 'services/api/Dockerfile: FROM node:latest AS build'
skip:
  - 'Dockerfile: FROM python:3.12-slim'
---
A latest tag changes under you.
