"""Persistent outbox and restricted webhook destinations (localhost allowed only for integration testing)."""
import asyncio,ipaddress,logging,os,socket,hmac,hashlib,json,time,uuid
from urllib.parse import urlsplit
import httpx
from fastapi import FastAPI,Depends,HTTPException,Header
from pydantic import BaseModel,Field
from sqlalchemy import Integer,String,Text,UniqueConstraint,select
from sqlalchemy.orm import Mapped,mapped_column
from common import Base,Session,require_auth,require_scope

logger=logging.getLogger('orders')
try:
    from prometheus_client import Counter,Histogram,generate_latest,CONTENT_TYPE_LATEST
    from fastapi.responses import Response
    WEBHOOK_ATTEMPTS=Counter('vendor_webhook_attempts_total','Webhook attempts',['result'])
    ORDER_DURATION=Histogram('vendor_order_processing_seconds','Create order latency')
except ImportError:
    Counter=Histogram=None

app=FastAPI(title='Order and Webhook API')
class Order(Base):
    __tablename__='orders'
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    vendor_id:Mapped[int]=mapped_column(Integer)
    sku:Mapped[str]=mapped_column(String(100))
    status:Mapped[str]=mapped_column(String(30),default='created')
    idempotency_key:Mapped[str]=mapped_column(String(120),unique=True)
    webhook_url:Mapped[str]=mapped_column(Text,default='')
class Delivery(Base):
    __tablename__='deliveries'
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    order_id:Mapped[int]=mapped_column(Integer)
    endpoint:Mapped[str]=mapped_column(Text)
    status:Mapped[str]=mapped_column(String(30),default='pending')
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    error:Mapped[str]=mapped_column(Text,default='')
    last_response:Mapped[int]=mapped_column(Integer,default=0)
class OrderIn(BaseModel):
    vendor_id:int=Field(gt=0)
    sku:str=Field(min_length=1,max_length=100)
    webhook_url:str|None=None

def validate_webhook(url:str)->str:
    u=urlsplit(url)
    allowed=set(x.strip().lower() for x in os.getenv('WEBHOOK_ALLOWED_HOSTS','').split(',') if x.strip())
    if not allowed or u.hostname is None or u.hostname.lower() not in allowed or u.username or u.password or u.fragment:
        raise ValueError('Webhook host not on allowlist')
    local=os.getenv('ALLOW_LOCAL_WEBHOOK_TEST')=='1'
    if u.scheme!='https' and not (local and u.scheme=='http' and u.hostname in ('127.0.0.1','localhost')):
        raise ValueError('Webhook must use HTTPS')
    if u.port is not None and not (1<=u.port<=65535): raise ValueError('Invalid port')
    if local and u.scheme=='http' and u.port!=int(os.getenv('WEBHOOK_TEST_PORT','8765')): raise ValueError('Local test webhook port not allowed')
    # Block targets resolving to private, metadata, loopback, and link-local IPs in non-test mode.
    if not local:
        for entry in socket.getaddrinfo(u.hostname,u.port or 443,type=socket.SOCK_STREAM):
            if not ipaddress.ip_address(entry[4][0]).is_global: raise ValueError('Non-public target')
    return url

async def deliver(url:str,body:dict,max_attempts:int=3):
    # Production recommendation: enforce network-layer egress allowlist and pinned DNS.
    last_error=''
    async with httpx.AsyncClient(timeout=2.0,follow_redirects=False,trust_env=False) as client:
        for attempt in range(1,max_attempts+1):
            try:
                validate_webhook(url)
                payload=json.dumps(body,separators=(',',':')).encode()
                key=os.getenv('WEBHOOK_SIGNING_SECRET')
                if not key:raise ValueError('WEBHOOK_SIGNING_SECRET required')
                signature=hmac.new(key.encode(),payload,hashlib.sha256).hexdigest()
                r=await client.post(url,content=payload,headers={'Content-Type':'application/json','X-Webhook-Signature':'sha256='+signature,'X-Webhook-Event':'order.created'})
                r.raise_for_status()
                if Counter:WEBHOOK_ATTEMPTS.labels('success').inc()
                return True,attempt,''
            except (httpx.HTTPError,ValueError,OSError) as exc:
                last_error=str(exc)[:500]
                logger.warning('webhook attempt %s failed: %s',attempt,last_error)
                if Counter:WEBHOOK_ATTEMPTS.labels('failure').inc()
                if attempt<max_attempts: await asyncio.sleep(.05 * (2 ** (attempt-1)))
    return False,max_attempts,last_error

@app.post('/orders',status_code=201)
async def create_order(payload:OrderIn,idempotency_key:str=Header(default=''),authorization:str=Header(default=''),_:dict=Depends(require_scope("orders:write"))):
    if not idempotency_key or len(idempotency_key)>120:raise HTTPException(400,'Idempotency-Key header required (<=120 chars)')
    if payload.webhook_url:
        try:validate_webhook(payload.webhook_url)
        except (ValueError,OSError) as exc:raise HTTPException(400,str(exc))
    with Session() as db:
        old=db.scalar(select(Order).where(Order.idempotency_key==idempotency_key))
        if old:
            if old.vendor_id!=payload.vendor_id or old.sku!=payload.sku or old.webhook_url!=(payload.webhook_url or ''):raise HTTPException(409,'Idempotency key payload conflict')
            return {'id':old.id,'vendor_id':old.vendor_id,'sku':old.sku,'status':old.status,'deduplicated':True}
    try:
        async with httpx.AsyncClient(timeout=5.0,trust_env=False) as client:
            r=await client.get(f"{os.getenv('VENDOR_URL','http://127.0.0.1:8002')}/vendors/{payload.vendor_id}",headers={'Authorization':authorization})
        if r.status_code==404:raise HTTPException(404,'Vendor not found')
        r.raise_for_status()
    except httpx.HTTPError as exc:raise HTTPException(502,f'Vendor service unavailable: {type(exc).__name__}')
    with Session() as db:
        record=Order(vendor_id=payload.vendor_id,sku=payload.sku,idempotency_key=idempotency_key,webhook_url=payload.webhook_url or '')
        from sqlalchemy.exc import IntegrityError
        try:
            db.add(record);db.flush()
            if payload.webhook_url:db.add(Delivery(order_id=record.id,endpoint=payload.webhook_url))
            db.commit()
        except IntegrityError:
            db.rollback()
            existing=db.scalar(select(Order).where(Order.idempotency_key==idempotency_key))
            if existing is None:raise
            if (existing.vendor_id,existing.sku,existing.webhook_url)!=(payload.vendor_id,payload.sku,payload.webhook_url or ''):
                raise HTTPException(409,'Idempotency key payload conflict')
            return {'id':existing.id,'vendor_id':existing.vendor_id,'sku':existing.sku,'status':existing.status,'deduplicated':True}
        db.refresh(record)
        return {'id':record.id,'vendor_id':record.vendor_id,'sku':record.sku,'status':record.status,'webhook_status':'pending' if payload.webhook_url else None}

async def dispatch_pending():
    with Session() as db:
        items=db.scalars(select(Delivery).where(Delivery.status=='pending')).all()
        ids=[i.id for i in items]
    for delivery_id in ids:
        with Session() as db:
            record=db.get(Delivery,delivery_id)
            order=db.get(Order,record.order_id)
            url=record.endpoint
            body={'event':'order.created','order':{'id':order.id,'vendor_id':order.vendor_id,'sku':order.sku,'status':order.status}}
        ok,attempts,error=await deliver(url,body)
        with Session() as db:
            record=db.get(Delivery,delivery_id)
            record.status='success' if ok else 'failed';record.attempts+=attempts;record.error=error;db.commit()

@app.get('/deliveries')
def deliveries(_:dict=Depends(require_scope('deliveries:read'))):
    with Session() as db:
        return [{'id':x.id,'order_id':x.order_id,'status':x.status,'attempts':x.attempts,'error':x.error} for x in db.scalars(select(Delivery)).all()]
@app.get('/health')
def health():return {'status':'ok'}

@app.post('/deliveries/{delivery_id}/replay',status_code=202)
def replay_delivery(delivery_id:int,_:dict=Depends(require_scope('deliveries:replay'))):
    with Session() as db:
        row=db.get(Delivery,delivery_id)
        if not row:raise HTTPException(404,'Delivery not found')
        if row.status!='failed':raise HTTPException(409,'Only dead-letter deliveries can be replayed')
        row.status='pending';row.error='';db.commit()
        return {'id':delivery_id,'status':'pending'}

@app.get('/metrics')
def metrics():
    if Counter is None:raise HTTPException(503,'prometheus_client not installed')
    return Response(generate_latest(),media_type=CONTENT_TYPE_LATEST)

def verify_webhook(body:bytes,signature:str,secret:str)->bool:
    expected='sha256='+hmac.new(secret.encode(),body,hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected,signature)
