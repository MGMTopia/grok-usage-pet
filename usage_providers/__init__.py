"""Usage providers for AI Quota Pet, one module per platform.

Each platform's endpoints are private and change without notice, so each one
keeps its own login, decryption and requests here, apart from the others:

  grok            SuperGrok / Grok Build (~/.grok/auth.json, CLI-proxy billing)
  cursor          Cursor dashboard and the Grok Bot weekly meter
  codex           Codex / ChatGPT (~/.codex/auth.json)
  claude          Claude Code and Claude Desktop subscription usage
  common          app paths, redaction, auth-file IO and parsing helpers
  windows_crypto  DPAPI and AES-GCM used by the Cursor and Claude Desktop readers

``fetch_usage`` aggregates them into one snapshot and re-exports every name.
"""
