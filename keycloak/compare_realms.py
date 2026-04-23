#!/usr/bin/env python3
"""Recursively compare two Keycloak realms.

Fetches the full configuration of each realm through the admin REST API,
normalizes server-generated fields (UUIDs, timestamps, session state), and
diffs the two structures. Useful for:

  - Verifying a migrated or re-provisioned realm matches the original
  - Catching drift between a staging realm (e.g. dsp-v2) and prod (dsp)
  - Comparing the same realm across two clusters

Exit code is 0 when the realms are identical, 1 when they differ, 2 on error.

Example — two realms on the same Keycloak server, shared admin creds:

  python compare_realms.py \\
    --left https://keycloak.example.com/realms/dsp \\
    --right https://keycloak.example.com/realms/dsp-v2 \\
    --admin-user admin \\
    --admin-password op://Private/Prod-keycloak/password

Example — dump a single realm to JSON instead of comparing:

  python compare_realms.py \\
    --left https://keycloak.example.com/realms/dsp \\
    --admin-password env:KC_PWD \\
    --output-dir /tmp/dsp-snapshot

Password references accept any of:

  - env:VAR_NAME           resolve from environment variable
  - op://vault/item/field  resolve via 1Password CLI (`op` must be logged in)
  - <literal string>       plain value (discouraged for real secrets)
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import requests

try:
    from deepdiff import DeepDiff
except ImportError:
    sys.exit(
        "deepdiff is required: pip install deepdiff\n"
        "(or: pip install -r requirements.txt)"
    )


# Realm endpoints we pull to build a "full" picture. Users are excluded by
# default — the user list is usually runtime state, not config.
BUILTIN_CLIENTS = {
    "account",
    "account-console",
    "admin-cli",
    "broker",
    "security-admin-console",
}

# Keys Keycloak generates server-side that would otherwise swamp the diff with
# noise. Stripped recursively from every dict during normalization.
EPHEMERAL_KEYS = {
    "id",
    "_id",
    "containerId",
    "parentId",
    "createdTimestamp",
    "notBefore",
    "lastSync",
    "clientUniqueId",
    "owner",  # authz resource owner — opaque UUID ref
}

# Attribute keys inside authz `config` values that hold JSON-encoded UUID
# arrays. We decode those, rewrite UUIDs -> names, and re-encode for comparison.
AUTHZ_UUID_ARRAY_KEYS = {"resources", "scopes", "applyPolicies", "clients", "users", "roles"}


@dataclass
class RealmTarget:
    """A single Keycloak realm to snapshot."""

    url: str          # base server URL, e.g. https://keycloak.example.com
    realm: str        # realm name, e.g. dsp
    admin_user: str
    admin_password: str
    admin_realm: str = "master"
    verify_tls: bool = True


# --------------------------------------------------------------------------- #
# Credential resolution
# --------------------------------------------------------------------------- #


def resolve_password(value: Optional[str], op_account: Optional[str] = None) -> Optional[str]:
    """Resolve a password reference to a literal string.

    Supports:
      - None                  returns None (caller handles)
      - env:VAR_NAME          reads from environment
      - op://vault/item/field reads via 1Password CLI
      - <literal>             returns as-is
    """
    if value is None:
        return None
    if value.startswith("env:"):
        name = value[4:]
        v = os.environ.get(name)
        if not v:
            sys.exit(f"error: env var {name!r} is not set")
        return v
    if value.startswith("op://"):
        cmd = ["op", "read"]
        if op_account:
            cmd.extend(["--account", op_account])
        cmd.append(value)
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, check=True)
        except FileNotFoundError:
            sys.exit("error: `op` CLI not found; install 1Password CLI")
        except subprocess.CalledProcessError as e:
            sys.exit(f"error: `op read {value}` failed: {e.stderr.strip()}")
        return out.stdout.strip()
    return value


# --------------------------------------------------------------------------- #
# Keycloak admin client
# --------------------------------------------------------------------------- #


class KeycloakAdmin:
    """Thin wrapper around the Keycloak admin REST API."""

    def __init__(self, target: RealmTarget):
        self.target = target
        self.session = requests.Session()
        self.session.verify = target.verify_tls
        self._login()

    def _login(self) -> None:
        resp = self.session.post(
            f"{self.target.url}/realms/{self.target.admin_realm}/protocol/openid-connect/token",
            data={
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": self.target.admin_user,
                "password": self.target.admin_password,
            },
            timeout=30,
        )
        if resp.status_code != 200:
            sys.exit(
                f"error: admin login failed for {self.target.url} realm={self.target.admin_realm}: "
                f"HTTP {resp.status_code} {resp.text[:200]}"
            )
        self.session.headers["Authorization"] = f"Bearer {resp.json()['access_token']}"

    def get(self, path: str, **params: Any) -> Any:
        """GET /admin/<path>. Returns parsed JSON, or None on 404."""
        url = f"{self.target.url}/admin{path}"
        resp = self.session.get(url, params=params, timeout=60)
        if resp.status_code == 404:
            return None
        if not resp.ok:
            sys.exit(f"error: GET {url} -> HTTP {resp.status_code}: {resp.text[:200]}")
        if not resp.content:
            return None
        return resp.json()


# --------------------------------------------------------------------------- #
# Snapshot fetch
# --------------------------------------------------------------------------- #


def fetch_full_realm(kc: KeycloakAdmin, include_builtins: bool = False) -> dict:
    """Fetch everything that defines the shape of a realm.

    Returns a dict with top-level keys: realm, clients, realmRoles, groups,
    clientScopes, userFederation, authenticationFlows, identityProviders,
    defaultDefaultClientScopes, defaultOptionalClientScopes.
    """
    realm = kc.target.realm
    base = f"/realms/{realm}"

    snapshot: dict = {}
    snapshot["realm"] = kc.get(base) or {}
    snapshot["clients"] = _fetch_clients(kc, base, include_builtins)
    snapshot["realmRoles"] = _fetch_realm_roles(kc, base)
    snapshot["groups"] = _fetch_groups(kc, base)
    snapshot["clientScopes"] = _fetch_client_scopes(kc, base)
    snapshot["userFederation"] = _fetch_user_federation(kc, base)
    snapshot["authenticationFlows"] = kc.get(f"{base}/authentication/flows") or []
    snapshot["identityProviders"] = kc.get(f"{base}/identity-provider/instances") or []
    snapshot["defaultDefaultClientScopes"] = [
        s["name"] for s in (kc.get(f"{base}/default-default-client-scopes") or [])
    ]
    snapshot["defaultOptionalClientScopes"] = [
        s["name"] for s in (kc.get(f"{base}/default-optional-client-scopes") or [])
    ]
    return snapshot


def _fetch_clients(kc: KeycloakAdmin, base: str, include_builtins: bool) -> list[dict]:
    clients = kc.get(f"{base}/clients") or []
    out: list[dict] = []
    for c in sorted(clients, key=lambda c: c["clientId"]):
        # realm-management always comes back even if builtins are excluded,
        # because its authorizationSettings carry fine-grained admin perms.
        if not include_builtins and c["clientId"] in BUILTIN_CLIENTS:
            if c["clientId"] != "realm-management":
                continue
        cid = c["id"]
        data = dict(c)
        data["protocolMappers"] = sorted(
            kc.get(f"{base}/clients/{cid}/protocol-mappers/models") or [],
            key=lambda m: (m.get("name", ""), m.get("protocolMapper", "")),
        )
        data["defaultClientScopes"] = sorted(
            s["name"] for s in (kc.get(f"{base}/clients/{cid}/default-client-scopes") or [])
        )
        data["optionalClientScopes"] = sorted(
            s["name"] for s in (kc.get(f"{base}/clients/{cid}/optional-client-scopes") or [])
        )
        data["scopeMappingsRealm"] = sorted(
            (r["name"] for r in (kc.get(f"{base}/clients/{cid}/scope-mappings/realm") or [])),
        )
        data["scopeMappingsClients"] = _fetch_client_scope_mappings(kc, base, cid, clients)
        if c.get("serviceAccountsEnabled"):
            sa_user = kc.get(f"{base}/clients/{cid}/service-account-user")
            if sa_user:
                sa_id = sa_user["id"]
                data["serviceAccountRealmRoles"] = sorted(
                    r["name"] for r in (kc.get(f"{base}/users/{sa_id}/role-mappings/realm") or [])
                    if not r["name"].startswith("default-roles-")
                )
                data["serviceAccountClientRoles"] = _fetch_sa_client_roles(
                    kc, base, sa_id, clients
                )
        # Authorization services (either on realm-management or any client
        # that has authorizationServicesEnabled=true).
        if c.get("authorizationServicesEnabled") or c["clientId"] == "realm-management":
            authz = kc.get(f"{base}/clients/{cid}/authz/resource-server")
            if authz:
                data["authorizationSettings"] = authz
        out.append(data)
    return out


def _fetch_client_scope_mappings(
    kc: KeycloakAdmin, base: str, cid: str, clients: list[dict]
) -> dict:
    """Per-target-client role mappings applied as this client's scope mappings."""
    out: dict[str, list[str]] = {}
    for other in clients:
        rolemap = kc.get(f"{base}/clients/{cid}/scope-mappings/clients/{other['id']}")
        if rolemap:
            names = sorted(r["name"] for r in rolemap)
            if names:
                out[other["clientId"]] = names
    return out


def _fetch_sa_client_roles(
    kc: KeycloakAdmin, base: str, sa_id: str, clients: list[dict]
) -> dict:
    """Service-account's client-role mappings, keyed by clientId, not UUID."""
    out: dict[str, list[str]] = {}
    for other in clients:
        mapping = kc.get(f"{base}/users/{sa_id}/role-mappings/clients/{other['id']}")
        if mapping:
            names = sorted(
                r["name"] for r in mapping if not r["name"].startswith("default-roles-")
            )
            if names:
                out[other["clientId"]] = names
    return out


def _fetch_realm_roles(kc: KeycloakAdmin, base: str) -> list[dict]:
    roles = kc.get(f"{base}/roles") or []
    for r in roles:
        if r.get("composite"):
            r["compositeRoles"] = sorted(
                (
                    c["name"]
                    for c in (kc.get(f"{base}/roles/{r['name']}/composites") or [])
                ),
            )
    return sorted(roles, key=lambda r: r["name"])


def _fetch_groups(kc: KeycloakAdmin, base: str) -> list[dict]:
    # Keycloak's /groups returns shallow; /groups/{id} returns the full
    # representation including subGroups and attributes.
    top = kc.get(f"{base}/groups") or []
    out: list[dict] = []
    for g in sorted(top, key=lambda g: g["name"]):
        full = kc.get(f"{base}/groups/{g['id']}")
        if full:
            out.append(full)
    return out


def _fetch_client_scopes(kc: KeycloakAdmin, base: str) -> list[dict]:
    scopes = kc.get(f"{base}/client-scopes") or []
    for cs in scopes:
        cs["protocolMappers"] = sorted(
            kc.get(f"{base}/client-scopes/{cs['id']}/protocol-mappers/models") or [],
            key=lambda m: (m.get("name", ""), m.get("protocolMapper", "")),
        )
    return sorted(scopes, key=lambda c: c["name"])


def _fetch_user_federation(kc: KeycloakAdmin, base: str) -> list[dict]:
    comps = kc.get(
        f"{base}/components", type="org.keycloak.storage.UserStorageProvider"
    ) or []
    out: list[dict] = []
    for comp in sorted(comps, key=lambda c: c["name"]):
        sub = kc.get(
            f"{base}/components",
            parent=comp["id"],
            type="org.keycloak.storage.ldap.mappers.LDAPStorageMapper",
        ) or []
        comp["subComponents"] = sorted(sub, key=lambda s: s["name"])
        out.append(comp)
    return out


# --------------------------------------------------------------------------- #
# Normalization (strip UUIDs and server-generated noise)
# --------------------------------------------------------------------------- #


def _build_uuid_map(snapshot: dict) -> dict[str, str]:
    """Map every realm-scoped UUID to a stable human name, so cross-references
    (e.g. authz config referencing a client by UUID) compare across realms."""
    m: dict[str, str] = {}
    for c in snapshot.get("clients", []):
        if "id" in c:
            m[c["id"]] = f"client:{c['clientId']}"
    for g in snapshot.get("groups", []):
        if "id" in g:
            m[g["id"]] = f"group:{g['path']}"
    for r in snapshot.get("realmRoles", []):
        if "id" in r:
            m[r["id"]] = f"realmRole:{r['name']}"
    for cs in snapshot.get("clientScopes", []):
        if "id" in cs:
            m[cs["id"]] = f"clientScope:{cs['name']}"
    for uf in snapshot.get("userFederation", []):
        if "id" in uf:
            m[uf["id"]] = f"userFederation:{uf['name']}"
    return m


def _rewrite_uuid_list_config(cfg_value: str, uuid_map: dict[str, str]) -> str:
    """Authz config values like config.applyPolicies store JSON-encoded lists of
    UUIDs as strings. Decode, rewrite UUIDs to names, re-encode."""
    try:
        decoded = json.loads(cfg_value)
    except (json.JSONDecodeError, TypeError):
        return cfg_value
    if isinstance(decoded, list):
        rewritten = [uuid_map.get(x, x) if isinstance(x, str) else x for x in decoded]
        return json.dumps(sorted(rewritten) if all(isinstance(x, str) for x in rewritten) else rewritten)
    return cfg_value


def normalize(node: Any, uuid_map: dict[str, str], *, in_authz_config: bool = False) -> Any:
    """Recursively strip ephemeral keys and rewrite UUID references."""
    if isinstance(node, dict):
        out: dict = {}
        for k, v in node.items():
            if k in EPHEMERAL_KEYS:
                continue
            next_in_authz = in_authz_config or k == "config"
            # Authz policy/permission `config` values are JSON strings holding
            # UUID arrays; rewrite them inline.
            if in_authz_config and k in AUTHZ_UUID_ARRAY_KEYS and isinstance(v, str):
                out[k] = _rewrite_uuid_list_config(v, uuid_map)
            else:
                out[k] = normalize(v, uuid_map, in_authz_config=next_in_authz)
        return out
    if isinstance(node, list):
        return [normalize(v, uuid_map, in_authz_config=in_authz_config) for v in node]
    if isinstance(node, str):
        return uuid_map.get(node, node)
    return node


def snapshot_for_compare(kc: KeycloakAdmin, include_builtins: bool) -> dict:
    """Fetch + normalize a realm, ready for diffing."""
    raw = fetch_full_realm(kc, include_builtins=include_builtins)
    uuid_map = _build_uuid_map(raw)
    return normalize(raw, uuid_map)


# --------------------------------------------------------------------------- #
# Diff rendering
# --------------------------------------------------------------------------- #


def render_diff(left: dict, right: dict, left_label: str, right_label: str) -> int:
    """Print a human-readable diff. Returns 0 if equal, 1 if differences."""
    diff = DeepDiff(
        left,
        right,
        ignore_order=False,
        verbose_level=2,
        view="tree",
    )
    if not diff:
        print(f"✓ Realms identical: {left_label} == {right_label}")
        return 0

    total = sum(len(changes) for changes in diff.values())
    print(f"✗ {total} difference(s) between {left_label} and {right_label}")
    print()

    def _short(v: Any, limit: int = 140) -> str:
        if isinstance(v, (dict, list)):
            s = json.dumps(v, sort_keys=True, ensure_ascii=False)
        else:
            s = str(v)
        return s if len(s) <= limit else s[: limit - 1] + "…"

    for change_type, changes in diff.items():
        print(f"--- {change_type} ({len(changes)}) ---")
        for change in changes:
            path = change.path(output_format="list")
            path_str = _format_path(path)
            if change_type == "values_changed":
                print(f"  {path_str}")
                print(f"      LEFT : {_short(change.t1)}")
                print(f"      RIGHT: {_short(change.t2)}")
            elif change_type in ("dictionary_item_added", "iterable_item_added", "set_item_added"):
                print(f"  + {path_str}: {_short(change.t2)}")
            elif change_type in ("dictionary_item_removed", "iterable_item_removed", "set_item_removed"):
                print(f"  - {path_str}: {_short(change.t1)}")
            elif change_type == "type_changes":
                print(f"  {path_str}  type changed "
                      f"{type(change.t1).__name__} -> {type(change.t2).__name__}")
                print(f"      LEFT : {_short(change.t1)}")
                print(f"      RIGHT: {_short(change.t2)}")
            else:
                print(f"  {path_str}: {change!r}")
        print()
    return 1


def _format_path(path: list) -> str:
    """Render DeepDiff path list as a readable dotted path."""
    parts: list[str] = []
    for p in path:
        if isinstance(p, int):
            parts.append(f"[{p}]")
        else:
            parts.append(f".{p}" if parts else str(p))
    return "".join(parts) or "<root>"


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def parse_target(spec: str, label: str) -> tuple[str, str]:
    """Parse a `<url>/realms/<name>` spec into (base_url, realm_name)."""
    parsed = urlparse(spec)
    if not parsed.scheme or not parsed.netloc:
        sys.exit(f"error: --{label} must be a full URL like "
                 f"https://kc.example.com/realms/<realm>")
    path = parsed.path.rstrip("/")
    marker = "/realms/"
    if marker not in path:
        sys.exit(f"error: --{label} must include /realms/<realm-name>")
    base_path, realm = path.rsplit(marker, 1)
    if not realm:
        sys.exit(f"error: --{label} realm segment is empty")
    base_url = f"{parsed.scheme}://{parsed.netloc}{base_path}"
    return base_url, realm


def build_target(
    args: argparse.Namespace,
    side: str,  # "left" or "right"
    shared_user: Optional[str],
    shared_password: Optional[str],
) -> RealmTarget:
    url_spec = getattr(args, side)
    base_url, realm = parse_target(url_spec, side)
    user_raw = getattr(args, f"{side}_admin_user") or shared_user or "admin"
    pwd_raw = getattr(args, f"{side}_admin_password") or shared_password
    if not pwd_raw:
        sys.exit(
            f"error: --{side}-admin-password (or --admin-password) is required"
        )
    # Both user and password accept env:/op:// refs.
    user = resolve_password(user_raw, op_account=args.op_account)
    pwd = resolve_password(pwd_raw, op_account=args.op_account)
    return RealmTarget(
        url=base_url,
        realm=realm,
        admin_user=user,
        admin_password=pwd,
        admin_realm=args.admin_realm,
        verify_tls=not args.insecure,
    )


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Recursively compare two Keycloak realms.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("--left", required=True,
                    help="left realm URL, e.g. https://kc.example.com/realms/dsp")
    ap.add_argument("--right", default=None,
                    help="right realm URL; if omitted, --left is just dumped to --output-dir")
    ap.add_argument("--admin-user", default=None,
                    help="admin username shared by both realms (default: admin)")
    ap.add_argument("--admin-password", default=None,
                    help="admin password ref (env:VAR, op://..., or literal)")
    ap.add_argument("--left-admin-user", default=None, help="override --admin-user for LEFT")
    ap.add_argument("--left-admin-password", default=None, help="override --admin-password for LEFT")
    ap.add_argument("--right-admin-user", default=None, help="override --admin-user for RIGHT")
    ap.add_argument("--right-admin-password", default=None, help="override --admin-password for RIGHT")
    ap.add_argument("--admin-realm", default="master",
                    help="admin realm for login (default: master)")
    ap.add_argument("--op-account", default=None,
                    help="1Password account for op:// refs (e.g. virtru.1password.com)")
    ap.add_argument("--include-builtins", action="store_true",
                    help="include account, admin-cli, broker, etc. (default: excluded)")
    ap.add_argument("--insecure", action="store_true",
                    help="skip TLS verification")
    ap.add_argument("--output-dir", default=None,
                    help="also dump normalized JSON snapshots here")
    args = ap.parse_args()

    shared_user = args.admin_user
    shared_password = args.admin_password

    left_target = build_target(args, "left", shared_user, shared_password)
    print(f"→ fetching LEFT  {left_target.url}/realms/{left_target.realm}")
    left_kc = KeycloakAdmin(left_target)
    left_snap = snapshot_for_compare(left_kc, include_builtins=args.include_builtins)

    if args.output_dir:
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"left-{left_target.realm}.json").write_text(
            json.dumps(left_snap, indent=2, sort_keys=True)
        )

    if not args.right:
        # Dump-only mode
        if not args.output_dir:
            print(json.dumps(left_snap, indent=2, sort_keys=True))
        else:
            print(f"wrote {out / f'left-{left_target.realm}.json'}")
        return 0

    right_target = build_target(args, "right", shared_user, shared_password)
    print(f"→ fetching RIGHT {right_target.url}/realms/{right_target.realm}")
    right_kc = KeycloakAdmin(right_target)
    right_snap = snapshot_for_compare(right_kc, include_builtins=args.include_builtins)

    if args.output_dir:
        (out / f"right-{right_target.realm}.json").write_text(
            json.dumps(right_snap, indent=2, sort_keys=True)
        )
        print(f"  (snapshots written to {out})")

    print()
    return render_diff(
        left_snap,
        right_snap,
        left_label=f"{left_target.realm}@{urlparse(left_target.url).netloc}",
        right_label=f"{right_target.realm}@{urlparse(right_target.url).netloc}",
    )


if __name__ == "__main__":
    sys.exit(main())
