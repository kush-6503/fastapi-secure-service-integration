"""Shared token verifier; token issuing is a local CLI, never a public endpoint."""
import os
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Header, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

SECRET=os.getenv('JWT_SECRET')
if not SECRET or len(SECRET)<32:
    raise RuntimeError('JWT_SECRET required (at least 32 characters). No insecure fallback.')
DATABASE_URL=os.getenv('DATABASE_URL','sqlite:///./local.db')
engine=create_engine(DATABASE_URL, connect_args={'check_same_thread':False} if DATABASE_URL.startswith('sqlite') else {},pool_pre_ping=True)
Session=sessionmaker(bind=engine,expire_on_commit=False)
class Base(DeclarativeBase): pass
ISSUER='vendor-platform'
AUDIENCE='vendor-orders'

def make_token(subject='local-integration-tester',minutes=30,scope='vendors:write orders:write deliveries:read deliveries:replay',role='admin'):
    now=datetime.now(timezone.utc)
    return jwt.encode({'sub':subject,'iss':ISSUER,'aud':AUDIENCE,'iat':now,'exp':now+timedelta(minutes=minutes),'scope':scope,'role':role},SECRET,algorithm='HS256')

def require_auth(authorization:str=Header(default='')):
    try:
        scheme,token=authorization.split(' ',1)
        if scheme.lower()!='bearer': raise ValueError('scheme')
        claims=jwt.decode(token,SECRET,algorithms=['HS256'],issuer=ISSUER,audience=AUDIENCE,options={'require':['sub','exp','iss','aud']})
        if not claims.get('sub'): raise ValueError('subject')
        return claims
    except (ValueError,jwt.InvalidTokenError):
        raise HTTPException(401,'Invalid or missing bearer token')


def require_scope(scope):
    from fastapi import Depends
    def _check(claims=Depends(require_auth)):
        if scope not in claims.get('scope','').split():
            raise HTTPException(403,'Insufficient permission')
        return claims
    return _check
