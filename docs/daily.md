# Daily use on your Mac

Open **MoneyMotion** in your user Applications folder. The desktop app launches a private HTTPS service on Mac loopback, verifies its certificate for this window, and uses a nonpersistent WebKit session. No global trust change is needed. The app does not launch the Wi-Fi demo, a cloud service, a public sign-up page or the quote service.

## First day

1. Choose a unique owner password with at least 14 characters. The desktop window receives a one-use token directly from its local supervisor. If setup expires after 15 minutes, quit and relaunch. Do not send anyone your password, activation code or recovery key.
2. In **Joint review**, enroll an authenticator. Securely retain your TOTP secret. Use a fresh code for each sensitive action. Invite your partner if appropriate. Both adults see all accounts, comments and plans. There is no password reset by email. Plan recovery before relying on this account.
3. Before entering real statements, copy the recovery key, identity, key-id and timezone from the protected home to a separate encrypted offline medium. Keep them out of S3, source control and synced folders. FileVault covers the internal disk, but a Mac admin or malware running as you can still read data while it is unlocked. Confirm that you can restore a test backup. Independent security review is still outstanding.
4. Use **Statements** to [load PDF, Excel, CSV or OFX files](../README.md#pdf-and-excel-statements) and preview and reconcile posted movements. Verify dates, currency and opening and closing balances. Correct a confirmed batch by undoing it and reimporting. Check the account, credit and investment views before making decisions. Joint policy changes need both approvals. Missing daily inputs can withhold recommendations.
5. Quit the app after use. Lock the Mac before leaving it. Reopen after upgrading. Treat the old browser and phone demos as public test surfaces. Never put financial data there.

## Local separation

The application is in ~/Applications/MoneyMotion.app. All daily state is in a separate user-only folder.

    MM="$HOME/Library/Application Support/MoneyMotion"
    ctl() { "$MM/runtime-env/bin/python" -I -B "$MM/control/controller.py" "$@"; }
    ctl status

| Directory | Purpose |
| --- | --- |
| data | Active SQLite file and transaction journal. Keep the directory in place. |
| releases | Content-addressed local application files. No ledger or secrets. |
| control and runtime-env | Independently installed supervisor and locked Python environment. |
| keys | Local backup key. Make an offline copy before relying on backups. |
| snapshots | Verified encrypted recovery points with opaque names. |
| recoveries | Restored copies, never active automatically. |
| runtime | Temporary TLS files. No persistent browser storage. |

FileVault and owner permissions are checked on launch. A missing ledger, wrong household identity, mismatched recovery key, incompatible schema or detected corruption stops startup. Do not run the installer again if a prior installation is present. Homebrew Python 3.12 is a runtime dependency. Do not remove it during development. The installed runtime is independent of this checkout’s virtual environment.

The installed service only binds loopback. Mac sandbox rules deny outbound socket connections, access to the recovery key and broker access from the parser to the ledger. The parser runs in a separate child with no inherited AWS credentials. Test these controls after macOS or Python upgrades. The sandbox mechanism is platform-specific. The service can read and modify its own ledger, so local code review remains essential. Local quotes are disabled. Anyone able to replace the trusted supervisor, the native app or its interpreter can defeat local protections.

## Frequent releases

The owner chooses a local digest explicitly. Public AWS and GitHub have no configured deployment route, webhook, runner, signing key or credential on the Mac. No code is pulled from a public deployment. Keep all unreviewed build and test work on a disposable machine or an unprivileged account with no access to the daily home. Never run an untrusted checkout as the financial OS user, even if it passes CI.

On a reviewed clean copy, install dependencies once with make setup. Run make review-local and inspect the exact diff, locks, test output and digest. The installed supervisor uses its own fixed file list. Close the desktop app for cutover. Use the installed command directly from a trusted terminal.

    ctl backup
    ctl update "$PWD" "$APPROVED"
    ctl status

Set APPROVED to the exact independently reviewed digest. A stage operation checks file identity, lock and schema, then copies only the allowed application files. Only one writer or update can hold the fence. Each promotion requires a verified local backup, a readiness test against disposable state, a second integrity check and an atomic current pointer replacement. A power loss before the switch leaves the old pointer active. An interrupted write is recovered by SQLite. The previous release stays available. The current version supports compatible application updates. A changed schema or Python dependency lock requires an explicit offline migration or a new trusted runtime deployment. No unattended migrations, GitHub pushes, timers or AWS-to-Mac deployment channel are enabled.

    ctl freeze
    ctl status
    ctl resume
    ctl rollback

Freeze prevents subsequent promotions and rollbacks. Resume deliberately before an owner-authorized rollback. Rollback switches code after preflight and never restores older data. When integrity is uncertain, keep the app closed and recover to a separate directory. If a security issue affects the current release, quit it first and leave updates frozen until a trusted replacement is ready.

## Recovery

After owner activation the supervisor takes an encrypted snapshot on startup, checks for revisions every 15 seconds while open, and checks again on orderly close. The live database commits each successful transaction with full synchronization. The snapshot interval is a target, not a guaranteed recovery point. A failed backup stops the session. Full snapshots use memory and disk proportional to ledger size. Monitor free space and periodically archive or prune verified old copies manually. The status count is not proof that an off-device copy exists.

    ctl backup
    ctl restore-copy "$MM/snapshots/$NAME.enc"

Use the opaque basename without the suffix as NAME. A newly authenticated and checked recovery is placed in recoveries under a new name. The command rejects wrong keys, mismatched households and pre-activation copies. Inspect the dates and reconcile more recent changes. Recovered sessions and outstanding invitations are discarded. Password hashes and TOTP enrollment remain. Never swap the active database while the app is open.

If the original Mac is unavailable, restore on a trusted FileVault Mac with the offline recovery key and archived copy of this source kit. Install dependencies on the clean machine and decrypt to a new protected location.

    umask 077
    .venv/bin/python recovery.py restore "$OFFLINE_KEY" "$DOWNLOADED" "$NEW_FILE"

The helper never overwrites an existing file. Validate user access and household identity before resuming. For a manual cutover on a replacement Mac, install the trusted app, keep it closed, preserve its entire new data directory and matching identity and keys separately, and place the recovered database in a fresh data directory named ledger.db with mode 600. Restore the original identity, timezone, key-id and keys/recovery.key as a matching set. Run ctl status and take a fresh backup before reopening. Fence the old Mac first. Never run two live copies. If any WAL or journal sidecar is present, preserve the entire directory and investigate before switching. Data written since the snapshot must be reconciled separately.

To rotate keys after suspected exposure, stop the app, preserve the existing key offline, verify an old snapshot, generate a fresh key using recovery.py key into a new protected path, then atomically replace the key and its SHA-256 hex key-id file while stopped. Take and test a new snapshot before retiring old media. Old encrypted snapshots still need the old key. Loss of all key copies prevents recovery.

For optional off-site protection read [the S3 runbook](../vault/README.md). Until the owner enables it and verifies restore, backups on this Mac alone do not protect against losing the machine.


## Optional AI extraction

For statements the local readers cannot handle, MoneyMotion can ask a language model to extract the transactions: either a model on Amazon Bedrock in your own AWS account (Claude or an OpenAI GPT model), or a model server running on this Mac. It is off until you set it up and you choose it per file. Read [the boundary and what leaves the Mac](../SECURITY.md#optional-ai-statement-extraction) first.

### Choosing the model in extractor.json

`$MM/extractor.json` is an owner-only file of at most 4096 bytes with exactly one of these shapes. Any other set of keys is rejected and the app reports that AI extraction is not set up correctly.

    {"url": "<function URL>", "region": "us-east-1", "profile": "moneymotion-extractor"}

    {"provider": "bedrock", "url": "<function URL>", "region": "us-east-1",
     "profile": "moneymotion-extractor", "model": "<Bedrock model ID>"}

    {"provider": "local", "endpoint": "http://127.0.0.1:11434/v1", "model": "<model name>"}

- The first shape is the original one and keeps working: it means Bedrock through the Lambda with the Lambda's default model.
- `"provider": "bedrock"` is the same Lambda. `model` is optional; without it the Lambda uses its default. A model ID starts with `anthropic.` or `openai.`. The Lambda runs only models in its own allowlist (`SE_ALLOWED_MODELS`, set from the `model_ids` list in the aws repository's Terraform), so add the model there and deploy before naming it here. A model outside the allowlist is refused, the app reports a setup problem and nothing is extracted.
- `"provider": "local"` uses an OpenAI-compatible server on this Mac (Ollama, LM Studio, llama.cpp or vLLM). `endpoint` must be exactly `http://127.0.0.1:<port>/v1`: no host names, no https, no other path, and not the app's own ports 8742 or 18742. Nothing is sent to AWS and no AWS sign-in is needed.

Both the `provider` key and local mode need the newer supervisor from [the one-time models upgrade](#installing-the-extractor-supervisor). Until it is installed, keep the original shape.

### Bedrock setup

1. Deploy the extractor from the aws repository (`docs/statement-extractor.md`) and note its `function_url`.
2. Add the `moneymotion-extractor` AWS profile from that guide and run `aws sso login --profile moneymotion-sso`. Sessions expire; the app asks you to sign in again when needed.
3. With the app closed, create the config with owner-only permissions (to pick a model other than the Lambda default, use the second shape above):

       umask 077
       printf '{"url": "%s", "region": "us-east-1", "profile": "moneymotion-extractor"}\n' "$FUNCTION_URL" > "$MM/extractor.json"

4. Open the app. When a statement cannot be read, choose **Extract with AI**. The result opens as a CSV marked as extracted by AI. Check every date, amount and sign, then confirm as usual.

### Local model setup

1. Install a model server and a model. With Ollama: `ollama pull <model name>`, then `ollama serve`, which listens on 127.0.0.1:11434 by default. Keep it bound to 127.0.0.1.
2. Pick a model that supports JSON-schema structured output (OpenAI `response_format` of type `json_schema`). Output that does not match the schema is rejected. Small models extract poorly: expect missing rows, wrong signs and failed reconciliation, so prefer the largest model your Mac runs comfortably.
3. With the app closed, create the config with owner-only permissions:

       umask 077
       printf '{"provider": "local", "endpoint": "http://127.0.0.1:11434/v1", "model": "%s"}\n' "$MODEL" > "$MM/extractor.json"

4. Open the app and use **Extract with AI** as above. If the server is not running, the app says so and nothing is extracted; start it and try again. A long statement can take minutes on a local model; the app waits up to about five minutes.

Whatever process listens on that port receives the masked statement text, so make sure it is the model server you started.

### Installing the extractor supervisor

The first AI release is not a normal `ctl update`: it adds `botocore` and three small dependencies to the runtime lock, which `ctl update` refuses, and it replaces the supervisor files `controller.py` and `isolation.py`. Use the one-time upgrade, which pins every input by hash, takes a verified backup, installs the four pure-Python wheels by the exact URL and SHA-256 in the reviewed lock, without replacing any installed package, swaps the supervisor files, and stages and promotes through the new supervisor. Any failure before promotion restores the previous supervisor and removes the added packages.

On a reviewed clean copy, with the MM variable defined above:

    make setup            # locked development environment
    make review-local     # full checks; prints the digest to approve
    # quit MoneyMotion
    "$MM/runtime-env/bin/python" -IB native/upgrade_ai.py "$APPROVED" --check
    "$MM/runtime-env/bin/python" -IB native/upgrade_ai.py "$APPROVED"
    ctl status

The dry run (`--check`) verifies the previous install, the kit and the wheels and changes nothing. The upgrade refuses any install whose supervisor or lock does not match the known previous versions. `ctl rollback` returns to the previous release; the new supervisor and the added libraries stay and run it unchanged. Only then create `extractor.json` as above.

Choosing a Bedrock model and the local provider need a newer supervisor again, because the supervisor validates `extractor.json` and builds the extractor's sandbox. After `upgrade_ai.py`, install it with the one-time `native/upgrade_models.py`, the same way:

    # quit MoneyMotion
    "$MM/runtime-env/bin/python" -IB native/upgrade_models.py "$APPROVED" --check
    "$MM/runtime-env/bin/python" -IB native/upgrade_models.py "$APPROVED"
    ctl status

Always run the dry run (`--check`) first; it changes nothing. The upgrade refuses any install whose supervisor does not match the known previous version and restores it on any failure before promotion. The original `extractor.json` shape keeps working before and after.

## Original Mac installation upgrade

Fresh installs include Excel readers. For the original Mac installation only, the reviewed one-time upgrade adds three locked reader packages without replacing existing libraries, the controller or the database. Run make setup and make review-local on a trusted copy to cache the wheels and review the digest. Quit MoneyMotion, set APPROVED to the reviewed digest and use the MM variable defined above.

    "$MM/runtime-env/bin/python" -IB native/upgrade_excel.py "$APPROVED"
    ctl status

The installer requires the original dependency set, checks the new lock, uses cached wheels offline and backs up before switching. Normal rollback restores the previous application release and leaves the additive readers installed. For subsequent compatible releases use the standard update procedure.
