---
description: Check before opening something to the whole internet
paths:
  - '**/*.tf'
  - '**/*.yaml'
added:
  - '0\.0\.0\.0/0'
unless:
  - '^\s*(#|//)'
match:
  - 'infra/firewall.tf: cidr_blocks = ["0.0.0.0/0"]'
  - 'k8s/policy.yaml:     cidr: 0.0.0.0/0'
skip:
  - 'infra/firewall.tf: cidr_blocks = ["10.0.0.0/16"]'
  - 'infra/firewall.tf: # never use 0.0.0.0/0 here'
---
`0.0.0.0/0` means every IPv4 address. For incoming traffic, ask who really needs to get in and
narrow the range to them. A public website on port 443 may be fine; SSH or a database is not.
Outgoing traffic and default routes often use this range too, so check which this is.
