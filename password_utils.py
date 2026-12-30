"""PBKDF2-HMAC-SHA256 demo credential hashing; use managed identity provider in production."""
import os,hashlib,hmac

def hash_password(password:str)->str:
    if len(password)<12:raise ValueError('Password must contain 12+ chars')
    salt=os.urandom(16)
    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000)
    return 'pbkdf2_sha256$600000$'+salt.hex()+'$'+digest.hex()

def verify(password:str,stored:str)->bool:
    try:
        algorithm,iterations,salt,expected=stored.split('$')
        if algorithm!='pbkdf2_sha256':return False
        digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),int(iterations))
        return hmac.compare_digest(digest,bytes.fromhex(expected))
    except (ValueError,TypeError):return False
