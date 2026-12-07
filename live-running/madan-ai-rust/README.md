# APU Madan AI — Rust service

This is the Rust-native application logic for the Madan AI tab embedded in the existing APU Site dashboard.

## Runtime
- Axum HTTP service using Rust 2024.
- Defaults to `127.0.0.1:3101`; refuses non-loopback bindings.
- Stateless APIs; no transcript, DPR, manpower, BOQ or project database writes.
- No API keys and no external AI inference.
- Browser mic transcription remains in the APU dashboard's browser UI; wording, glossary, DPR-draft formatting and water-flow arithmetic run in Rust.

## Endpoints
- `GET /health`
- `GET /api/config`
- `POST /api/analyse`
- `POST /api/dpr-draft`
- `POST /api/water-flow`

## Build and test

```bash
cargo fmt --check
cargo test --locked
cargo build --release --locked
```

See `../../docs/MADAN_AI_RUST_APU_DEPLOYMENT.md` for integration and deployment. Do not bind to a public interface.
