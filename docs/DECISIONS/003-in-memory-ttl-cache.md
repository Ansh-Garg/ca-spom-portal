# ADR-003: In-Memory TTL Cache (No Redis)
- **Context:** Single-instance Python server on Render had high latency when repeating global reads and user dashboard aggregates against Neon.
- **Decision:** Use a thread-safe in-memory `_TTLCache` (5-min global with write invalidation; 45s per-user invalidated on save) + HTTP `gzip` & `ETag`.
- **Consequences:** Eliminates redundant DB queries with zero extra paid infrastructure. Revisit only if scaling horizontally across multiple web instances.
