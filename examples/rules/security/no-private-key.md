---
description: Never commit a private key
added:
  - '-----BEGIN [A-Z ]*PRIVATE KEY-----'
match:
  - 'deploy/id.pem: +-----BEGIN RSA PRIVATE KEY-----'
  - 'notes.txt: +-----BEGIN PRIVATE KEY-----'
skip:
  - 'deploy/id.pub: +-----BEGIN PUBLIC KEY-----'
---
Remove the key and rotate it.
