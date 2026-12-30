"""CLI seed; only trusted operator should run this command."""
import argparse
from sqlalchemy import select
from common import Session
from vendor_service import AppUser
from password_utils import hash_password
p=argparse.ArgumentParser()
p.add_argument('--username',required=True)
p.add_argument('--role',choices=['admin','operator','reader'],required=True)
a=p.parse_args()
from getpass import getpass
password=getpass('New password (12+ characters): ')
with Session() as db:
    if db.scalar(select(AppUser).where(AppUser.username==a.username)):
        raise SystemExit('Username already exists')
    db.add(AppUser(username=a.username,role=a.role,password_hash=hash_password(password)))
    db.commit()
print('Created',a.username,'with role',a.role)
