# Legacy browser evaluation

For the installed desktop application, use [daily operations](daily.md). The commands below apply to synthetic developer environments and use different paths and trust settings. Do not point them at a daily ledger.

## Private evaluation with synthetic data

Use one Mac installation and OS account per household. No data from demo is copied. The private preview requires FileVault on the internal user volume and a locally trusted certificate. The startup check does not independently attest every swap, temporary or backup device. Verify those separately. Keep all state out of shared or synced folders.

For a local evaluation with mkcert installed, use an owner-controlled local CA. The first command adds that CA to the local trust store and requires owner approval. Protect its private key.

    mkcert -install
    mkdir -p .state/private
    chmod 700 .state/private
    mkcert -cert-file .state/private/server.pem -key-file .state/private/server.key 127.0.0.1
    chmod 600 .state/private/server.key
    MM_ZONE=America/New_York make private

Open https://127.0.0.1:8742 and choose Owner. Read .state/private/activation locally in a trusted editor. Supply that one-use code within 15 minutes and choose a unique password of at least 14 characters. Delete the code file after activation. If unused and expired, stop and run `.venv/bin/python start.py private --bootstrap`. Only an unclaimed installation can reset it. Choose the household IANA time zone consistently on every launch. In Joint review reauthenticate to invite Partner with a 15-minute code. Enroll TOTP on both accounts and keep recovery material offline. An authenticator code already used for sign-in cannot be reused within its time step. Sessions expire after eight hours. Keep devices locked and log out. No self-service password recovery.

A private IPv4 LAN binding additionally requires client certificates. Bootstrap locally first. Use a server certificate covering the chosen private IP, install the trusted public root on both devices, and put a dedicated client CA public certificate in .state/private/clients.pem. Issue individual client-auth certificates from that CA offline, install the identities on approved devices only and restrict host firewall access to those devices. Start with `MM_PRIVATE_IP="$LAN_IP" make private` using the assigned RFC1918 address. Use HTTPS on port 8742. Never forward ports. Rotate the client CA and remaining identities if a device is lost. Stop the service before changing trust or keys. This profile has not been tested on two physical devices.

## Backup and recovery

For native SQLite only. Define KEY and SNAP as new absolute file paths on separate protected media. Keep the key offline, separately duplicated and out of Git. Use a new opaque name for every snapshot. Run after activation, preferably with the app stopped.

    .venv/bin/python recovery.py key "$KEY"


    .venv/bin/python recovery.py backup "$KEY" .state/private/ledger.db "$SNAP"
    .venv/bin/python recovery.py restore "$KEY" "$SNAP" .state/private/recovered.db

The key command runs once per rotation. Keep older keys until the corresponding backups expire. Snapshots use AES-GCM with a fresh random nonce, omit sessions and invitations, and are decrypted and checked on creation. Restore refuses to overwrite. Size and timestamps remain visible. Keep a daily encrypted copy for a proposed 24-hour recovery point with 30-day expiry. Scheduling and expiry are manual. No recovery time guarantee.

Fence the old writer and stop all launches before recovery. Preserve the existing directory and any journal sidecars on encrypted storage. Check snapshot date and reconcile recent activity. Only after owner approval use the verified recovered file as ledger.db in a new isolated installation, issue fresh TLS materials and validate balances before resuming. Never promote two writers or automatically overwrite newer data. To retire a household stop the app, remove its private state, exports and keys and expire authorized backups separately. SSD deletion alone cannot guarantee erasure.

## Updates and AWS

Updates are manual and frozen by default. No timer, automatic promotion or publishing job is installed. Inspect revisions and locks, test in a new directory with synthetic state, run make verify and make rehearse, then stop writes and verify a fresh encrypted backup before any candidate migration. Keep the previous application and data directory. Roll back code only if schema compatibility is established and no newer writes are at risk. Stop on uncertain integrity.

For an optional synthetic AWS evaluation only, use a private Linux VM with Docker Compose, encrypted disk and managed access. No inbound application port is needed. Copy only the extracted kit, use the same Compose command and forward remote loopback port 8743 using a private tunnel. For an already configured SSH alias use `ssh -N -L 127.0.0.1:8743:127.0.0.1:8743 "$VM_ALIAS"`. Open http://127.0.0.1:8743 locally. No AWS resources or IAM changes are included. There is no public or financial deployment approval.
