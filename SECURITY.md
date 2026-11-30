# Security Policy

## Local-First & Privacy Guarantees
- **100% Local Execution:** Downloads run directly on your Windows machine.
- **Zero Telemetry:** No analytics, tracking, or external reporting.
- **No Account Required:** Works without signing in or storing credentials.

## Verifying Release Integrity
Always verify the SHA-256 checksum of `YouTube.Downloader.zip` from the official GitHub Releases page before running:

```powershell
Get-FileHash .\YouTube.Downloader.zip -Algorithm SHA256
```

Expected SHA-256 for `v1.0.0`:
`7C538705355E3825E236B5C55FF10557F2A3EE85B846488385E1D997D40C57F2`

## Reporting a Vulnerability
If you discover a security issue, please open a private security advisory or issue on GitHub with reproduction steps and without posting sensitive personal data or credentials.
