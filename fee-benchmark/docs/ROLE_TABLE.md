# Role table (CLI-US-004)

Enforced on the server for every request by `feebench/access.py`. Every view declares
`@access(PUBLIC|STAFF|ADMIN)`. The app refuses to start, and
`tests/test_us004_permissions.py::test_us004_ac6_*` fails, if any route has no declared role.
A route added at runtime without a role is refused with 403 (fail closed).

- **public**: anyone. Only the sign-in page, the health check, the one-time set-password link and the stylesheet.
- **staff**: any signed-in Admin or Reviewer.
- **admin**: Admin only. Reviewers get 403 (API: JSON 403; pages: "Not allowed").

Signed out: `/api/*` returns 401; `/files/*` returns 401 with the sign-in page; other pages redirect to `/sign-in`.

| Route | Methods | Role |
|---|---|---|
| `/` | GET | staff |
| `/admin/audit` | GET | admin |
| `/admin/audit/<int:entry_id>` | GET | admin |
| `/admin/fee-types` | GET | admin |
| `/admin/settings` | GET, POST | admin |
| `/admin/suggestions` | GET | admin |
| `/admin/users` | GET | admin |
| `/admin/users` | POST | admin |
| `/admin/users/<int:user_id>/deactivate` | POST | admin |
| `/admin/users/<int:user_id>/link` | POST | admin |
| `/admin/users/<int:user_id>/reactivate` | POST | admin |
| `/admin/users/<int:user_id>/role` | POST | admin |
| `/admin/clients/<int:client_id>` | GET, POST | admin |
| `/api/files` | GET, POST | staff |
| `/api/users` | GET | admin |
| `/files/<int:file_id>` | GET | staff |
| `/files/<int:file_id>/attach` | POST | staff |
| `/files/<int:file_id>/classification` | POST | staff |
| `/files/<int:file_id>/client` | POST | staff |
| `/files/<int:file_id>/contract-date` | POST | staff |
| `/files/<int:file_id>/detach` | POST | staff |
| `/files/<int:file_id>/download` | GET | staff |
| `/files/<int:file_id>/remove` | POST | admin |
| `/files/<int:file_id>/restore` | POST | admin |
| `/files/classify` | POST | staff |
| `/files/upload` | POST | staff |
| `/healthz` | GET | public |
| `/library` | GET | staff |
| `/set-password/<token>` | GET, POST | public |
| `/sign-in` | GET, POST | public |
| `/sign-out` | POST | staff |
| `/static/<path:filename>` | GET | public |

Later stories add their routes here (classify, tag, fee review: staff; fee types, alternate
names, resolving suggestions: admin). `/admin/fee-types` and `/admin/suggestions` are
placeholder screens in 0A so the role checks exist from day one.
