---
name: elasticsearch-client
description: Conventions for the @elastic/elasticsearch client
---

# Elasticsearch client conventions

- Use the official `@elastic/elasticsearch` JavaScript/TypeScript client. Prefer the current major version.
- Create client with single node URL or `cloud: { id }` for Elastic Cloud. Use `auth: { apiKey }`.
- Prefer async/await. Use `client.search()`, `client.index()`, `client.bulk()`.
- For ES|QL use `client.transport.request({ method: 'POST', path: '/_query', body: { query } })`.
- Handle errors with clear messages. Do not use deprecated APIs.

