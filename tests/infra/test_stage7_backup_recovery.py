"""Stage 7 backup and recovery safety regressions."""
from __future__ import annotations
import hashlib
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUN_BACKUP = ROOT / "infra/docker/run_backup.sh"
RESTORE = ROOT / "infra/scripts/restore.sh"
DOCKERFILE = ROOT / "infra/docker/backup.Dockerfile"
HEALTHCHECK = ROOT / "infra/docker/healthcheck.sh"
COMPOSE = ROOT / "docker-compose.prod.yml"

def _executable(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)

# Preserve the helper name used by the earlier Stage 7 regression cases.
executable = _executable

def make_dump(path: pathlib.Path) -> None:
    with path.open("wb") as output:
        subprocess.run(["gzip", "-c"], input=b"-- PostgreSQL database dump\nCREATE TABLE probe (id integer);\n", stdout=output, check=True)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    pathlib.Path(f"{path}.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")

def test_backup_image_uses_postgres17_and_bash() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "FROM alpine:3.23" in text and "postgresql17-client" in text and "postgresql16-client" not in text
    assert "    bash \\" in text
    assert RUN_BACKUP.read_text(encoding="utf-8").startswith("#!/bin/bash\n")
    assert "    aws-cli \\" in text
    compose = COMPOSE.read_text(encoding="utf-8")
    assert "S3_BUCKET=${S3_BUCKET:?...}" in compose
    assert "AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:?...}" in compose
    assert "mem_limit: 512m" in compose

def test_backup_runner_rejects_old_client(tmp_path: pathlib.Path) -> None:
    binary=tmp_path/"bin"; binary.mkdir()
    executable(binary/"pg_dump", "#!/bin/sh\necho 'pg_dump (PostgreSQL) 16.9'\n")
    out=tmp_path/"backups"; env=os.environ.copy()
    env.update({"PATH":f"{binary}:{env.get('PATH','')}","DATABASE_URL":"postgresql://example.invalid/db","BACKUP_DIR":str(out)})
    result=subprocess.run(["bash", str(RUN_BACKUP)],env=env,text=True,capture_output=True,timeout=10)
    assert result.returncode != 0 and "too old" in result.stderr
    assert not list(out.glob("parwa_backup_*.sql.gz"))

def test_backup_runner_writes_private_dump_and_checksum(tmp_path: pathlib.Path) -> None:
    binary=tmp_path/"bin"; binary.mkdir()
    executable(binary/"pg_dump", "#!/bin/sh\nif [ \"$1\" = \"--version\" ]; then echo 'pg_dump (PostgreSQL) 17.6'; exit 0; fi\nprintf '%s\\n' '-- PostgreSQL database dump' 'CREATE TABLE probe (id integer);'\n")
    out=tmp_path/"backups"; env=os.environ.copy()
    env.update({"PATH":f"{binary}:{env.get('PATH','')}","DATABASE_URL":"postgresql://example.invalid/db","BACKUP_DIR":str(out)})
    result=subprocess.run(["bash", str(RUN_BACKUP)],env=env,text=True,capture_output=True,timeout=10)
    assert result.returncode == 0, result.stdout+result.stderr
    dumps=list(out.glob("parwa_backup_*.sql.gz")); assert len(dumps)==1
    dump=dumps[0]
    assert dump.stat().st_mode & 0o777 == 0o600
    assert pathlib.Path(f"{dump}.sha256").stat().st_mode & 0o777 == 0o600
    assert subprocess.run(["gzip","-t",str(dump)]).returncode == 0
    assert subprocess.run(["sha256sum","-c",f"{dump.name}.sha256"],capture_output=True,cwd=out).returncode == 0
    assert not list(out.glob("*.tmp"))

def test_backup_healthcheck_requires_and_verifies_checksum(tmp_path: pathlib.Path) -> None:
    out=tmp_path/"backups"; out.mkdir(); dump=out/"parwa_backup_20261204_100000.sql.gz"; make_dump(dump)
    side=pathlib.Path(f"{dump}.sha256"); side.unlink()
    env=os.environ.copy(); env["BACKUP_DIR"]=str(out)
    result=subprocess.run(["sh",str(HEALTHCHECK)],env=env,text=True,capture_output=True,timeout=10)
    assert result.returncode == 1 and "no SHA-256 checksum" in result.stdout
    digest=hashlib.sha256(dump.read_bytes()).hexdigest(); side.write_text(f"{digest}  {dump.name}\n")
    result=subprocess.run(["sh",str(HEALTHCHECK)],env=env,text=True,capture_output=True,timeout=10)
    assert result.returncode == 0, result.stdout+result.stderr

def test_restore_dry_run_has_no_side_effects(tmp_path: pathlib.Path) -> None:
    dump=tmp_path/"restore.sql.gz"; make_dump(dump); binary=tmp_path/"bin"; binary.mkdir()
    calls=tmp_path/"commands.log"; events=tmp_path/"events.log"
    executable(binary/"psql", f"#!/bin/sh\necho psql >> '{calls}'\n")
    executable(binary/"pg_dump", f"#!/bin/sh\necho pg_dump >> '{calls}'\n")
    env=os.environ.copy(); env.update({"PATH":f"{binary}:{env.get('PATH','')}","BACKUP_DIR":str(tmp_path),
        "APP_STOP_COMMAND":f"echo stop >> '{events}'","APP_START_COMMAND":f"echo start >> '{events}'"})
    result=subprocess.run(["bash",str(RESTORE),"--dry-run","--file",str(dump)],env=env,text=True,capture_output=True,timeout=10)
    assert result.returncode == 0, result.stdout+result.stderr
    assert "No database, backup, or application state was changed" in result.stdout
    assert not calls.exists() and not events.exists()
    assert not list(tmp_path.glob("parwa_prerestore_*.sql.gz"))

def test_restore_s3_dry_run_never_downloads(tmp_path: pathlib.Path) -> None:
    binary=tmp_path/"bin"; binary.mkdir(); calls=tmp_path/"aws.log"
    executable(binary/"aws", f"#!/bin/sh\necho called >> '{calls}'\nexit 1\n")
    env=os.environ.copy(); env.update({"PATH":f"{binary}:{env.get('PATH','')}","BACKUP_DIR":str(tmp_path)})
    result=subprocess.run(["bash",str(RESTORE),"--s3","s3://backup-bucket/parwa/latest.sql.gz","--dry-run"],env=env,text=True,capture_output=True,timeout=10)
    assert result.returncode == 0, result.stdout+result.stderr
    assert not calls.exists()
    assert "Would download s3://backup-bucket/parwa/latest.sql.gz" in result.stdout


def test_restore_s3_download_verifies_portable_checksum_sidecar(tmp_path: pathlib.Path) -> None:
    source = tmp_path / "test.sql.gz"
    make_dump(source)
    binary = tmp_path / "bin"
    binary.mkdir()
    _executable(
        binary / "aws",
        "#!/bin/sh\n"
        "[ \"$1 $2\" = \"s3 cp\" ] || exit 3\n"
        "if [ \"$3\" = \"s3://backup-bucket/parwa/test.sql.gz.sha256\" ]; then\n"
        f"  cp '{source}.sha256' \"$4\"\n"
        "else\n"
        f"  cp '{source}' \"$4\"\n"
        "fi\n",
    )
    psql_log = tmp_path / "psql.log"
    _executable(binary / "psql", f"#!/bin/sh\necho called >> '{psql_log}'\ncat >/dev/null || true\nexit 0\n")
    env = os.environ.copy()
    env.update({"PATH": f"{binary}:{env.get('PATH', '')}", "BACKUP_DIR": str(tmp_path / "restore"), "PGPASSWORD": ""})
    result = subprocess.run(
        ["bash", str(RESTORE), "--s3", "s3://backup-bucket/parwa/test.sql.gz", "--force", "--no-pre-backup"],
        env=env, text=True, capture_output=True, check=False, timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Database restore completed successfully" in result.stdout
    restored = list((tmp_path / "restore").glob("s3_restore_*/*.sql.gz"))
    assert len(restored) == 1
    assert restored[0].name == "test.sql.gz"
    assert psql_log.exists()


def test_backup_runner_uploads_and_verifies_encrypted_s3_objects(tmp_path: pathlib.Path) -> None:
    binary = tmp_path / "bin"
    binary.mkdir()
    remote = tmp_path / "remote-s3"
    remote.mkdir()
    aws_log = tmp_path / "aws.log"
    _executable(
        binary / "aws",
        f"#!/bin/sh\necho \"$*\" >> '{aws_log}'\n"
        "[ \"$1 $2\" = \"s3 cp\" ] || exit 3\n"
        "src=\"$3\"; dst=\"$4\"\n"
        "case \"$src\" in\n"
        "  s3://*) key=\"${src#s3://}\"; key=\"${key#*/}\"; cp \"$REMOTE_S3_ROOT/$key\" \"$dst\" ;;\n"
        "  *) key=\"${dst#s3://}\"; key=\"${key#*/}\"; mkdir -p \"$REMOTE_S3_ROOT/$(dirname \"$key\")\"; cp \"$src\" \"$REMOTE_S3_ROOT/$key\" ;;\n"
        "esac\n",
    )
    _executable(
        binary / "pg_dump",
        "#!/bin/sh\nif [ \"${1:-}\" = \"--version\" ]; then echo 'pg_dump (PostgreSQL) 17.6'; exit 0; fi\n"
        "printf '%s\\\\n' '-- PostgreSQL database dump' 'CREATE TABLE probe (id integer);'\n",
    )
    backup_dir = tmp_path / "backups"
    env = os.environ.copy()
    env.update({
        "PATH": f"{binary}:{env.get('PATH', '')}",
        "DATABASE_URL": "postgresql://example.invalid/db",
        "BACKUP_DIR": str(backup_dir),
        "S3_BUCKET": "parwa-backup-test",
        "S3_PREFIX": "nightly",
        "AWS_DEFAULT_REGION": "ap-south-1",
        "REMOTE_S3_ROOT": str(remote),
    })
    result = subprocess.run(["bash", str(RUN_BACKUP)], env=env, text=True, capture_output=True, check=False, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr
    local_dump = next(backup_dir.glob("parwa_backup_*.sql.gz"))
    remote_dump = remote / "nightly" / local_dump.name
    assert remote_dump.exists()
    assert remote_dump.read_bytes() == local_dump.read_bytes()
    remote_sidecar = pathlib.Path(f"{remote_dump}.sha256")
    assert remote_sidecar.exists()
    assert remote_sidecar.read_text(encoding="utf-8").split()[1] == local_dump.name
    calls = aws_log.read_text(encoding="utf-8")
    assert "--sse AES256" in calls
    assert "Encrypted S3 backup and checksum independently downloaded and verified" in result.stdout
