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
| `/admin/fee-types` | POST | admin |
| `/admin/fee-types/<int:type_id>/rename` | POST | admin |
| `/admin/fee-types/<int:type_id>/move` | POST | admin |
| `/admin/fee-types/<int:type_id>/retire` | POST | admin |
| `/admin/fee-types/<int:type_id>/unretire` | POST | admin |
| `/admin/fee-types/<int:type_id>/aliases` | POST | admin |
| `/admin/fee-types/<int:type_id>/aliases/<int:alias_id>/remove` | POST | admin |
| `/admin/fee-groups` | POST | admin |
| `/admin/fee-groups/<int:group_id>/rename` | POST | admin |
| `/admin/fee-groups/<int:group_id>/retire` | POST | admin |
| `/admin/unit-bases` | POST | admin |
| `/admin/unit-bases/<int:basis_id>/rename` | POST | admin |
| `/admin/unit-bases/<int:basis_id>/retire` | POST | admin |
| `/admin/settings` | GET, POST | admin |
| `/fee-types` | GET | staff |
| `/unit-bases` | GET | staff |
| `/fees` | GET, POST | staff |
| `/fees/<int:fee_id>` | GET, POST | staff |
| `/fees/<int:fee_id>/state` | POST | staff |
| `/files/<int:file_id>/fees` | GET | staff |
| `/files/<int:file_id>/duplicate/not` | POST | staff |
| `/files/<int:file_id>/duplicate/exclude` | POST | staff |
| `/files/<int:file_id>/duplicate/undo` | POST | staff |
| `/files/<int:file_id>/suggestion/classification` | POST | staff |
| `/files/<int:file_id>/suggestion/date` | POST | staff |
| `/files/<int:file_id>/suggestion/date/ignore` | POST | staff |
| `/admin/fees/rematch` | POST | admin |
| `/files/<int:file_id>/text` | GET | staff |
| `/files/<int:file_id>/pages/<int:page_number>` | GET | staff |
| `/files/<int:file_id>/sheets/<sheet_name>` | GET | staff |
| `/files/<int:file_id>/retry` | POST | staff |
| `/library/read-existing` | POST | admin |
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

`/fee-types` and `/unit-bases` are readable by both roles. Editing fee types, groups,
unit bases, and alternate names is Admin only. `/admin/suggestions` stays a placeholder.
