# BESS Design Studio

For structural codebase exploration, use the installed `codebase-memory` skill.

- Keep desktop composition and Dockview registrations in `apps/desktop/src/app`. Put behavior, components and tests with their feature. Put reusable view primitives and typed native IPC in `shared`; feature internals are private.
- Cross-feature callers use each feature's public entry point. Shared UI and IPC must stay independent of features and application composition.
- Put engineering validation with its Python domain and persistence adapters in `bess_core/storage`. Dependencies point from desktop/server adapters toward engineering. Keep the existing `bess_core` sidecar entry point operational.
- Keep Studio accounts, shared chat, and worker orchestration under `bess_core/server`; keep solver adapters under `bess_core/integrations`. The engineering domain does not import the server or desktop broker.
- Preserve project membership checks, optimistic revision and CAD version checks, and revision IDs on solver results. Solver workers execute registered fixtures only.
- Keep ChatGPT access and refresh tokens in the sender's Windows profile. Neither server storage nor renderer IPC carries them. Treat the model catalog as account-specific.
- Split modules when independent responsibilities change for different reasons. Keep a feature's UI and transport types in the same public contract where possible.
