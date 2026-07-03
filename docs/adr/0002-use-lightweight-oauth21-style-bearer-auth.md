# Use lightweight OAuth 2.1-style bearer authentication

The service will expose APIs protected by bearer access tokens, refresh tokens, and mail-specific scopes such as `mail:send`, `mail:read`, and `mail:delete`. This gives API consumers a shape close to OAuth 2.1 expectations without committing the first version to a complete third-party client authorisation server, consent screen, or external identity provider.

## Considered Options

- Local username and password with simple session cookies
- API keys only
- Full OAuth/OIDC provider
- Lightweight OAuth 2.1-style bearer tokens and scopes

## Consequences

The mail API can later be integrated with a larger project's identity system by replacing the token issuing layer while keeping the scope-checked mail endpoints.
