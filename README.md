# Smart Campus Lost & Found

Final integrated capstone source folder (Phases 1–12). Includes all 11 styled templates, the matching and notification modules, and the Phase 12 bug fixes. The original uploaded report images are retained so that existing database image paths can still work.

## Run on your existing laptop (Windows / VS Code)

1. Extract this ZIP into a new folder. Keep your previous project as a backup.
2. Open the extracted `smart_lost_found_final` folder in VS Code. Copy your existing private `.env` into the new folder. If you don't have it, copy `.env.example` to `.env` and enter your own Gmail sender address and app password.
3. If your `.env` does not already contain a secret key, run `python -c "import secrets; print(secrets.token_hex(32))"` and add `FLASK_SECRET_KEY=YOUR_GENERATED_VALUE` to `.env`. Keep a previously configured key if you want existing verification tokens and sessions to remain valid. Do not share `.env`.
4. Start MySQL in XAMPP (and Apache if you use phpMyAdmin). The application expects database `smart_lost_found`, localhost, root, and an empty database password; adjust `database.py` if your settings differ.
5. From the project root, install missing packages with `python -m pip install -r requirements.txt`. Use the working Python environment from your previous project if possible. The CLIP model requires a compatible Torch/Transformers installation and may download model weights from Hugging Face on first startup.
6. Run `python app.py` and open http://127.0.0.1:5000.

## Database on a different laptop

For your existing accounts, reports, rewards and other data, export `smart_lost_found` from your original phpMyAdmin installation and import the export on the new laptop. Your project ZIP did not include a database export. Do not replace or delete your working database.

If you need a completely empty database, use the included `database_schema.sql` in phpMyAdmin. It is a reconstructed starter schema, not a copy of your actual database. It does not migrate existing tables or include accounts. After registering and verifying a new account, you can promote your intended Student Affairs account through phpMyAdmin using `UPDATE users SET role = 'ADMIN' WHERE email = 'YOUR_ADMIN_EMAIL';` with the actual address, then log out and log back in.

## Testing and limitations

Check registration, verification, lost/found reporting, future-date rejection, filters, matching, match emails (>60), handover, collection, return and reward points. Verify both successful and rejected collection workflows. Email verification links generated on localhost are intended for use on the same machine. The app is a local capstone prototype, not a hardened public deployment. Live MySQL, SMTP and CLIP inference have not been verified in this packaging environment. Dependency versions are not an export of your installed environment.

Private `.env` credentials and generated Python caches were excluded. The email test script prompts for a recipient instead of containing a personal email address. The duplicate CSS folder under templates was removed. A Phase 12 regression in the INSERT date column was corrected to `item_date` while keeping the validated `selected_date` Python value.
