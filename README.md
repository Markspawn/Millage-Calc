# Summertown Garage Tools

A modern, self-contained replacement for the Summertown Metals garage-door installer calculator. It preserves the verified pricing workflow while moving rate logic to the server and exposing all business-maintained values through an administrator screen.

## Included

- Responsive garage-door trip and installer-pricing calculator
- Server-validated totals using `Decimal` currency math
- One-way mileage tiers for standard and drum-door pricing
- Per-door red iron sectional and drum rates
- Adjustable installer minimum square footage
- Adjustable openers and flat-rate add-ons
- Replacement tasks, dry-run fees, and special-service trip fees
- Administrator-managed locations and dropdown options
- Standard-user and administrator accounts
- Google Routes API mileage with an admin-defined large-truck profile and manual-mileage fallback
- Print-ready installer sheet; customer jobs are not stored
- SQLite database on a persistent Docker volume
- Health check, non-root container, CSRF protection, and password hashing

## Calculation rules carried over

For installation: `quantity × width × height × applicable installer rate + openers + flat-rate add-ons + selected service work`.

For replacement/repair work, the base installation amount is omitted. A full panel set pays 75% of the applicable installation amount, insulation pays by door area, and other selected tasks pay their flat rate times task quantity. A dry run or service trip can be entered without a door line. The calculator rejects separate header or furring charges with high lift/pitch track, where those tasks are already included.

Red iron is selected per door independently of the named installer. The legacy “Red Iron install” installer record remains in the database for compatibility but is hidden from the calculator. Its historical rate values are separate from the new editable red iron schedule under **Admin → Special pricing**.

Mileage is one-way. A zero-mile trip is placed in the 0–100 tier instead of producing a zero-dollar invoice. Minimum square footage is applied to the job after all door areas are totaled.

GDIM pays only for one-way miles above the allowance, once per installation job. Defaults are 205 miles and $5.50 per excess mile. Existing Admin → Mileage rules remain in effect. At 208.4 miles the mileage payment is $18.70. Replacement-only and trip-only jobs omit the installation mileage and minimum-square-foot charges.

The new pricing rules are seeded into a separate table on startup; existing rates and administrator edits are retained. Back up the SQLite volume before deployment.

## Quick local start

1. Copy `.env.example` to `.env`.
2. Replace `SECRET_KEY` and `ADMIN_PASSWORD` with strong values.
3. Optionally add a Google Routes API key.
4. Run:

   ```bash
   docker compose up -d --build
   ```

5. Open `http://SERVER-IP:8090`.

The first startup creates the database, loads the verified current rates and choices, and creates the administrator specified by `ADMIN_USERNAME` and `ADMIN_PASSWORD`.

## Deploy through Portainer

### Option A: Portainer Git stack (recommended)

This repository includes `docker-compose.yml`, ready for Portainer to build directly from GitHub:

1. In Portainer, open **Stacks**, select **Add stack**, then choose **Repository**.
2. Enter `https://github.com/Markspawn/Millage-Calc` as the repository URL.
3. Because the repository is private, enable repository authentication and provide a GitHub personal access token with read access to the repository.
4. Set **Compose path** to `docker-compose.yml`.
5. Add the environment variables listed below and deploy the stack.

Environment variables:

- `SECRET_KEY`: a long random value
- `ADMIN_USERNAME`: initial administrator username
- `ADMIN_PASSWORD`: initial administrator password of at least 12 characters
- `GOOGLE_MAPS_API_KEY`: optional; leave blank to use manual mileage
- `GARAGE_TOOLS_PORT`: optional host port; defaults to `8090`

Portainer will build the image from the repository and retain the SQLite database in the `garage_tools_data` volume.

### Option B: Docker Hub image

Build and push from a machine with Docker:

```bash
docker login
docker build -t YOUR_DOCKERHUB_USER/summertown-garage-tools:1.0.0 .
docker push YOUR_DOCKERHUB_USER/summertown-garage-tools:1.0.0
```

In Portainer, create a Web editor stack from `portainer-stack.yml`. Add:

- `GARAGE_TOOLS_IMAGE=YOUR_DOCKERHUB_USER/summertown-garage-tools:1.0.0`
- `GARAGE_TOOLS_PORT=8090`
- `SECRET_KEY=<long random value>`
- `ADMIN_USERNAME=admin`
- `ADMIN_PASSWORD=<strong password>`
- `GOOGLE_MAPS_API_KEY=<optional key>`

Deploy the stack and browse to `http://PORTAINER-SERVER:8090`.

## Google mileage setup

Create a Google Maps Platform key with the **Routes API** enabled. Restrict the key to that API and, where practical, to the Docker server's public egress IP. The key stays on the server and is never sent to a user's browser.

Without a key, users can enter the verified one-way mileage manually and all pricing continues to work.

After deployment, open **Admin → Mileage rules**, enter the maximum loaded height, width, total truck-and-trailer length, and loaded weight for the normal delivery fleet, then enable **Use large-truck restrictions**. Automatic mileage requests will send that vehicle profile to Google so routes account for known dimensional, weight, and trucking restrictions. Always treat the result as a planning aid: drivers remain responsible for signs, temporary closures, permits, and dispatch instructions.

## Backups and updates

The complete persistent state is stored in the Docker volume at `/data/garage_tools.db`. Back up that file or the `garage_tools_data` volume before upgrades.

Rebuilding or replacing the container does not erase the named volume. Existing admin changes remain intact; seed data is only inserted when the corresponding tables are empty.

## Security notes

- Publish through an HTTPS reverse proxy if users connect across networks.
- Do not expose port 8090 directly to the public internet.
- Change or remove the temporary legacy-site credentials separately.
- The initial admin password is used only when creating a missing admin account; changing the environment variable later does not reset an existing password.

## Tests

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

## Custom installer payments

Set CUSTOM_WORK_USERNAME in the Portainer stack environment to the exact login of the designated user and redeploy. A standard account is sufficient. This setting grants no admin access. Leave it blank to disable custom payments. Other administrators cannot enter payments. Use a unique individual account.

Enter one description and agreed payment per job. For a standalone reimbursement, fill both fields and remove the last door. The description prints on both copies, so keep dollar amounts out of it. The amount appears only on the internal copy. Existing trip and mileage rules remain in effect.
