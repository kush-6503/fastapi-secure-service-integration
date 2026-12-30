from fastapi import FastAPI,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import String,Integer
from sqlalchemy.orm import Mapped,mapped_column
from common import Base,Session,require_auth,require_scope,make_token

app=FastAPI(title='Vendor Management API')
class Vendor(Base):
    __tablename__='vendors'
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    name:Mapped[str]=mapped_column(String(120))
    contact:Mapped[str]=mapped_column(String(120))
class AppUser(Base):
    __tablename__='app_users'
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    username:Mapped[str]=mapped_column(String(120),unique=True)
    password_hash:Mapped[str]=mapped_column(String(255))
    role:Mapped[str]=mapped_column(String(30))
class LoginIn(BaseModel):
    username:str
    password:str

@app.post('/auth/login')
def login_user(body:LoginIn):
    from sqlalchemy import select
    from password_utils import verify
    with Session() as db:
        user=db.scalar(select(AppUser).where(AppUser.username==body.username))
        if user is None or not verify(body.password,user.password_hash):
            raise HTTPException(401,'Invalid credentials')
        permissions={'admin':'vendors:write orders:write deliveries:read deliveries:replay',
                     'operator':'vendors:write orders:write deliveries:read',
                     'reader':'deliveries:read'}
        return {'access_token':make_token(subject=user.username,role=user.role,scope=permissions[user.role]),'token_type':'bearer'}
class VendorIn(BaseModel):
    name:str=Field(min_length=2,max_length=120)
    contact:str=Field(min_length=3,max_length=120)

@app.post('/vendors',status_code=201)
def create_vendor(payload:VendorIn,_:dict=Depends(require_scope("vendors:write"))):
    with Session() as db:
        record=Vendor(**payload.model_dump());db.add(record);db.commit();db.refresh(record)
        return {'id':record.id,'name':record.name,'contact':record.contact}
@app.get('/vendors/{vendor_id}')
def get_vendor(vendor_id:int,_:dict=Depends(require_scope("vendors:write"))):
    with Session() as db:
        v=db.get(Vendor,vendor_id)
        if v is None: raise HTTPException(404,'Vendor not found')
        return {'id':v.id,'name':v.name,'contact':v.contact}
@app.get('/health')
def health():return {'status':'ok'}
