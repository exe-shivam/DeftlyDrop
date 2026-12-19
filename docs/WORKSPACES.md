# Managed Workspaces (Mode B)

Mode B is an optional governance layer on top of DeftlyDrop's zero-account P2P core.

## Roles & Permissions

| Capability | Owner | Admin | Member | Viewer |
|---|---|---|---|---|
| View workspace, analytics & rooms | Yes | Yes | Yes | Yes |
| Create managed rooms & record metadata | Yes | Yes | Yes | No |
| Create API tokens (up to own role) | Yes | Yes | Yes | No |
| Invite members / revoke rooms / templates / webhooks / audit logs | Yes | Yes | No | No |
| Remove admins | Yes | No | No | No |

## Signed Workspace Room Tickets

When a member creates a managed room via `POST /api/v1/workspaces/{id}/rooms`, the server returns:
- `room`: metadata (`room_id`, `max_file_bytes`, `max_downloads`, `expires_at`, `recipient_mode`)
- `ticket`: HMAC-SHA256 signed token bound to `room_id`, `workspace_id`, `user_id`, and `exp`

When the host browser connects to `/ws`, it sends `{type: "register", v: 2, id, token, ticket}`. The signaling server (`api/signaling.py`) verifies the HMAC signature and checks SQLite to confirm the room has not expired or been revoked and the creator is still a workspace member.
