# Keycloak Admin Tools

Two complementary tools:

- **`keycloak_admin.py`** — manage a single realm: list/update clients, users,
  redirect URIs, audiences, passwords, user attributes. Kubectl-style verbs.
- **`compare_realms.py`** — recursively snapshot and diff two realms through
  the admin REST API. Use it to verify a migrated / re-provisioned realm
  matches the original, or to spot drift between environments.

Follows OpenCLI/kubectl command patterns for intuitive hierarchical commands.

## Setup

1. Create a virtual environment:
```bash
python3 -m venv venv
source venv/bin/activate
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Create a `.env` file with your Keycloak credentials:
```bash
KEYCLOAK_URL=https://keycloak.acme.com
KEYCLOAK_REALM=acme-realm
KEYCLOAK_USERNAME=your-username
KEYCLOAK_PASSWORD=your-password
```

**Note:** The `.env` file is gitignored for security.

## Command Structure

The CLI follows kubectl-style hierarchical commands:
```
keycloak_admin.py <verb> <resource> [options]
```

**Verbs:** `list`, `show`, `find`, `update`, `sync`
**Resources:** `clients`, `users`, `redirect-uris`, `audience`, `passwords`, `user-attributes`

## Commands

### List Resources

```bash
# List all clients
python keycloak_admin.py list clients

# List all users
python keycloak_admin.py list users

# List users with filter
python keycloak_admin.py list users --filter "test"

# List all clients with their redirect URIs
python keycloak_admin.py list redirect-uris

# List clients with redirect URIs containing a pattern
python keycloak_admin.py list redirect-uris --filter "localhost"
```

### Show Details

```bash
# Show client details
python keycloak_admin.py show client <client-id>
```

### Find Resources

```bash
# Find clients with audience mappers
python keycloak_admin.py find clients

# Find clients with specific audience
python keycloak_admin.py find clients --audience "https://platform.acme.com"

# Find and replace redirect URIs (dry run)
python keycloak_admin.py find redirect-uris \
  --pattern "http://localhost:8080" \
  --new-uri "https://production.example.com" \
  --dry-run

# Execute the replacement
python keycloak_admin.py find redirect-uris \
  --pattern "http://localhost:8080" \
  --new-uri "https://production.example.com"
```

### Update Resources

**Update Client Audience:**
```bash
# Update audience for specific clients (comma-separated)
python keycloak_admin.py update audience \
  --client-ids client1,client2,client3 \
  --audience "https://platform.acme.com"
```

**Update Redirect URIs:**
```bash
# Replace redirect URIs (default mode)
python keycloak_admin.py update redirect-uris \
  --client-ids "admin-client,viewer-client" \
  --uris "https://new.example.com/*,https://new.example.com:8080/*" \
  --mode replace

# Add redirect URIs (append to existing)
python keycloak_admin.py update redirect-uris \
  --client-ids "client1,client2" \
  --uris "https://additional.example.com/*" \
  --mode add

# Remove specific redirect URIs
python keycloak_admin.py update redirect-uris \
  --client-ids "client1,client2" \
  --uris "https://old.example.com/*" \
  --mode remove
```

**Update User Passwords:**
```bash
# Reset passwords (temporary by default)
python keycloak_admin.py update passwords \
  --usernames user1,user2,user3 \
  --password "NewPassword123!"

# Set permanent passwords
python keycloak_admin.py update passwords \
  --usernames user1,user2 \
  --password "NewPassword123!" \
  --permanent
```

### Sync Resources

**Sync User Attributes from Usernames:**

Parse usernames and automatically set attributes based on naming patterns.

**Pattern:** `{classification}-{nationality}-{needToKnow}`

**Examples:**
- `secret-usa-aaa` → Classification: Secret, Nationality: USA, Need To Know: AAA
- `top-secret-gbr-bbb` → Classification: Top Secret, Nationality: GBR, Need To Know: BBB
- `classified-fra-int` → Classification: Classified, Nationality: FRA, Need To Know: INT

```bash
# Dry run - see what would be done
python keycloak_admin.py sync user-attributes --dry-run

# Execute - creates user profile attributes and sets user attributes
python keycloak_admin.py sync user-attributes
```

**What this does:**
1. Creates user profile attributes (`classification`, `nationality`, `needToKnow`) in Realm Settings if they don't exist
2. Scans all users in the realm
3. Parses usernames matching the pattern
4. Sets the appropriate attributes for each matching user
5. Attributes then appear in the User Details tab (not just the Attributes tab)

### Interactive Mode

```bash
# Interactive mode - find and fix client issues
python keycloak_admin.py interactive
```

## Common Workflows

### Migrate from Localhost to Production

1. **Find what needs updating:**
   ```bash
   python keycloak_admin.py list redirect-uris --filter "localhost"
   ```

2. **Test the replacement:**
   ```bash
   python keycloak_admin.py find redirect-uris \
     --pattern "localhost:8080" \
     --new-uri "https://production.virtru.com" \
     --dry-run
   ```

3. **Execute:**
   ```bash
   python keycloak_admin.py find redirect-uris \
     --pattern "localhost:8080" \
     --new-uri "https://production.virtru.com"
   ```

### Fix Client Audience Configuration

1. **Find misconfigured clients:**
   ```bash
   python keycloak_admin.py find clients
   ```

2. **Update specific clients:**
   ```bash
   python keycloak_admin.py update audience \
     --client-ids "client1,client2" \
     --audience "https://correct.audience.com"
   ```

### Bulk User Setup

1. **Sync attributes from usernames:**
   ```bash
   python keycloak_admin.py sync user-attributes --dry-run
   python keycloak_admin.py sync user-attributes
   ```

2. **Reset passwords:**
   ```bash
   python keycloak_admin.py update passwords \
     --usernames "user1,user2,user3" \
     --password "TempPass123!"
   ```

## Features

- ✓ Client audience management (fix incorrect audience configurations)
- ✓ Redirect URI management (list, update, find and replace)
- ✓ Batch user password resets (temporary or permanent)
- ✓ User attribute sync from username patterns
- ✓ User profile attribute creation (appear in User Details tab)
- ✓ Interactive mode for discovering issues
- ✓ Dry-run mode for safe testing
- ✓ Comprehensive error handling and reporting
- ✓ kubectl-style hierarchical commands

## Keycloak Instance

- **URL:** https://keycloak.acme.com/admin/acme-realm/console/
- **Realm:** acme-realm
- **Access Level:** realm-admin

## compare_realms.py

Recursively walks two realms through the admin REST API, normalizes UUIDs and
server-generated timestamps, and prints a structured diff. Exits 0 on equality,
1 on differences.

### What it fetches per realm

Clients (including `realm-management` with its `authorizationSettings`),
their protocol mappers, default / optional client scopes, scope mappings,
service-account realm and client role bindings, authorization services;
realm roles with composite roles; groups (with attributes and sub-groups);
client scopes with protocol mappers; user federation providers with LDAP
sub-mappers; authentication flows; identity providers; realm-default
client scopes.

### Credential references

`--admin-user` and `--admin-password` accept any of:

- `env:VAR_NAME` — resolved from environment variable
- `op://vault/item/field` — resolved via 1Password CLI (`op` must be logged in)
- a literal string (fine for usernames, discouraged for passwords)

### Examples

Two realms on the same server, shared admin creds pulled from 1Password:

```bash
source venv/bin/activate
python compare_realms.py \
  --left  https://keycloak.example.com/realms/dsp \
  --right https://keycloak.example.com/realms/dsp-v2 \
  --admin-user     op://Private/KC-Admin/username \
  --admin-password op://Private/KC-Admin/password \
  --op-account acme.1password.com \
  --insecure            # if the server uses an internal CA
```

Different servers, separate credentials per side:

```bash
python compare_realms.py \
  --left             https://kc-stg.example.com/realms/dsp \
  --left-admin-user  admin \
  --left-admin-password  env:KC_STG_PWD \
  --right            https://kc-prd.example.com/realms/dsp \
  --right-admin-user admin \
  --right-admin-password env:KC_PRD_PWD
```

Dump a single normalized snapshot to stdout (useful for git-tracked golden
files) — omit `--right`:

```bash
python compare_realms.py \
  --left https://keycloak.example.com/realms/dsp \
  --admin-user admin --admin-password env:KC_PWD \
  --output-dir ./snapshots
```

### How differences are reported

`deepdiff`'s tree view, rendered per change type. Example output:

```
✗ 4 difference(s) between dsp@kc.example.com and dsp-v2@kc.example.com

--- dictionary_item_added (2) ---
  + clients[0].attributes.standard.token.exchange.enabled: "true"
  + clients[3].protocolMappers[4]: {"name":"dsp-sdk-exchange-audience", ...}

--- values_changed (1) ---
  clients[5].protocolMappers[0].config.included.client.audience
      LEFT : https://platform-product.dsp-dev-green.virtru.com
      RIGHT: (moved to included.custom.audience)

--- dictionary_item_removed (1) ---
  - clients[12]: {"clientId":"dsp-windows-filewatcher", ...}
```

Paths use the order lists are fetched in (clients sorted by `clientId`,
mappers by name, etc.) so the index stays stable between runs.

## Legal & Trademarks

All trademarks and registered trademarks are the property of their respective owners. No affiliation, sponsorship, or endorsement is implied, and no permissions have been sought for trademark use. Scripts and documents in this repository are provided “as is,” without warranties or guarantees of any kind. Upstream services may change; while reasonable efforts may be made to keep interfaces up to date, compatibility is not guaranteed.
