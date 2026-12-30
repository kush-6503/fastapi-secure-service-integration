import os,hmac,hashlib,uuid,concurrent.futures,httpx,pytest
from common import make_token
from order_service import verify_webhook
V=os.getenv('VENDOR_URL','http://127.0.0.1:8002');O=os.getenv('ORDER_URL','http://127.0.0.1:8003')
def test_webhook_signature_verification():
    body=b'{"order":1}';sig='sha256='+hmac.new(b'secret',body,hashlib.sha256).hexdigest()
    assert verify_webhook(body,sig,'secret')
    assert not verify_webhook(body+b'!',sig,'secret')
def test_rbac_denies_missing_scopes():
    headers={'Authorization':'Bearer '+make_token(scope='deliveries:read',role='reader')}
    assert httpx.post(V+'/vendors',json={'name':'RBAC Vendor','contact':'rbac@example.com'},headers=headers).status_code==403
    assert httpx.get(O+'/deliveries',headers=headers).status_code==200
def test_concurrent_idempotent_order_creation():
    auth={'Authorization':'Bearer '+make_token()}
    v=httpx.post(V+'/vendors',json={'name':'Concurrent Vendor','contact':'concurrent@example.com'},headers=auth)
    assert v.status_code==201,v.text
    payload={'vendor_id':v.json()['id'],'sku':'CONCURRENT'}
    headers={**auth,'Idempotency-Key':uuid.uuid4().hex}
    def send(_):return httpx.post(O+'/orders',json=payload,headers=headers,timeout=15)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:responses=list(pool.map(send,range(6)))
    assert all(r.status_code==201 for r in responses),[(r.status_code,r.text) for r in responses]
    assert len({r.json()['id'] for r in responses})==1

def test_real_user_login_and_role_permissions():
    from common import Session
    from vendor_service import AppUser
    from password_utils import hash_password
    username='reader-'+uuid.uuid4().hex[:12]
    password='strong-test-pass-123'
    with Session() as db:
        db.add(AppUser(username=username,password_hash=hash_password(password),role='reader'));db.commit()
    bad=httpx.post(V+'/auth/login',json={'username':username,'password':'bad'})
    assert bad.status_code==401
    r=httpx.post(V+'/auth/login',json={'username':username,'password':password})
    assert r.status_code==200,r.text
    head={'Authorization':'Bearer '+r.json()['access_token']}
    assert httpx.get(O+'/deliveries',headers=head).status_code==200
    assert httpx.post(V+'/vendors',headers=head,json={'name':'New Vendor','contact':'x@example.com'}).status_code==403
