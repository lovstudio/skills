from __future__ import annotations
import argparse
import json
import os
import platform
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
MANAGED_KEYS_RELATIVE_PATHS = [Path.home() / 'Library' / 'Application Support' / 'ai.lovstudio.wdb-pro' / 'database-keys' / 'wdb-pro-managed-keys.json', Path.home() / 'Library' / 'Application Support' / 'me.lovpen.wdb-pro' / 'database-keys' / 'wdb-pro-managed-keys.json']
DEFAULT_DB_DIR = Path.home() / 'Library' / 'Containers' / 'com.tencent.xinWeChat' / 'Data' / 'Documents' / 'xwechat_files'

@dataclass(frozen=True)
class Account:
    id: str
    account: str
    db_dir: Path
    database_count: int
    total_size: int
    last_modified: Optional[int]

    def public(self) -> Dict[str, Any]:
        return {'id': self.id, 'account': self.account, 'dbDir': str(self.db_dir), 'databaseCount': self.database_count, 'totalSize': self.total_size, 'lastModified': self.last_modified}

def discover_accounts() -> List[Account]:
    root = DEFAULT_DB_DIR
    if not root.is_dir():
        return []
    accounts: List[Account] = []
    for account_dir in sorted(root.iterdir()):
        if not account_dir.is_dir():
            continue
        db_dir = account_dir / 'db_storage'
        if not db_dir.is_dir():
            continue
        database_count = 0
        total_size = 0
        last_modified: Optional[int] = None
        for path in db_dir.rglob('*'):
            if not path.is_file() or path.suffix.lower() != '.db':
                continue
            database_count += 1
            try:
                stat = path.stat()
            except OSError:
                continue
            total_size += stat.st_size
            modified = int(stat.st_mtime)
            last_modified = max(last_modified or 0, modified)
        account_id = _account_id(account_dir.name)
        accounts.append(Account(id=account_id, account=account_dir.name, db_dir=db_dir, database_count=database_count, total_size=total_size, last_modified=last_modified))
    return sorted(accounts, key=lambda item: item.account)

def _account_id(directory_name: str) -> str:
    return re.sub('[^a-zA-Z0-9_-]+', '-', directory_name).strip('-') or 'unknown'

def scan_accounts_with_keys() -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for account in discover_accounts():
        matching: List[Path] = []
        for path in MANAGED_KEYS_RELATIVE_PATHS:
            if path.is_file() and account_db_has_keys(path, account.db_dir):
                matching.append(path)
        output.append({**account.public(), 'keySource': str(matching[0]) if matching else None, 'keyCount': _key_count(matching[0]) if matching else 0})
    return output

def account_db_has_keys(keys_path: Path, db_dir: Path) -> bool:
    try:
        data = json.loads(keys_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, list):
        return False
    needle = str(db_dir.resolve())
    return any((str(entry.get('path', '')).startswith(needle) for entry in data))

def _key_count(keys_path: Optional[Path]) -> int:
    if keys_path is None or not keys_path.is_file():
        return 0
    try:
        data = json.loads(keys_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return 0
    return len(data) if isinstance(data, list) else 0
if __name__ == "__main__":
    if sys.argv[1:] != ["status"]:
        raise SystemExit("Only read-only status is supported")
    fields = {"id", "account", "dbDir", "keyCount", "databaseCount"}
    rows = [{k: v for k, v in item.items() if k in fields} for item in scan_accounts_with_keys()]
    print(json.dumps({"accounts": rows}))
