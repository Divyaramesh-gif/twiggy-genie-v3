# Security

| Risk | Control | Test |
|---|---|---|
| Stolen passwords | Argon2id hashes; same reply for wrong password and unknown email | `test_accounts` |
| Forged or expired tokens | HS256 JWT with required expiry and audience; user must still exist | `test_mcp_needs_a_token`, `test_expired_or_deleted_user_token` |
| Reading another user's data | Identity comes only from the token; no endpoint accepts a user id; every query filters by it | `test_users_are_isolated`, `test_chats_are_private` |
| Ordering without approval | Single-use, expiring confirmation tied to user, cart version, items and total | `test_confirmation_*`, `test_ten_simultaneous_placements_make_one_order` |
| Allergen or diet breach | Checked at search, menu, add, preview and placement | `test_every_dish_in_a_city_is_enforced`, `test_profile_change_after_adding_is_caught` |
| Instructions in restaurant data | Descriptions never leave the database | `test_no_injected_text_ever_leaves_the_server` |
| Model acting on its own | No `place_order` for the model; cancel only if the user's message says so | `test_model_cannot_place_or_cancel_on_its_own` |
| Misuse of a group link | Unguessable, expires in 3 hours, adds dishes only, 40-portion cap, rate limited; hides the host's address, budget and allergies; voids any reviewed bill | `tests/test_bonus.py` |
| Script injection in the web app | Model and menu text is rendered as text, never HTML | by design (React) |
| Secrets | Environment variables only; production won't start without `JWT_SECRET` | - |

## Known limits

- `POST /api/eval/token` is public because the brief requires it. It only creates new, empty users and is rate limited.
- Tokens last 7 days and can't be revoked one by one. Changing `JWT_SECRET` ends all of them.
- The web app keeps its token in `localStorage`, which a script injection could read.
- Rate limits use the forwarded client address, which can be spoofed on some hosts. They slow abuse; they don't stop a determined attacker.
- A friend with a group link can tell which dishes are missing from the menu, so they could guess some of the host's food rules.
- Email addresses are not verified, and there is no password reset.
