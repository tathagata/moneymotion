import boto3
import pytest
import s3
from botocore.exceptions import ClientError
from moto import mock_aws

KEY = "arn:aws:kms:us-east-1:123456789012:key/11111111-2222-3333-4444-555555555555"


@mock_aws
def test_retained_version(monkeypatch):
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="fake",
        aws_secret_access_key="fake",
    )
    dest = s3.target("mm-test-fixture", "123456789012")
    client.create_bucket(Bucket=dest["Bucket"], ObjectLockEnabledForBucket=True)
    raw = b"MM-SNAPSHOT-2\0" + bytes(range(256)) * 8
    config = {
        k: True
        for k in [
            "BlockPublicAcls",
            "IgnorePublicAcls",
            "BlockPublicPolicy",
            "RestrictPublicBuckets",
        ]
    }
    client.put_public_access_block(
        **dest, PublicAccessBlockConfiguration=dict(config, BlockPublicPolicy=False)
    )
    with pytest.raises(ValueError):
        s3.upload(client, dest, raw, 30, KEY)
    client.put_public_access_block(**dest, PublicAccessBlockConfiguration=config)
    with pytest.raises(ValueError):
        s3.upload(client, dest, b"SQLite format 3" + bytes(2000), 30, KEY)
    receipt = s3.upload(client, dest, raw, 30, KEY)
    assert s3.download(client, dest, receipt, KEY) == raw
    with pytest.raises(ValueError):
        s3.download(client, dest, dict(receipt, sha256="bad"), KEY)
    with pytest.raises(ValueError):
        s3.download(client, dest, receipt, KEY[:-1] + "0")
    with pytest.raises(ValueError):
        s3.upload(client, dest, raw, 1, KEY)
    with pytest.raises(ValueError):
        s3.upload(client, dest, raw, 30, KEY.replace("us-east-1", "us-west-2"))
    with pytest.raises(ClientError):
        client.delete_object(**dest, Key=receipt["key"], VersionId=receipt["version"])


@mock_aws
def test_full_restore(tmp_path, monkeypatch):
    """Use actual encryption/recovery in a different interpreter than the cloud transport."""
    import sqlite3
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    python = root / ".venv/bin/python"
    key = tmp_path / "offline.key"
    source = tmp_path / "fixture.db"
    env = {"MM_DB": str(source)}
    subprocess.run(
        [python, "-c", 'import ledger;ledger.initialize(True,"")'],
        cwd=root,
        env=env,
        check=True,
    )

    def offline(*args):
        return subprocess.run(
            [python, "recovery.py", *args], cwd=root, env={}, check=True
        )

    offline("key", key)
    encrypted = tmp_path / "test.enc"
    offline("backup", key, source, encrypted)
    ciphertext = encrypted.read_bytes()
    assert b"SQLite format" not in ciphertext and b"School lunches" not in ciphertext
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="fake",
        aws_secret_access_key="fake",
    )
    dest = s3.target("mm-roundtrip", "123456789012")
    client.create_bucket(Bucket=dest["Bucket"], ObjectLockEnabledForBucket=True)
    client.put_public_access_block(
        **dest,
        PublicAccessBlockConfiguration=dict(
            BlockPublicAcls=True,
            IgnorePublicAcls=True,
            BlockPublicPolicy=True,
            RestrictPublicBuckets=True,
        ),
    )
    receipt = s3.upload(client, dest, ciphertext, 30, KEY)
    downloaded = tmp_path / "version.download"
    s3.exclusive(downloaded, s3.download(client, dest, receipt, KEY))
    restored = tmp_path / "fresh.db"
    offline("restore", key, downloaded, restored)
    with sqlite3.connect(restored) as db:
        assert db.execute(
            "select sum(cash),sum(cash+contra) from journal"
        ).fetchone() == (200000, 0)
