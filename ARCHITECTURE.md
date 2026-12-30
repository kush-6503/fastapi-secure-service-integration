# API integration design

```mermaid
flowchart LR
  C[Client JWT] --> V[Vendor FastAPI]
  C --> O[Order FastAPI]
  O -->|Validate vendor| V
  O --> P[(PostgreSQL)]
  V --> P
  W[Worker] --> P
  W -->|HMAC signed webhook| H[Approved HTTPS endpoint]
  P -->|Failed delivery| D[Dead-letter row]
  D -->|Authenticated replay| W
  O --> M[Prometheus] --> G[Grafana]
```

```mermaid
sequenceDiagram
  participant Client
  participant Order
  participant Vendor
  participant DB
  participant Worker
  participant Receiver
  Client->>Order: POST /orders (JWT, Idempotency-Key)
  Order->>Vendor: GET /vendors/{id}
  Vendor-->>Order: 200
  Order->>DB: Insert order + pending outbox
  Order-->>Client: 201
  Worker->>DB: Load pending events
  Worker->>Receiver: Signed POST (HMAC SHA256)
  alt temporary failure
    Receiver-->>Worker: 503
    Worker->>Receiver: Retry
  else success
    Receiver-->>Worker: 2xx
  end
  Worker->>DB: Save delivery status/attempts
```

Security: JWT signature, issuer, audience and scope verification, HTTPS webhook allowlisting, no redirects, HMAC signatures, and separate service credentials recommended. This local demonstration is **not hardened for unrestricted production internet access**: DNS rebinding and durable worker locking must be addressed at the network layer; do not publicly expose it.
