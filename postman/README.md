# Virtru Data Security Platform gRPC API Postman Collection

Comprehensive Postman collection for interacting with Virtru Data Security Platform gRPC endpoints via ConnectRPC (HTTP/JSON).

## Quick Start

### 1. Import Collection

**Option A: Import via Postman UI**
1. Open Postman
2. Click "Import" button
3. Select `virtru-data-security-platform-grpc-apis.postman_collection.json`
4. Click "Import"

**Option B: Import directly from GitHub**
1. Open Postman
2. Click "Import" button
3. Select "Link" tab
4. Paste this URL:
   ```
   https://raw.githubusercontent.com/jp-ayyappan/dsp-utils/main/postman/virtru-data-security-platform-grpc-apis.postman_collection.json
   ```
5. Click "Continue" → "Import"

**Option C: Clone the repository**
```bash
git clone https://github.com/jp-ayyappan/dsp-utils.git
cd dsp-utils/postman
# Then use Option A to import the local file
```

### 2. Configure Variables

Create and select a Postman environment for each DSP instance:

| Variable | Value |
|----------|-------|
| `base_url` | Platform URL with scheme and no trailing slash, for example `https://platform.example.com` |
| `client_id` | Public OAuth client registered for Postman on this instance’s identity provider |
| `oauth_scope` | Defaults to `openid`. Add `offline_access` if your client supports refresh tokens. |

### 3. Authenticate

1. Run **Authentication → Discover platform**. Check that the test passes. It reads `/.well-known/opentdf-configuration` and saves `authorization_endpoint` and `token_endpoint` in the active environment.
2. Open the collection’s **Authorization** tab. Register the exact **Callback URL** shown there as a sign-in redirect URI on your Okta or Keycloak client. The collection uses Authorization Code with PKCE (SHA-256) and no client secret.
3. Click **Get New Access Token**, sign in through the browser, then click **Use Token**. API requests inherit this token. Use Postman’s OAuth refresh feature if your provider issued a refresh token; otherwise sign in again.

Repeat discovery and select a new token when you switch environments. If you imported an older version, remove its saved passwords and tokens; the collection no longer reads `keycloak_*` or `auth_token` variables.

**Service accounts:** For a separate client registered for `client_secret_post`, set local `service_client_id` and `service_client_secret` values, then run **Get Access Token (Client Credentials)** after discovery. To use the returned `access_token`, select Bearer Token on a copy of the collection and reference a local variable containing that token. This flow does not replace your browser session.

### 4. Make Your First Request

Try **Policy Service → Namespaces → List Namespaces** to verify everything works!

## Usage Examples

### Example 1: List Policy Namespaces

**Request:** Policy Service → Namespaces → List Namespaces

```json
{
  "state": "ACTIVE"
}
```

**Response:**
```json
{
  "namespaces": [
    {
      "id": "namespace-uuid",
      "name": "https://example.com/attr",
      "fqn": "https://example.com/attr"
    }
  ]
}
```

### Example 2: Create an Attribute

**Request:** Policy Service → Attributes → Create Attribute

```json
{
  "namespace_id": "namespace-uuid",
  "name": "Classification",
  "rule": "HIERARCHY",
  "values": ["Unclassified", "Confidential", "Secret", "TopSecret"]
}
```

### Example 3: Get Authorization Decisions

**Request:** Authorization Service → Get Decisions

```json
{
  "decision_requests": [
    {
      "actions": [{"standard": "STANDARD_ACTION_TRANSMIT"}],
      "entity_chains": [{
        "entities": [{
          "id": "e1",
          "entity_type": {"name": "ResourceAttributeEntity"},
          "attribute": "https://example.com/attr/Classification/Secret"
        }]
      }],
      "subject_sets": [{
        "subject_attributes": [{
          "attribute": "https://example.com/attr/Clearance/Secret"
        }]
      }]
    }
  ]
}
```

## Common Workflows

### Workflow 1: Policy Setup

1. **Create Namespace** → Policy Service → Namespaces → Create Namespace
2. **Create Attribute** → Policy Service → Attributes → Create Attribute
3. **Create Values** → Policy Service → Attributes → Create Attribute Value
4. **List Everything** → Verify your policy structure

### Workflow 2: Content Classification

1. **Tag Content** → Tagging PDP Service → Tag Content Items
2. **Review Tags** → Check returned data attributes
3. **Process Tags** → Generate assertions (STANAG 4774, etc.)

### Workflow 3: Authorization Testing

1. **Setup Policy** → Create attributes and values
2. **Create Subject Mappings** → Map users to attributes
3. **Test Decisions** → Authorization Service → Get Decisions

## Troubleshooting

### Socket Hang Up

**Problem:** `Error: socket hang up`

**Solutions:**
- **Most common:** Missing protocol in `base_url`
  - ❌ Wrong: `platform.acme.com:443`
  - ✅ Correct: `https://platform.acme.com:443`
- Verify you selected a valid access token for this environment in collection Authorization.
- Check if ConnectRPC HTTP endpoints are enabled on your Data Security Platform instance

### Connection Refused

**Problem:** `connect ECONNREFUSED`

**Solutions:**
- Verify gRPC server is running
- Check `base_url` matches server address
- Ensure firewall allows connections

### Authentication Failed

**Problem:** `UNAUTHENTICATED` or `PERMISSION_DENIED`

**Solutions:**
- If sign-in fails with `redirect_uri`, compare Postman’s Callback URL with the client’s registered sign-in URI.
- For `UNAUTHENTICATED`, rerun discovery and use a fresh access token for the selected platform.
- For `PERMISSION_DENIED`, check that the signed-in user has the DSP role needed for the request.

### Invalid Request

**Problem:** `INVALID_ARGUMENT` errors

**Solutions:**
- Check request body matches proto schema
- Ensure required fields are present
- Validate field types (string vs bytes)
- Use base64 encoding for binary data

### TLS/SSL Errors

**Problem:** Certificate validation errors

**Solutions:**
- For local dev: Set `base_url` to `http://localhost:8080`
- For production with self-signed certs: Disable SSL verification in Postman settings
- Check server certificate validity

## Services Included

The collection contains 150 DSP API requests plus two authentication helpers.

### 1. Authentication (2 requests)
- Discover platform
- Get Access Token (Client Credentials)

### 2. Policy Service (102 endpoints)

**Namespaces (11):** Create, List, Get, Update, Deactivate, AssignPublicKey, RemovePublicKey, AssignCertificate, RemoveCertificate, Assign/RemoveKAS (deprecated)

**Attributes (14):** Create, List, Get, Update, Deactivate, GetByFqns, AssignPublicKey (attribute/value), RemovePublicKey (attribute/value), Assign/RemoveKAS (deprecated)

**Attribute Values (8):** Create (with examples for Secret/TopSecret/Confidential), List, Get, Update, Deactivate

**Subject Mappings (8):** Match, Create (with/without new subjects), List, Get, Update, Delete, DeleteAllUnmapped

**Resource Mappings (10):** CreateGroup, ListGroups, GetGroup, UpdateGroup, DeleteGroup, Create, List, Get, Update, Delete

**Subject Condition Sets (5):** Create, List, Get, Update, Delete

**Key Access Servers (15):** Create (remote/local key), List, Get, Update, Delete, CreateKey, GetKey, ListKeys, UpdateKey, RotateKey, SetBaseKey, GetBaseKey, ListKeyMappings

**Actions (5):** Create, List, Get, Update, Delete

**Registered Resources (11):** Full CRUD for resources and values, GetByFQNs

**Key Management (5):** Provider config management (AWS KMS, Azure Key Vault, etc.)

**Obligations (14):** Create, List, Get, Update, Delete (obligations/values), Add/Remove triggers, GetByFQNs

### 3. KAS Service (3 endpoints)
- Rewrap
- PublicKey (POST)
- LegacyPublicKey

### 4. WellKnown Service (1 endpoint)
- GetWellKnownConfiguration

### 5. Authorization Service (8 endpoints)
- **v1 (4):** GetDecisions (single/multiple actions), GetDecisionsByToken, GetEntitlements
- **v2 (4):** GetDecision, GetDecisionBulk, GetDecisionMultiResource, GetEntitlements

### 6. Entity Resolution Service (4 endpoints)
- **v1 (2):** CreateEntityChainFromJwt, ResolveEntities
- **v2 (2):** CreateEntityChainsFromTokens, ResolveEntities

### 7. Shared Service v1 (3 endpoints)
- GetMyEntitlements
- TransformToICTDF
- TransformToZTDF

### 8. Config Service (8 endpoints)
- KAS, Outlook, Secure Viewer, Tagging PDP configuration (Get/Set for each)

### 9. Web Admin Config Service (2 endpoints)
- ListAllConfig
- HasConfigChanges

### 10. Certificate Service (3 endpoints)
- AssignCertificateToNamespace
- ListCertificatesByNamespace
- RemoveCertificateFromNamespace

### 11. Tagging PDP Service (4 endpoints)
- Tag Content Items
- Tag Per Content Item
- Process Tags
- TagStream (streaming RPC)

### 12. Policy Artifact Service (2 endpoints)
- Import Policy (Unbundled)
- Export Policy (Unbundled)

### 13. NanoTDF Rewrap Service (1 endpoint)
- Rewrap NanoTDF Headers

### 14. Version Service (1 endpoint)
- GetVersion (platform version info)

### 15. Health Check Service (3 endpoints)
- Check, List, Watch (service health monitoring)

### 16. License Service (1 endpoint)
- GetLicenseState (DSP license state info)

### 17. Binary TDF Rewrap Service (1 endpoint)
- Rewrap (Binary TDF compact-object key rewrap)

---

**Note:** One service is gRPC-only: `shared.v2.SharedService`. All other services listed above support HTTP/JSON via ConnectRPC.

## Proto Files

The collection is based on these proto definitions:

**OpenTDF Platform:**
```
opentdf/platform/service/
├── policy/namespaces/namespaces.proto
├── policy/attributes/attributes.proto
├── policy/subjectmapping/subject_mapping.proto
├── policy/resourcemapping/resource_mapping.proto
├── policy/kasregistry/key_access_server_registry.proto
├── kas/kas.proto
├── authorization/authorization.proto
└── wellknownconfiguration/wellknown_configuration.proto
```

**Data Security Platform Services:**
```
data-security-platform/sdk/
├── tagging/pdp/v2/tagging.proto
├── policyimportexport/v1/policy_import_export.proto
└── kas/nanotdf/v1/nanotdf_rewrap.proto
```

## Additional Resources

### Related Tools

This repository includes other utilities for Data Security Platform infrastructure management:

- **[Keycloak Admin Tool](../keycloak/)** - CLI for managing Keycloak clients, users, and attributes
- **[gRPC UI Scripts](../grpcui/)** - Interactive gRPC UI for service exploration

### Documentation

- **gRPC Documentation:** https://grpc.io/docs/
- **Postman gRPC Support:** https://learning.postman.com/docs/sending-requests/grpc/grpc-request-interface/
- **Proto3 Language Guide:** https://protobuf.dev/programming-guides/proto3/
- **OpenTDF Platform:** https://github.com/opentdf/platform

## Contributing

To add new endpoints or update existing ones:

1. Identify the proto file and service definition
2. Add request to appropriate folder in collection
3. Include example request body with inline comments
4. Document expected response format
5. Update this README with usage examples

## Version History

- **v1.1** (2026-02-10) - Fixed ConnectRPC URLs and documentation
  - Corrected all service paths to use ConnectRPC format
  - Added complete variable documentation
  - Clarified authentication flow
  - Improved troubleshooting guide

- **v1.0** (2026-02-09) - Initial collection
  - OpenTDF Platform services (Policy, KAS, Authorization, WellKnown)
  - Data Security Platform services (Tagging PDP, Policy Artifact, NanoTDF Rewrap)
  - Keycloak OAuth with auto-refresh

## Legal & Trademarks

All trademarks and registered trademarks are the property of their respective owners. No affiliation, sponsorship, or endorsement is implied, and no permissions have been sought for trademark use. Scripts and documents in this repository are provided “as is,” without warranties or guarantees of any kind. Upstream services may change; while reasonable efforts may be made to keep interfaces up to date, compatibility is not guaranteed.
