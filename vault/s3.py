"""An independent ciphertext transport. No ledger access, decryption or plaintext APIs."""

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from botocore.config import Config

PREFIX = "snapshots/"
MAX = 1024**3


def require(ok):
    if not ok:
        raise ValueError("Backup policy or object verification failed")


def digest(raw):
    return base64.b64encode(hashlib.sha256(raw).digest()).decode()


def exclusive(path, raw):
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb"
    ) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def target(bucket, account):
    require(
        re.fullmatch("[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
        and re.fullmatch("[0-9]{12}", account)
    )
    return dict(Bucket=bucket, ExpectedBucketOwner=account)


def validate_key(arn, account, region):
    require(
        re.fullmatch(
            rf"arn:aws:kms:{re.escape(region)}:{re.escape(account)}:key/[0-9a-f]{{8}}-(?:[0-9a-f]{{4}}-){{3}}[0-9a-f]{{12}}",
            arn,
        )
    )


def upload(s3, dest, raw, days, kms_key):
    validate_key(kms_key, dest["ExpectedBucketOwner"], s3.meta.region_name)
    require(
        30 <= days <= 3650
        and 1024 < len(raw) <= MAX
        and raw.startswith(b"MM-SNAPSHOT-2\0")
    )
    require(s3.get_bucket_versioning(**dest).get("Status") == "Enabled")
    require(
        s3.get_object_lock_configuration(**dest)["ObjectLockConfiguration"][
            "ObjectLockEnabled"
        ]
        == "Enabled"
    )
    block = s3.get_public_access_block(**dest)["PublicAccessBlockConfiguration"]
    require(
        all(
            block.get(k) is True
            for k in [
                "BlockPublicAcls",
                "IgnorePublicAcls",
                "BlockPublicPolicy",
                "RestrictPublicBuckets",
            ]
        )
    )
    key = PREFIX + secrets.token_hex(24)
    checksum = digest(raw)
    until = datetime.now(timezone.utc) + timedelta(days=days)
    result = s3.put_object(
        **dest,
        Key=key,
        Body=raw,
        IfNoneMatch="*",
        ChecksumAlgorithm="SHA256",
        ChecksumSHA256=checksum,
        ServerSideEncryption="aws:kms",
        SSEKMSKeyId=kms_key,
        ObjectLockMode="COMPLIANCE",
        ObjectLockRetainUntilDate=until,
    )
    require(
        result.get("ServerSideEncryption") == "aws:kms"
        and result.get("SSEKMSKeyId") == kms_key
    )
    version = result.get("VersionId")
    require(version and version != "null" and result.get("ChecksumSHA256") == checksum)
    return dict(
        key=key,
        version=version,
        sha256=checksum,
        until=until.isoformat(),
        size=len(raw),
    )


def download(s3, dest, receipt, kms_key):
    validate_key(kms_key, dest["ExpectedBucketOwner"], s3.meta.region_name)
    require(
        re.fullmatch(PREFIX + "[a-f0-9]{48}", receipt["key"])
        and receipt["version"] not in ("", "null")
    )
    response = s3.get_object(
        **dest, Key=receipt["key"], VersionId=receipt["version"], ChecksumMode="ENABLED"
    )
    stream = response["Body"]
    try:
        require(
            response["VersionId"] == receipt["version"]
            and 1024 < response["ContentLength"] == receipt["size"] <= MAX
        )
        require(
            response["ServerSideEncryption"] == "aws:kms"
            and response["SSEKMSKeyId"] == kms_key
            and response["ObjectLockMode"] == "COMPLIANCE"
        )
        require(
            response["ObjectLockRetainUntilDate"]
            >= datetime.fromisoformat(receipt["until"]) - timedelta(seconds=1)
        )
        raw = stream.read(MAX + 1)
        require(
            len(raw) == receipt["size"]
            and raw.startswith(b"MM-SNAPSHOT-2\0")
            and digest(raw) == receipt["sha256"]
        )
        return raw
    finally:
        stream.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["upload", "download"])
    p.add_argument("directory", type=Path)
    p.add_argument("name")
    for flag in ("profile", "region", "account", "bucket", "kms-key"):
        p.add_argument("--" + flag, required=True)
    p.add_argument("--days", type=int, default=30)
    args = p.parse_args()
    require(re.fullmatch("[a-f0-9]{48}", args.name))
    require(
        args.profile not in ("default", "")
        and re.fullmatch("[a-z]{2}-[a-z]+-[0-9]", args.region)
    )
    require(
        args.directory.resolve() == args.directory.absolute()
        and args.directory.stat().st_mode & 0o077 == 0
    )
    dest = target(args.bucket, args.account)
    os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
    s3 = boto3.Session(profile_name=args.profile, region_name=args.region).client(
        "s3",
        endpoint_url=f"https://s3.{args.region}.amazonaws.com",
        verify=True,
        config=Config(
            signature_version="s3v4",
            ignore_configured_endpoint_urls=True,
            connect_timeout=8,
            read_timeout=60,
            retries={"mode": "standard", "max_attempts": 3},
            proxies={},
        ),
    )
    snapshot = args.directory / (args.name + ".enc")
    receipt = snapshot.with_suffix(".receipt")
    if args.action == "upload":
        require(
            not receipt.exists()
            and not snapshot.is_symlink()
            and snapshot.stat().st_size <= MAX
        )
        ref = upload(s3, dest, snapshot.read_bytes(), args.days, args.kms_key)
        exclusive(receipt, json.dumps(ref).encode())
        print(
            "Version receipt saved. Verify download with the separate recovery profile."
        )
    else:
        require(not receipt.is_symlink())
        raw = download(s3, dest, json.loads(receipt.read_bytes()), args.kms_key)
        exclusive(snapshot.with_suffix(".download"), raw)
        print(
            "Version verified. Authenticate and restore locally with the recovery key."
        )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Transfer failed. Check bucket policy, version, permissions and checksum."
        ) from None
